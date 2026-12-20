from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

MAX_BUTTON_LABEL_LEN = 20
MAX_BUTTONS_PER_NODE = 6


class FlowValidationError(ValueError):
    """Raised for flow-specific loading and validation failures.

    This includes missing flow or schema files, schema-invalid data, duplicate
    nodes, flow-version mismatches, missing localized copy, and button
    constraints such as excessive label length or button count. It subclasses
    ``ValueError`` so callers can catch flow-specific failures or handle them
    as general invalid-value errors.
    """

    pass


@dataclass(frozen=True, slots=True)
class FlowButton:
    label_key: str
    payload: str
    next_node: str
    priority: int = 1
    token_required: bool = False


@dataclass(frozen=True, slots=True)
class FlowNode:
    node_id: str
    node_type: str
    message_key: str | None = None
    action: str | None = None
    input_key: str | None = None
    validation: str | None = None
    condition: str | None = None
    reason: str | None = None
    buttons: tuple[FlowButton, ...] = ()
    next_node: str | None = None
    on_success: str | None = None
    on_error: str | None = None
    on_missing: str | None = None
    on_true: str | None = None
    on_false: str | None = None
    branches: tuple[tuple[str, str], ...] = ()
    max_attempts: int = 3
    freshness_note_key: str | None = None
    always_show_agent: bool = False

    def branch_target(self, outcome: str) -> str | None:
        for key, target in self.branches:
            if key == outcome:
                return target
        return None


@dataclass(frozen=True, slots=True)
class FlowGraph:
    flow_version: str
    entry_node: str
    nodes: Mapping[str, FlowNode]
    i18n: Mapping[str, Mapping[str, str]]

    def get_node(self, node_id: str) -> FlowNode:
        node = self.nodes.get(node_id)
        if node is None:
            raise KeyError(f"Unknown flow node '{node_id}' in version '{self.flow_version}'")
        return node

    def get_copy(self, key: str, locale: str) -> str:
        bundle = self.i18n.get(locale) or self.i18n.get("en-KE") or {}
        return bundle.get(key, key)


def _load_schema(schema_path: Path) -> Draft202012Validator:
    if not schema_path.is_file():
        raise FlowValidationError(f"Flow schema not found: {schema_path}")
    raw = json.loads(schema_path.read_text(encoding="utf-8"))
    return Draft202012Validator(raw)


def _parse_button(raw: Mapping[str, Any]) -> FlowButton:
    return FlowButton(
        label_key=str(raw["label_key"]),
        payload=str(raw["payload"]),
        next_node=str(raw["next"]),
        priority=int(raw.get("priority", 1)),
        token_required=bool(raw.get("token_required", False)),
    )


def _parse_node(node_id: str, raw: Mapping[str, Any]) -> FlowNode:
    buttons_raw = raw.get("buttons") or []
    buttons = tuple(_parse_button(item) for item in buttons_raw)
    if len(buttons) > MAX_BUTTONS_PER_NODE:
        raise FlowValidationError(
            f"Node '{node_id}' exceeds max buttons ({MAX_BUTTONS_PER_NODE})"
        )

    branches_raw = raw.get("branches") or {}
    branches = tuple((str(k), str(v)) for k, v in branches_raw.items())

    return FlowNode(
        node_id=node_id,
        node_type=str(raw["type"]),
        message_key=str(raw["message_key"]) if "message_key" in raw else None,
        action=str(raw["action"]) if "action" in raw else None,
        input_key=str(raw["input_key"]) if "input_key" in raw else None,
        validation=str(raw["validation"]) if "validation" in raw else None,
        condition=str(raw["condition"]) if "condition" in raw else None,
        reason=str(raw["reason"]) if "reason" in raw else None,
        buttons=buttons,
        next_node=str(raw["next"]) if "next" in raw else None,
        on_success=str(raw["on_success"]) if "on_success" in raw else None,
        on_error=str(raw["on_error"]) if "on_error" in raw else None,
        on_missing=str(raw["on_missing"]) if "on_missing" in raw else None,
        on_true=str(raw["on_true"]) if "on_true" in raw else None,
        on_false=str(raw["on_false"]) if "on_false" in raw else None,
        branches=branches,
        max_attempts=int(raw.get("max_attempts", 3)),
        freshness_note_key=str(raw["freshness_note_key"]) if "freshness_note_key" in raw else None,
        always_show_agent=bool(raw.get("always_show_agent", False)),
    )


def _load_i18n_bundles(i18n_dir: Path) -> dict[str, dict[str, str]]:
    if not i18n_dir.is_dir():
        raise FlowValidationError(f"Missing i18n directory: {i18n_dir}")

    bundles: dict[str, dict[str, str]] = {}
    for path in sorted(i18n_dir.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, Mapping):
            raise FlowValidationError(f"i18n file must be a mapping: {path}")
        bundles[path.stem] = {str(k): str(v) for k, v in raw.items()}

    if not bundles:
        raise FlowValidationError(f"No i18n YAML files found in: {i18n_dir}")
    return bundles


def _validate_i18n_labels(
    nodes: Mapping[str, FlowNode],
    i18n: Mapping[str, Mapping[str, str]],
) -> None:
    for node in nodes.values():
        if node.message_key:
            for locale, bundle in i18n.items():
                if node.message_key not in bundle:
                    raise FlowValidationError(
                        f"Missing message_key '{node.message_key}' in locale '{locale}'"
                    )
        if node.freshness_note_key:
            for locale, bundle in i18n.items():
                if node.freshness_note_key not in bundle:
                    raise FlowValidationError(
                        f"Missing freshness_note_key '{node.freshness_note_key}' in '{locale}'"
                    )
        for btn in node.buttons:
            for locale, bundle in i18n.items():
                label = bundle.get(btn.label_key)
                if label is None:
                    raise FlowValidationError(
                        f"Missing label_key '{btn.label_key}' in locale '{locale}'"
                    )
                if len(label) > MAX_BUTTON_LABEL_LEN:
                    raise FlowValidationError(
                        f"Button label '{label}' ({btn.label_key}, {locale}) exceeds "
                        f"{MAX_BUTTON_LABEL_LEN} chars"
                    )


def load_flow_version(flows_dir: Path, flow_version: str) -> FlowGraph:
    version_dir = flows_dir / f"v{flow_version}"
    if not version_dir.is_dir():
        raise FlowValidationError(f"Flow version directory not found: {version_dir}")

    validator = _load_schema(flows_dir / "schema" / "flow.schema.json")
    yaml_files = sorted(version_dir.glob("*.yaml"))
    if not yaml_files:
        raise FlowValidationError(f"No flow YAML files found in: {version_dir}")

    nodes: dict[str, FlowNode] = {}
    entry_node: str | None = None

    for yaml_file in yaml_files:
        raw = yaml.safe_load(yaml_file.read_text(encoding="utf-8"))
        errors = sorted(validator.iter_errors(raw), key=lambda err: list(err.path))
        if errors:
            first = errors[0]
            raise FlowValidationError(f"{yaml_file.name}: {first.message}")

        if str(raw["flow_version"]) != flow_version:
            raise FlowValidationError(
                f"{yaml_file.name}: flow_version '{raw['flow_version']}' != '{flow_version}'"
            )

        if str(raw["flow_id"]) == "main_menu":
            entry_node = str(raw["entry_node"])

        for node_id, node_raw in raw["nodes"].items():
            nid = str(node_id)
            if nid in nodes:
                raise FlowValidationError(f"Duplicate node id '{nid}' in {yaml_file.name}")
            nodes[nid] = _parse_node(nid, node_raw)

    if entry_node is None:
        raise FlowValidationError(f"Flow version '{flow_version}' is missing main_menu flow")

    i18n = _load_i18n_bundles(version_dir / "i18n")
    _validate_i18n_labels(nodes, i18n)

    return FlowGraph(
        flow_version=flow_version,
        entry_node=entry_node,
        nodes=nodes,
        i18n=i18n,
    )
