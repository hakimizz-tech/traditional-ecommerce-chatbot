from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

DEFAULT_LOCALE = "en-KE"
SUPPORTED_LOCALES = frozenset({"en-KE", "sw-KE"})
MAX_BUTTON_LABEL_LEN = 20


class I18nError(ValueError):
    pass


def resolve_locale(raw_locale: str | None) -> str:
    if not raw_locale:
        return DEFAULT_LOCALE
    cleaned = raw_locale.strip()
    if cleaned in SUPPORTED_LOCALES:
        return cleaned
    lower = cleaned.lower()
    if lower.startswith("sw"):
        return "sw-KE"
    if lower.startswith("en"):
        return "en-KE"
    return DEFAULT_LOCALE


@dataclass(frozen=True, slots=True)
class I18nBundle:
    locale: str
    messages: Mapping[str, str]
    fallback: Mapping[str, str] | None = None

    def get(self, key: str, params: Mapping[str, Any] | None = None) -> str:
        template = self.messages.get(key)
        if template is None and self.fallback is not None:
            template = self.fallback.get(key)
        if template is None:
            return key
        if not params:
            return template
        return template.format_map(_SafeFormatDict(params))

    def get_button_label(self, key: str) -> str:
        label = self.get(key)
        if len(label) > MAX_BUTTON_LABEL_LEN:
            raise I18nError(
                f"Button label '{label}' ({key}, {self.locale}) exceeds {MAX_BUTTON_LABEL_LEN} chars"
            )
        return label

    def has(self, key: str) -> bool:
        return key in self.messages or (self.fallback is not None and key in self.fallback)


class _SafeFormatDict(dict[str, Any]):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def load_i18n_bundle(
    i18n_dir: Path,
    locale: str,
    fallback_locale: str = DEFAULT_LOCALE,
) -> I18nBundle:
    resolved = resolve_locale(locale)
    path = i18n_dir / f"{resolved}.yaml"
    if not path.is_file():
        raise I18nError(f"i18n file not found: {path}")

    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, Mapping):
        raise I18nError(f"i18n file must be a YAML mapping: {path}")
    messages = {str(k): str(v) for k, v in raw.items()}

    fallback: dict[str, str] | None = None
    if resolved != fallback_locale:
        fallback_path = i18n_dir / f"{fallback_locale}.yaml"
        if fallback_path.is_file():
            fb_raw = yaml.safe_load(fallback_path.read_text(encoding="utf-8"))
            if isinstance(fb_raw, Mapping):
                fallback = {str(k): str(v) for k, v in fb_raw.items()}

    return I18nBundle(locale=resolved, messages=messages, fallback=fallback)


def load_version_bundles(flows_dir: Path, flow_version: str) -> dict[str, I18nBundle]:
    i18n_dir = flows_dir / f"v{flow_version}" / "i18n"
    if not i18n_dir.is_dir():
        raise I18nError(f"Missing i18n directory for flow version {flow_version}: {i18n_dir}")

    raw_maps: dict[str, dict[str, str]] = {}
    for path in sorted(i18n_dir.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, Mapping):
            raise I18nError(f"i18n file must be a YAML mapping: {path}")
        raw_maps[path.stem] = {str(k): str(v) for k, v in raw.items()}

    if not raw_maps:
        raise I18nError(f"No i18n YAML files found in: {i18n_dir}")

    fallback = raw_maps.get(DEFAULT_LOCALE)
    return {
        locale: I18nBundle(
            locale=locale,
            messages=messages,
            fallback=fallback if locale != DEFAULT_LOCALE else None,
        )
        for locale, messages in raw_maps.items()
    }
