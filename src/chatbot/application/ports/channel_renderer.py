from __future__ import annotations

from typing import Any, Protocol

from chatbot.domain.message import SemanticMessage


class ChannelRenderer(Protocol):
    def render(self, message: SemanticMessage) -> dict[str, Any]: ...
