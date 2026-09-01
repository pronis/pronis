# Progress

- 2026-09-01 machine | Contract tests for the EvolveJarvis seams | done | machine/contracts asserts Spec 1 event names, ws_bridge payload/forward set, ApprovalStore + /v1/approvals, ChannelRegistry/MemoryRegistry register+create — 45 passed against evolve 531f5418 | fe6fbd8
- 2026-09-01 surface | Spec 1 "Open before building" — chat wire format, threadId/runId, ledger event choice | done | machine/SPEC1-OPEN-ITEMS.md: SSE is unnamed OpenAI chunks on three branches (stream_bridge named events are dead code), threadId=agent uuid + runId=chatcmpl-id minted by the adapter, ledger uses ACTIVITY_SNAPSHOT/DELTA not CUSTOM | 602094a
