from __future__ import annotations

from chatbot.application.dto import ChatEventCommand, ChatEventResult
from chatbot.application.engine.action_registry import ActionRegistry
from chatbot.application.engine.context import DEFAULT_LOCALE, read_context
from chatbot.application.engine.flow_loader import FlowGraph
from chatbot.application.engine.flow_registry import FlowRegistry
from chatbot.application.engine.state_machine import EngineEvent, advance
from chatbot.application.ports.clock import Clock
from chatbot.application.ports.event_publisher import EventPublisher
from chatbot.application.ports.idempotency_store import IdempotencyStore
from chatbot.application.ports.metrics import MetricsPort
from chatbot.application.ports.session_store import SessionStore
from chatbot.application.ports.token_store import TokenStore
from chatbot.application.ports.transcript_repo import TranscriptRepository
from chatbot.domain.errors import IntegrationUnavailable, NotAuthorised, RateLimited
from chatbot.domain.message import Choice, SemanticMessage
from chatbot.domain.session import Session
from chatbot.resilience.deadline import Deadline
from chatbot.security.pii import redact_text


class ChatService:
    def __init__(
        self,
        flow_registry: FlowRegistry,
        action_registry: ActionRegistry,
        session_store: SessionStore,
        token_store: TokenStore,
        idempotency_store: IdempotencyStore,
        transcript_repo: TranscriptRepository,
        event_publisher: EventPublisher,
        clock: Clock,
        metrics: MetricsPort | None = None,
        session_ttl_seconds: int = 1800,
        idempotency_ttl_seconds: int = 120,
        request_deadline_ms: int = 1200,
    ) -> None:
        self._flow_registry = flow_registry
        self._action_registry = action_registry
        self._session_store = session_store
        self._token_store = token_store
        self._idempotency_store = idempotency_store
        self._transcript_repo = transcript_repo
        self._event_publisher = event_publisher
        self._clock = clock
        self._metrics = metrics
        self._session_ttl_seconds = session_ttl_seconds
        self._idempotency_ttl_seconds = idempotency_ttl_seconds
        self._request_deadline_ms = request_deadline_ms

    async def handle_event(self, command: ChatEventCommand) -> ChatEventResult:
        deadline = Deadline.from_ms(self._request_deadline_ms)
        if command.message_id:
            claimed = await self._idempotency_store.claim(
                key=f"chat:msg:{command.message_id}",
                ttl_seconds=self._idempotency_ttl_seconds,
            )
            if not claimed:
                raise RateLimited("Duplicate chat event ignored")

        session = await self._load_or_create_session(command)
        expected_version = session.version
        graph = self._flow_registry.get(session.flow_version)

        payload = command.payload
        if command.action_token:
            token_record = await self._token_store.consume(command.action_token, session.session_id)
            if token_record is None:
                raise NotAuthorised("Invalid or expired action token")
            payload = token_record.action

        event_kind = "input" if (command.text and not payload) else "button"
        engine_event = EngineEvent(kind=event_kind, payload=payload, text=command.text)

        result = advance(
            graph=graph,
            current_node_id=session.current_node,
            event=engine_event,
            strike_count=session.strike_count,
            retry_count=session.retry_count,
        )

        context_dict = dict(session.context)
        current_node_id = result.next_node_id
        for effect in result.effects:
            if deadline.expired():
                break
            if effect.kind == "action" and self._action_registry.has(effect.name):
                handler = self._action_registry.get(effect.name)
                try:
                    action_res = await handler(read_context(context_dict), effect.params)
                    context_dict.update(action_res.context_updates)
                    outcome = action_res.outcome
                except IntegrationUnavailable:
                    outcome = "error"
                follow = advance(
                    graph=graph,
                    current_node_id=current_node_id,
                    event=EngineEvent(kind="action_result", outcome=outcome),
                    strike_count=result.strike_count,
                    retry_count=result.retry_count,
                )
                current_node_id = follow.next_node_id

        updated = Session(
            session_id=session.session_id,
            user_id=command.user_id or session.user_id,
            flow_version=session.flow_version,
            locale=command.locale or session.locale,
            version=session.version + 1,
            current_node=current_node_id,
            history=(*session.history, session.current_node),
            context=context_dict,
            auth_scope=session.auth_scope,
            strike_count=result.strike_count,
            retry_count=result.retry_count,
            last_active=self._clock.now(),
        )
        await self._session_store.save_with_cas(
            session=updated,
            expected_version=expected_version,
            ttl_seconds=self._session_ttl_seconds,
        )

        message = self._build_message(graph, current_node_id, updated.locale)
        await self._transcript_repo.append_redacted(
            session_id=updated.session_id,
            node_id=current_node_id,
            flow_version=updated.flow_version,
            sender="bot",
            redacted_payload=redact_text(message.summary),
            created_at=self._clock.now(),
        )
        await self._event_publisher.publish_domain_event(
            event_type="node_viewed",
            payload={
                "session_id": updated.session_id,
                "node_id": current_node_id,
                "flow_version": updated.flow_version,
                "is_fallback": result.is_fallback,
            },
        )
        if self._metrics:
            self._metrics.timing_ms("chat.handle_event_ms", deadline.elapsed_ms())

        return ChatEventResult(
            session_id=updated.session_id,
            node_id=current_node_id,
            flow_version=updated.flow_version,
            message=message,
            escalated=result.escalated,
        )

    async def _load_or_create_session(self, command: ChatEventCommand) -> Session:
        existing = await self._session_store.get(command.session_id)
        if existing is not None:
            return existing
        active_graph = self._flow_registry.get_active()
        return Session(
            session_id=command.session_id,
            user_id=command.user_id,
            flow_version=active_graph.flow_version,
            locale=command.locale or DEFAULT_LOCALE,
            version=0,
            current_node=active_graph.entry_node,
            history=(),
            context={},
            auth_scope=None,
            strike_count=0,
            retry_count=0,
            last_active=self._clock.now(),
        )

    def _build_message(self, graph: FlowGraph, node_id: str, locale: str) -> SemanticMessage:
        node = graph.get_node(node_id)
        summary = graph.get_copy(node.message_key, locale) if node.message_key else ""
        choices = tuple(
            Choice(
                label=graph.get_copy(btn.label_key, locale),
                action=btn.payload,
                priority=btn.priority,
            )
            for btn in node.buttons
        )
        return SemanticMessage(summary=summary, choices=choices, locale=locale)
