"""Contract tests: the EvolveJarvis seams HAI OS components are wired onto.

Insurance, not coverage. Each assert names the HAI OS component that breaks if
an upstream sync moves the seam, so a failure here reads as "the fork changed
under lane X", not as a mystery. Contracts: Spec 1/2/3 in
``~/Documents/vault/Work/Plans/HAI OS Fabric Specs.md`` and the Fabric section
of ``HAI OS Blueprint.md``.
"""

from __future__ import annotations

import pytest

from openjarvis.core.events import EventBus, EventType
from openjarvis.core.registry import ChannelRegistry, MemoryRegistry, RegistryBase

# Spec 1's mapping table, left column: every OpenJarvis event the surface
# gateway (hai-surface) translates to AG-UI, or explicitly drops. A rename
# upstream silently empties a row of the mapping.
_MAPPED_EVENTS = (
    # → RUN_STARTED / RUN_FINISHED / RUN_ERROR
    "AGENT_TURN_START",
    "AGENT_TICK_START",
    "AGENT_TURN_END",
    "AGENT_TICK_END",
    "AGENT_TICK_ERROR",
    # → STEP_STARTED / STEP_FINISHED
    "WORKFLOW_NODE_START",
    "WORKFLOW_NODE_END",
    "SKILL_EXECUTE_START",
    "SKILL_EXECUTE_END",
    "OPERATOR_TICK_START",
    "OPERATOR_TICK_END",
    # → TOOL_CALL_START / TOOL_CALL_END + TOOL_CALL_RESULT
    "TOOL_CALL_START",
    "TOOL_CALL_END",
    # → STATE_DELTA on avatar.mode (the thinking indicator)
    "INFERENCE_START",
    "INFERENCE_END",
    # → CUSTOM security.event + STATE_DELTA on impaired.* (R12 cockpit)
    "SECURITY_ALERT",
    "SECURITY_BLOCK",
    "CAPABILITY_DENIED",
    "TAINT_VIOLATION",
    "LOOP_GUARD_TRIGGERED",
    "TOOL_TIMEOUT",
    "AGENT_BUDGET_EXCEEDED",
    "AGENT_STALL_DETECTED",
    # → CUSTOM sense.message (hai-senses ingest, tainted at the door)
    "CHANNEL_MESSAGE_RECEIVED",
    "CHANNEL_MESSAGE_SENT",
    # dropped by default; the cockpit debug view opts in as RAW
    "TELEMETRY_RECORD",
    "CHAT_EXCHANGE_COMPLETED",
    "FEEDBACK_RECEIVED",
    "AGENT_MESSAGE_RECEIVED",
    "AGENT_CHECKPOINT_SAVED",
)

# The same table's wildcard rows (MEMORY_*, TRACE_*, …): the drop list is
# written by prefix, so an emptied family means the row now covers nothing.
_MAPPED_PREFIXES = (
    "MEMORY_",
    "TRACE_",
    "SESSION_",
    "BATCH_",
    "A2A_",
    "OPTIMIZE_",
    "SCHEDULER_",
    "AGENT_LEARNING_",
)

# ws_bridge's hardcoded forward list, read 2026-08-31 at fork 41507fb7. Spec 1
# PR-a proposes making it configurable; until then hai-surface budgets for
# exactly these, and synthesizes approvals by polling because none is here.
_FORWARDED = {
    "AGENT_TICK_START",
    "AGENT_TICK_END",
    "AGENT_TICK_ERROR",
    "AGENT_BUDGET_EXCEEDED",
    "AGENT_STALL_DETECTED",
    "AGENT_MESSAGE_RECEIVED",
    "AGENT_CHECKPOINT_SAVED",
    "TOOL_CALL_START",
    "TOOL_CALL_END",
    "INFERENCE_START",
    "INFERENCE_END",
    # Added in the fork at 03e45810 (2026-11-15) for the cockpit's Senses panel: hai-senses
    # publishes under its own StrEnum, so the member is its plain value, not an EventType.
    "sense_triage_decided",
}


@pytest.mark.parametrize("name", _MAPPED_EVENTS)
def test_event_type_has_mapped_member(name: str) -> None:
    # hai-surface: one AG-UI mapping row per member; a rename drops the row.
    assert hasattr(EventType, name), f"Spec 1 maps EventType.{name}; the fork no longer has it"


@pytest.mark.parametrize("prefix", _MAPPED_PREFIXES)
def test_event_type_has_mapped_family(prefix: str) -> None:
    # hai-surface: the drop list is by prefix — an empty family is a dead row.
    assert any(m.name.startswith(prefix) for m in EventType), f"Spec 1's {prefix}* row now covers no event"


def test_agent_events_is_a_set_of_event_types_or_their_values() -> None:
    from openjarvis.server.ws_bridge import _AGENT_EVENTS

    # hai-surface: subscribes per member and reasons about set membership; a
    # list or a dict would still iterate but break the membership checks.
    assert isinstance(_AGENT_EVENTS, set)
    assert all(isinstance(e, (EventType, str)) for e in _AGENT_EVENTS)


def test_agent_events_still_forwards_exactly_the_documented_set() -> None:
    from openjarvis.server.ws_bridge import _AGENT_EVENTS

    # hai-surface: Spec 1 sizes the adapter on these and nothing else. An
    # upstream widening is good news, not a bug — but it must be seen, because
    # a newly forwarded event has no AG-UI mapping row until someone writes one.
    assert {e.name if isinstance(e, EventType) else e for e in _AGENT_EVENTS} == _FORWARDED


def test_ws_bridge_payload_shape_is_type_timestamp_data() -> None:
    fastapi = pytest.importorskip("fastapi")
    testclient = pytest.importorskip("fastapi.testclient")
    from openjarvis.server.ws_bridge import create_ws_router

    bus = EventBus()
    app = fastapi.FastAPI()
    app.state.api_key = ""  # loopback default: auth disabled, as on :18700's upstream
    app.include_router(create_ws_router(bus))

    with testclient.TestClient(app) as client:
        with client.websocket_connect("/v1/agents/events") as ws:
            bus.publish(EventType.TOOL_CALL_START, {"agent": "a1", "tool": "shell"})
            payload = ws.receive_json()

    # hai-surface: the gateway destructures exactly these three keys to build
    # AG-UI TOOL_CALL_START (toolCallId/toolCallName come out of `data`).
    assert set(payload) == {"type", "timestamp", "data"}
    assert payload["type"] == EventType.TOOL_CALL_START.value  # the wire name is the enum value, not its member name
    assert isinstance(payload["timestamp"], (int, float))
    assert payload["data"] == {"agent": "a1", "tool": "shell"}


def test_approval_store_and_routes_exist() -> None:
    pytest.importorskip("fastapi")
    from openjarvis.server.approval_routes import router
    from openjarvis.tools.approval_store import ApprovalStore

    # hai-surface: until Spec 1's PR-b publishes APPROVAL_* on the bus, the
    # gateway polls this store's queue and synthesizes approval.requested /
    # approval.resolved from the transitions.
    for method in ("queue_action", "get_action", "list_pending", "update_status", "expire_stale"):
        assert callable(getattr(ApprovalStore, method, None)), f"ApprovalStore.{method} is gone"

    # …and answers over REST, because Spec 1's answer path is not an event.
    paths = {route.path for route in router.routes}
    assert "/v1/approvals/pending" in paths
    assert "/v1/approvals/{action_id}/approve" in paths
    assert "/v1/approvals/{action_id}/deny" in paths


@pytest.mark.parametrize("registry", [ChannelRegistry, MemoryRegistry])
def test_registry_exposes_registration_api(registry: type) -> None:
    # hai-senses registers its ingest channel in ChannelRegistry (Spec 2); the
    # blueprint registers anneal-memory in MemoryRegistry under its own key,
    # never as default_backend. Both need register + create to stay classmethods.
    assert issubclass(registry, RegistryBase)
    for method in ("register", "register_value", "get", "create", "keys", "contains"):
        assert callable(getattr(registry, method, None)), f"{registry.__name__}.{method} is gone"


def test_registry_register_create_round_trip() -> None:
    # The mechanism itself, proven on a throwaway subclass: RegistryBase gives
    # each class its own storage, so this never touches the real registries the
    # sidecars register into at runtime.
    class _Probe(RegistryBase):
        pass

    @_Probe.register("hai-os-probe")
    class _Plugin:
        def __init__(self, port: int) -> None:
            self.port = port

    assert _Probe.contains("hai-os-probe")
    assert _Probe.get("hai-os-probe") is _Plugin
    assert _Probe.create("hai-os-probe", 18702).port == 18702  # senses ingest port
    assert not ChannelRegistry.contains("hai-os-probe")  # storage really is per-class
