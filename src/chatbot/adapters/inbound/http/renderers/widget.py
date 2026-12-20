from __future__ import annotations

from typing import Any

from chatbot.application.dto import ChatEventResult


def render_widget_response(result: ChatEventResult) -> dict[str, Any]:
    msg = result.message
    return {
        "session_id": result.session_id,
        "node_id": result.node_id,
        "flow_version": result.flow_version,
        "escalated": result.escalated,
        "message": {
            "summary": msg.summary,
            "locale": msg.locale,
            "freshness_note": msg.freshness_note,
            "choices": [
                {
                    "label": choice.label,
                    "action": choice.action,
                    "priority": choice.priority,
                }
                for choice in msg.choices
            ],
        },
    }
