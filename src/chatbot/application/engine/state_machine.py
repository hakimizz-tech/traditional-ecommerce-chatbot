"""Resolve flow events into deterministic state transitions and effects.

The state machine updates retry and strike counters but performs no I/O;
callers handle the returned effects.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from chatbot.application.engine.flow_loader import FlowGraph, FlowNode
from chatbot.application.engine.transitions import match_button, resolve_action_next, resolve_input_next

MAX_STRIKES = 3
HANDOFF_START_NODE = "handoff.start"


@dataclass(frozen=True, slots=True)
class EngineEvent:
    kind: str
    payload: str = ""
    text: str = ""
    outcome: str = ""
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class FlowEffect:
    kind: str
    name: str
    params: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class EngineResult:
    next_node_id: str
    strike_count: int
    retry_count: int
    effects: tuple[FlowEffect, ...] = ()
    token_required: bool = False
    is_fallback: bool = False
    escalated: bool = False


def _node_entry_effects(node: FlowNode) -> tuple[FlowEffect, ...]:
    if node.node_type == "action" and node.action:
        params: dict[str, Any] = {}
        if node.reason:
            params["reason"] = node.reason
        return (FlowEffect(kind="action", name=node.action, params=params),)
    if node.node_type == "condition" and node.condition:
        return (FlowEffect(kind="condition", name=node.condition),)
    return ()


def _handle_strike(current_node_id: str, strike_count: int, graph: FlowGraph) -> EngineResult:
    next_strikes = strike_count + 1
    if next_strikes >= MAX_STRIKES and HANDOFF_START_NODE in graph.nodes:
        handoff_node = graph.get_node(HANDOFF_START_NODE)
        return EngineResult(
            next_node_id=HANDOFF_START_NODE,
            strike_count=next_strikes,
            retry_count=0,
            effects=_node_entry_effects(handoff_node),
            is_fallback=True,
            escalated=True,
        )
    return EngineResult(
        next_node_id=current_node_id,
        strike_count=next_strikes,
        retry_count=0,
        is_fallback=True,
    )


def advance(
    graph: FlowGraph,
    current_node_id: str,
    event: EngineEvent,
    strike_count: int = 0,
    retry_count: int = 0,
) -> EngineResult:
    node = graph.get_node(current_node_id)

    if event.kind == "button":
        button = match_button(node, event.payload)
        if button is None:
            return _handle_strike(current_node_id, strike_count, graph)
        target = graph.get_node(button.next_node)
        return EngineResult(
            next_node_id=target.node_id,
            strike_count=0,
            retry_count=0,
            effects=_node_entry_effects(target),
            token_required=button.token_required,
        )

    if event.kind == "action_result":
        target_id = resolve_action_next(node, event.outcome)
        target = graph.get_node(target_id)
        return EngineResult(
            next_node_id=target.node_id,
            strike_count=0,
            retry_count=0,
            effects=_node_entry_effects(target),
        )

    if event.kind == "condition_result":
        target_id = resolve_action_next(node, event.outcome)
        target = graph.get_node(target_id)
        return EngineResult(
            next_node_id=target.node_id,
            strike_count=0,
            retry_count=0,
            effects=_node_entry_effects(target),
        )

    if event.kind == "input":
        if node.node_type != "input":
            return _handle_strike(current_node_id, strike_count, graph)
        is_valid = event.outcome == "success"
        next_retries = 0 if is_valid else retry_count + 1
        exhausted = next_retries >= node.max_attempts
        target_id = resolve_input_next(node, valid=is_valid, attempts_exhausted=exhausted)
        target = graph.get_node(target_id)
        return EngineResult(
            next_node_id=target.node_id,
            strike_count=0,
            retry_count=0 if (is_valid or exhausted) else next_retries,
            effects=_node_entry_effects(target) if (is_valid or exhausted) else (),
            escalated=(not is_valid and exhausted),
        )

    return _handle_strike(current_node_id, strike_count, graph)
