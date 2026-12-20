from __future__ import annotations

from chatbot.application.ports.clock import Clock, IdGenerator
from chatbot.application.ports.restock_repo import RestockRepository
from chatbot.application.services.consent_service import ConsentService
from chatbot.domain.consent import ConsentPurpose
from chatbot.domain.errors import NotAuthorised
from chatbot.domain.restock import RestockSubscription


class RestockService:
    def __init__(
        self,
        restock_repo: RestockRepository,
        consent_service: ConsentService,
        clock: Clock,
        id_gen: IdGenerator,
    ) -> None:
        self._restock_repo = restock_repo
        self._consent_service = consent_service
        self._clock = clock
        self._id_gen = id_gen

    async def subscribe(
        self,
        user_id: str,
        sku: str,
        variant: str | None,
        channel: str,
    ) -> bool:
        allowed = await self._consent_service.has_active_consent(
            user_id=user_id,
            purpose=ConsentPurpose.RESTOCK_ALERT,
        )
        if not allowed:
            raise NotAuthorised("Restock alert consent is required before subscribing")

        subscription = RestockSubscription(
            sub_id=self._id_gen.new_id("rst_"),
            user_id=user_id,
            sku=sku,
            variant=variant,
            channel=channel,
            created_at=self._clock.now(),
        )
        return await self._restock_repo.subscribe(subscription)
