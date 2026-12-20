from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from chatbot.i18n.loader import (
    DEFAULT_LOCALE,
    I18nBundle,
    I18nError,
    load_version_bundles,
    resolve_locale,
)


class Translator:
    def __init__(
        self,
        version_bundles: Mapping[str, Mapping[str, I18nBundle]],
        default_locale: str = DEFAULT_LOCALE,
    ) -> None:
        self._version_bundles = version_bundles
        self._default_locale = default_locale

    def translate(
        self,
        flow_version: str,
        key: str,
        locale: str | None = None,
        params: Mapping[str, Any] | None = None,
    ) -> str:
        bundle = self._get_bundle(flow_version, locale)
        return bundle.get(key, params=params)

    def translate_button(
        self,
        flow_version: str,
        key: str,
        locale: str | None = None,
    ) -> str:
        bundle = self._get_bundle(flow_version, locale)
        return bundle.get_button_label(key)

    def has_key(
        self,
        flow_version: str,
        key: str,
        locale: str | None = None,
    ) -> bool:
        bundle = self._get_bundle(flow_version, locale)
        return bundle.has(key)

    def _get_bundle(self, flow_version: str, locale: str | None) -> I18nBundle:
        bundles = self._version_bundles.get(flow_version)
        if bundles is None:
            raise I18nError(f"No i18n bundles loaded for flow version '{flow_version}'")
        resolved = resolve_locale(locale)
        bundle = bundles.get(resolved) or bundles.get(self._default_locale)
        if bundle is None:
            raise I18nError(
                f"Locale '{resolved}' (or fallback '{self._default_locale}') missing for flow version '{flow_version}'"
            )
        return bundle

    @classmethod
    def from_flows_dir(
        cls,
        flows_dir: Path,
        flow_versions: tuple[str, ...],
        default_locale: str = DEFAULT_LOCALE,
    ) -> Translator:
        loaded: dict[str, dict[str, I18nBundle]] = {}
        for version in dict.fromkeys(flow_versions):
            loaded[version] = load_version_bundles(flows_dir, version)
        return cls(version_bundles=loaded, default_locale=default_locale)
