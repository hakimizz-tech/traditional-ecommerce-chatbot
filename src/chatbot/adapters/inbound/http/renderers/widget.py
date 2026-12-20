from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from chatbot.application.dto import ChatEventResult
from chatbot.domain.message import Choice, SemanticMessage
from chatbot.observability.logging import get_logger

_logger = get_logger("chatbot.http.renderers.widget")

DEFAULT_LOCALE = "en-KE"
MAX_BUTTON_LABEL_LEN = 20
MAX_BUTTONS_PER_NODE = 6
MAX_ACTION_LEN = 256

_SINGLE_LINE_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_MULTI_LINE_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _clean_control_chars(text: str) -> str:
    return _SINGLE_LINE_CTRL_RE.sub("", text)


def _clean_display_text(text: str) -> str:
    replaced = _SINGLE_LINE_CTRL_RE.sub(" ", text)
    return " ".join(replaced.split())


def _clean_multiline(text: str) -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return _MULTI_LINE_CTRL_RE.sub("", normalized).strip()


def _truncate_label(label: str, max_len: int) -> str:
    if len(label) <= max_len:
        return label
    if max_len == 1:
        return label[:1]
    return f"{label[: max_len - 1].rstrip()}…"


class WidgetRenderer:
    def __init__(
        self,
        max_buttons: int = MAX_BUTTONS_PER_NODE,
        max_label_len: int = MAX_BUTTON_LABEL_LEN,
        max_action_len: int = MAX_ACTION_LEN,
        default_locale: str = DEFAULT_LOCALE,
    ) -> None:
        if max_buttons < 0:
            raise ValueError("max_buttons must be non-negative")
        if max_label_len < 1:
            raise ValueError("max_label_len must be at least 1")
        if max_action_len < 1:
            raise ValueError("max_action_len must be at least 1")
        self._max_buttons = max_buttons
        self._max_label_len = max_label_len
        self._max_action_len = max_action_len
        self._default_locale = default_locale.strip() or DEFAULT_LOCALE

    def render(self, message: SemanticMessage) -> dict[str, Any]:
        summary = _clean_multiline(message.summary)
        locale = _clean_display_text(message.locale) or self._default_locale
        freshness_note: str | None = None
        if message.freshness_note is not None:
            cleaned_note = _clean_display_text(message.freshness_note)
            freshness_note = cleaned_note or None

        return {
            "summary": summary,
            "locale": locale,
            "freshness_note": freshness_note,
            "choices": self._render_choices(message.choices),
        }

    def render_result(self, result: ChatEventResult) -> dict[str, Any]:
        return {
            "session_id": _clean_control_chars(result.session_id).strip(),
            "node_id": _clean_control_chars(result.node_id).strip(),
            "flow_version": _clean_control_chars(result.flow_version).strip(),
            "escalated": bool(result.escalated),
            "message": self.render(result.message),
        }

    def _render_choices(self, choices: Sequence[Choice]) -> list[dict[str, Any]]:
        valid: list[tuple[int, str, str]] = []
        for choice in choices:
            label = _clean_display_text(choice.label)
            action = _clean_control_chars(choice.action).strip()
            if not label or not action:
                _logger.warning(
                    "renderer.choice_dropped",
                    extra={
                        "fields": {
                            "reason": "empty_label_or_action",
                            "has_label": bool(label),
                            "has_action": bool(action),
                        }
                    },
                )
                continue
            if len(action) > self._max_action_len:
                _logger.warning(
                    "renderer.choice_dropped",
                    extra={"fields": {"reason": "action_too_long", "action_len": len(action)}},
                )
                continue
            valid.append((choice.priority, label, action))

        valid.sort(key=lambda item: item[0])
        if len(valid) > self._max_buttons:
            _logger.warning(
                "renderer.choices_capped",
                extra={
                    "fields": {
                        "original_count": len(valid),
                        "max_buttons": self._max_buttons,
                    }
                },
            )
            valid = valid[: self._max_buttons]

        rendered: list[dict[str, Any]] = []
        for priority, label, action in valid:
            if len(label) > self._max_label_len:
                _logger.warning(
                    "renderer.label_truncated",
                    extra={
                        "fields": {
                            "original_len": len(label),
                            "max_len": self._max_label_len,
                        }
                    },
                )
                label = _truncate_label(label, self._max_label_len)
            rendered.append(
                {
                    "label": label,
                    "action": action,
                    "priority": priority,
                }
            )
        return rendered


_DEFAULT_RENDERER = WidgetRenderer()


def render_widget_message(message: SemanticMessage) -> dict[str, Any]:
    return _DEFAULT_RENDERER.render(message)


def render_widget_response(result: ChatEventResult) -> dict[str, Any]:
    return _DEFAULT_RENDERER.render_result(result)
