"""Tool-choice eval, offline: the lib.rs parse and the scorer, no model touched."""

from __future__ import annotations

import tool_choice_eval as tc


def test_lib_rs_lists_parse_from_the_real_file():
    guest, core = tc.staff_tools()
    # Population first: a parse that found nothing would pass every check below.
    assert len(guest) >= 20 and len(core) >= 3
    assert set(core) <= set(guest)
    assert "calendar_get_events_today" in guest
    assert "calendar_get_events_today" not in core
    assert sorted(core) == ["calculator", "compare_documents", "document_write", "image_generate",
                            "pages_read", "pages_search", "read_document", "remember", "research",
                            "think", "video_generate", "web_search"]  # fmt: skip
    assert len(set(guest)) == len(guest)


def test_rust_list_skips_comments_and_other_consts():
    source = """
    const A: &[&str] = &[
        "one", // "not me"
        // "nor me",
        "two",
    ];
    const B: &[&str] = &["three"];
    """
    assert tc.rust_list(source, "A") == ["one", "two"]
    assert tc.rust_list(source, "B") == ["three"]


def test_every_case_expects_a_staff_tool_or_a_known_extra():
    guest, _ = tc.staff_tools()
    for case in (*tc.CASES, *tc.MULTI):
        assert case.text.strip()
        assert set(case.expect) <= set(guest), case.name
    assert len({c.name for c in tc.CASES}) == len(tc.CASES)
    assert sum(not c.expect for c in tc.CASES) >= 5
    assert sum(c.named for c in tc.CASES) >= 10


def test_first_tool_ignores_tool_search():
    assert tc.first_tool(["tool_search", "calendar_search_events", "gmail_draft"]) == (
        "calendar_search_events"
    )
    assert tc.first_tool(["tool_search"]) is None
    assert tc.first_tool([]) is None


def test_score():
    assert tc.score("a", ("a", "b"))
    assert tc.score("b", ("a", "b"))
    assert not tc.score("c", ("a", "b"))
    assert not tc.score(None, ("a",))
    assert tc.score(None, ())
    assert not tc.score("a", ())


def test_a_hidden_expected_tool_makes_no_tool_the_right_answer():
    case = tc.Case("x", "?", ("calendar_search_events", "gmail_search_emails"))
    assert tc.expected_for(case, {"gmail_search_emails", "think"}) == (
        "gmail_search_emails",
    )
    hidden = tc.expected_for(case, {"think"})
    assert hidden == ()
    assert tc.score(None, hidden)
    assert not tc.score("calendar_search_events", hidden)


def test_connected_sets_follow_the_core():
    guest, core = tc.staff_tools()
    gmail = tc.connected_names("gmail", guest, core)
    everything = tc.connected_names("all", guest, core)
    assert gmail < everything == set(guest)
    assert {n for n in gmail if n not in core} == {
        n for n in guest if n.startswith("gmail_")
    }


def test_result_is_wrong_on_an_endpoint_error():
    res = tc.Result(case="x", expect=(), error="boom")
    assert not res.ok
