from __future__ import annotations

from chatbot.application.engine.flow_loader import FlowButton, FlowGraph, FlowNode, FlowValidationError


def match_button(node: FlowNode, payload: str) -> FlowButton | None:
    candidate = payload.strip()
    if not candidate:
        return None
    for btn in node.buttons:
        if candidate == btn.payload or candidate.startswith(f"{btn.payload}:"):
            return btn
    return None


def is_allowed_event(node: FlowNode, payload: str) -> bool:
    return match_button(node, payload) is not None


def resolve_action_next(node: FlowNode, outcome: str) -> str:
    branch = node.branch_target(outcome)
    if branch is not None:
        return branch
    if outcome == "success" and node.on_success:
        return node.on_success
    if outcome == "missing" and node.on_missing:
        return node.on_missing
    if outcome == "true" and node.on_true:
        return node.on_true
    if outcome == "false" and node.on_false:
        return node.on_false
    if node.on_error:
        return node.on_error
    if node.next_node:
        return node.next_node
    raise KeyError(f"No transition from node '{node.node_id}' for outcome '{outcome}'")


def resolve_input_next(node: FlowNode, valid: bool, attempts_exhausted: bool = False) -> str:
    if valid and node.on_success:
        return node.on_success
    if not valid and attempts_exhausted and node.on_error:
        return node.on_error
    if not valid and not attempts_exhausted:
        return node.node_id
    if node.on_error:
        return node.on_error
    return node.node_id


def _outgoing_targets(node: FlowNode) -> list[str]:
    targets: list[str] = []
    for attr in (node.next_node, node.on_success, node.on_error, node.on_missing, node.on_true, node.on_false):
        if attr:
            targets.append(attr)
    for _, target in node.branches:
        targets.append(target)
    for btn in node.buttons:
        targets.append(btn.next_node)
    return targets


def validate_graph_transitions(graph: FlowGraph) -> None:
    if graph.entry_node not in graph.nodes:
        raise FlowValidationError(f"Entry node '{graph.entry_node}' not found in graph")

    for node in graph.nodes.values():
        for target in _outgoing_targets(node):
            if target not in graph.nodes:
                raise FlowValidationError(
                    f"Node '{node.node_id}' references missing target node '{target}'"
                )
