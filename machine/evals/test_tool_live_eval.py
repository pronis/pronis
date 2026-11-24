"""Live tool eval, offline: which cases may run against real accounts, and the stream fold."""

from __future__ import annotations

import tool_choice_eval as tc
import tool_live_eval as tl


def test_no_live_case_can_write_to_an_account():
    guest, _ = tc.staff_tools()
    # Population first: an empty live set would pass the write check vacuously.
    assert len(tl.live_cases()) >= 20
    assert tl.WRITES <= set(guest), "a renamed write tool would slip into live runs"
    for case in tl.live_cases():
        assert not tl.WRITES.intersection(case.expect), case.name
    assert {"cal-add", "mail-draft", "drive-bin"}.isdisjoint(c.name for c in tl.live_cases())


def test_stream_records_tools_and_outcomes_but_no_text():
    lines = [
        b"event: tool_call_start",
        b'data: {"tool": "gmail_list_unread", "arguments": {}}',
        b"event: tool_call_end",
        b'data: {"tool": "gmail_list_unread", "success": true, "result": "secret mail"}',
        b"event: tool_call_start",
        b'data: {"tool": "calendar_search_events"}',
        b"event: tool_call_end",
        b'data: {"tool": "calendar_search_events", "success": false}',
        b'data: {"choices": [{"delta": {"content": "You have 3."}}]}',
        b"data: [DONE]",
    ]
    res = tl.LiveResult("x", ("gmail_list_unread",))
    tl.read_stream(lines, res)
    assert res.called == ["gmail_list_unread", "calendar_search_events"]
    assert res.succeeded == [True, False]
    assert res.reply_chars == len("You have 3.")
    assert res.tool_failed and res.picked_right
    assert "secret" not in repr(res)
