from __future__ import annotations

from collections.abc import Sequence

from chatbot.application.ports.courier import CourierPort
from chatbot.application.ports.metrics import MetricsPort
from chatbot.application.ports.orders import OrdersPort
from chatbot.domain.errors import NotAuthorised
from chatbot.domain.order import OrderSummary
from chatbot.domain.session import Session
from chatbot.domain.shipment import Shipment


class TrackingService:
    def __init__(
        self,
        orders: OrdersPort,
        courier: CourierPort,
        metrics: MetricsPort | None = None,
    ) -> None:
        self._orders = orders
        self._courier = courier
        self._metrics = metrics

    async def list_recent_orders(self, session: Session, limit: int = 3) -> Sequence[OrderSummary]:
        if not session.user_id:
            raise NotAuthorised("Authentication required to list recent orders")
        return await self._orders.list_recent_orders(owner_id=session.user_id, limit=min(max(1, limit), 6))

    async def get_shipment_for_session(self, session: Session, order_id: str) -> Shipment | None:
        owner_id = self._resolve_authorized_owner(session, order_id)
        order = await self._orders.get_order_for_owner(order_id=order_id, owner_id=owner_id)
        if order is None:
            return None
        shipment = await self._courier.get_shipment(order_id=order_id, owner_id=owner_id)
        if self._metrics and shipment is not None:
            self._metrics.increment("tracking.viewed", tags={"status": shipment.status.value})
        return shipment

    def _resolve_authorized_owner(self, session: Session, order_id: str) -> str:
        if session.user_id:
            return session.user_id
        scope = session.auth_scope
        if scope and scope.guest_order_id == order_id and scope.otp_verified_at is not None:
            return f"guest:{order_id}"
        raise NotAuthorised("Order access requires authentication or verified guest OTP")
