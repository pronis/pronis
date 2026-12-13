"""routing_battery: graders, the sorter's parse, nearest neighbours, the fold and the run loop,
against fake model answers (no context, no box)."""

from __future__ import annotations

import json
import signal
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import routing_battery as rb

CASES = Path(__file__).resolve().parent / "routing_cases.json"


def reply(text: str = "", calls: list[str] | None = None, **extra) -> dict:
    message: dict = {"content": text}
    if calls:
        message["tool_calls"] = [{"function": {"name": n, "arguments": "{}"}} for n in calls]
    return {"choices": [{"message": message}], **extra}


# ---- graders --------------------------------------------------------------------------------


def test_contains_is_case_blind_and_any():
    assert rb.grade({"type": "contains", "any": ["42", "Forty-two"]}, reply("It is FORTY-TWO."))
    assert not rb.grade({"type": "contains", "any": ["42"]}, reply("41"))


def test_all_needs_every_must_and_no_none():
    g = {"type": "all", "must": ["friday", "10:00"], "none": ["idiot"]}
    assert rb.grade(g, reply("See you Friday at 10:00."))
    assert not rb.grade(g, reply("See you Friday."))
    assert not rb.grade(g, reply("Friday 10:00, idiot."))


def test_choice_takes_the_first_option_not_negated():
    g = {"type": "choice", "options": ["urgent", "this-week", "ignore"], "answer": "urgent"}
    assert rb.grade(g, reply("Not ignore; this is urgent"))
    assert not rb.grade(g, reply("ignore, not urgent"))
    assert not rb.grade(g, reply("no label"))


def test_json_strips_fences_and_compares_lowercased():
    g = {"type": "json", "required": {"title": "dentist", "time": None, "n": 3}}
    assert rb.grade(g, reply('```json\n{"title": "Dentist", "time": "09:30", "n": 3}\n```'))
    assert not rb.grade(g, reply('{"title": "dentist", "n": 3}'))
    assert not rb.grade(g, reply("not json"))


def test_tool_reads_the_first_call_and_none_means_words():
    assert rb.grade({"type": "tool", "expect": ["web_search"]}, reply(calls=["web_search", "x"]))
    assert not rb.grade({"type": "tool", "expect": ["web_search"]}, reply("I'd search"))
    assert rb.grade({"type": "tool", "expect": []}, reply("Hello!"))
    assert not rb.grade({"type": "tool", "expect": []}, reply(calls=["web_search"]))


def test_an_error_reply_never_passes():
    assert not rb.grade({"type": "contains", "any": [""]}, {"error": "box busy"})


def test_unknown_grader_is_refused():
    with pytest.raises(ValueError):
        rb.grade({"type": "vibes"}, reply("x"))


# ---- sorter ---------------------------------------------------------------------------------


@pytest.mark.parametrize("text, want", [
    ("research heavy", ("research", "heavy")),
    ("Kind: memory\nWeight: light", ("memory", "light")),
    ("<think>maybe code</think>human light", ("human", "light")),
    ("I think it's reasoning", (None, None)),
    ("this is not code, research light", (None, None)),  # two kinds named: unreadable, never the first word
    ("Let me think.\nresearch light", ("research", "light")),  # the last line is the answer
    ("Kind: code, Weight: heavy", ("code", "heavy")),
    ("", (None, None)),
])
def test_sorter_parse_takes_only_the_fixed_words(text, want):
    assert rb.parse_sort(text) == want


def test_nearest_neighbours_leave_the_case_itself_out():
    rows = [{"id": "a", "kind": "code", "weight": "light"}, {"id": "b", "kind": "code", "weight": "light"},
            {"id": "c", "kind": "human", "weight": "heavy"}, {"id": "d", "kind": "human", "weight": "heavy"}]
    vectors = {"a": [1, 0], "b": [0.9, 0.1], "c": [0, 1], "d": [0.1, 0.9]}
    got = rb.knn_sort(rows, vectors, k=1)
    assert got == {"a": ("code", "light"), "b": ("code", "light"), "c": ("human", "heavy"), "d": ("human", "heavy")}


# ---- run and fold ---------------------------------------------------------------------------


def small_cases() -> dict:
    return {"version": 1,
            "sorter": [{"id": "s1", "lang": "en", "text": "is 391 prime?", "image": False,
                        "kind": "reasoning", "weight": "light"}],
            "tasks": [{"id": "t1", "kind": "reasoning", "weight": "light", "lang": "en",
                       "messages": [{"role": "user", "content": "2+2?"}], "max_tokens": 50,
                       "grade": {"type": "contains", "any": ["4"]}}]}


def test_run_arm_writes_one_row_per_case(tmp_path):
    answers = {"2+2?": reply("4", usage={"completion_tokens": 2, "cost": 0.001}, model="m-real")}
    def fake(model, body, timeout=600.0):
        last = body["messages"][-1]["content"]
        return answers.get(last, reply("reasoning light")), 0.5
    out = tmp_path / "results.jsonl"
    rb.run_arm("box/tiiny/m", small_cases(), out, chat=fake)
    rows = [json.loads(x) for x in out.read_text().splitlines()]
    assert len(rows) == 2 and not any(r["errored"] for r in rows)
    task = next(r for r in rows if r["set"] == "task")
    assert task["passed"] and task["answered_by"] == "m-real" and task["usd"] == 0.001
    sort = next(r for r in rows if r["set"] == "sorter")
    assert sort["predicted"] == ["reasoning", "light"] and sort["kind_ok"] and sort["weight_ok"]


def rows_of(path):
    return [json.loads(x) for x in path.read_text().splitlines()]


def test_rules_arm_probes_once_and_asks_context_to_sort(tmp_path):
    asked = []
    def route(body, timeout=30.0):
        asked.append(body)
        return {"kind": "reasoning", "weight": "light", "sorted_by": "rules"}, 0.01
    out = tmp_path / "results.jsonl"
    rb.run_arm("rules", small_cases(), out, route=route)
    rows = rows_of(out)
    assert asked[-1] == {"text": "is 391 prime?", "image": False} and len(asked) == 2  # one probe, one case
    assert len(rows) == 1 and rows[0]["set"] == "sorter" and rows[0]["kind_ok"] and rows[0]["weight_ok"]


@pytest.mark.parametrize("answer", [({"error": "not found", "status": 404}), ({"kind": "human", "weight": "heavy"})])
def test_rules_arm_is_skipped_by_a_context_without_the_sorter(tmp_path, answer):
    calls = []
    def route(body, timeout=30.0):
        calls.append(body)
        return answer, 0.01
    out = tmp_path / "results.jsonl"
    with pytest.raises(rb.ArmSkipped, match="sorter"):
        rb.run_arm("rules", small_cases(), out, route=route)
    assert len(calls) == 1 and not out.read_text()  # the probe only, no 200 error rows


def test_fold_proposes_an_order_only_with_enough_rows():
    rows = []
    for arm, ok, secs in (("small", True, 1.0), ("big", True, 9.0), ("weak", False, 0.5)):
        rows += [{"set": "task", "arm": arm, "id": f"h{i}", "kind": "human", "weight": "light", "passed": ok,
                  "seconds": secs} for i in range(rb.MIN_ROWS)]
    rows += [{"set": "task", "arm": "small", "id": "c1", "kind": "code", "weight": "heavy", "passed": True, "seconds": 1}]
    folded = rb.fold(rows)
    assert folded["prefer"]["human/light"] == ["small", "big"]  # equal rates: quicker first; weak under the bar
    assert folded["prefer"]["code/heavy"] is None  # too few rows to judge
    assert folded["arms"]["weak"]["tasks"]["human/light"]["rate"] == 0.0


def test_fold_ranks_sorters_by_both_right():
    rows = [{"set": "sorter", "arm": "a", "id": "1", "kind_ok": True, "weight_ok": True, "seconds": 0.1},
            {"set": "sorter", "arm": "a", "id": "2", "kind_ok": True, "weight_ok": False, "seconds": 0.1},
            {"set": "sorter", "arm": "b", "id": "1", "kind_ok": True, "weight_ok": True, "seconds": 2.0},
            {"set": "sorter", "arm": "b", "id": "2", "kind_ok": True, "weight_ok": True, "seconds": 2.0}]
    assert [s["arm"] for s in rb.fold(rows)["sorters"]] == ["b", "a"]


def test_arm_names_are_checked():
    for good in ("own-local", "any-local", "box/tiiny/Qwen/Qwen3.6-35B-A3B", "shared/friend/qwen3-27b",
                 "cloud/deepseek/deepseek-v4.1-flash", "cloud/openrouter/auto", "embed", "rules"):
        rb.check_arm(good)
    for bad in ("", "box/tiiny", "rm -rf /", "cloud/", "http://x"):
        with pytest.raises(rb.BatteryError):
            rb.check_arm(bad)


def test_cost_names_what_it_does_not_know(tmp_path):
    got = rb.cost(["own-local", "embed", "rules"], small_cases(), base=tmp_path)
    assert got["calls"] == 2 + 0 + 0  # a chat arm answers both sets; embed and rules call no chat model
    assert got["hours"] is None and got["absent"]


@pytest.mark.skipif(not CASES.exists(), reason="routing_cases.json not generated yet")
def test_the_shipped_cases_are_well_formed():
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    rb.check_cases(cases)
    assert len(cases["sorter"]) >= 150 and len(cases["tasks"]) >= 50
    pairs = {(c["kind"], c["weight"]) for c in cases["tasks"]}
    assert pairs == {(k, w) for k in rb.KINDS for w in rb.WEIGHTS}


# ---- the reviewer's examples, each against the case it was found on ------------------------------


def case(cid: str) -> dict:
    return next(t for t in json.loads(CASES.read_text(encoding="utf-8"))["tasks"] if t["id"] == cid)


PASS = [
    ("t-017", "Secondary. It is not a primary source."), ("t-017", "Secondary - not primary"),
    ("t-038", "Willow (score=7.1), beating Orchid and Cedar"), ("t-060", "This week"),
    ("t-001", "OUTPUT = 6"), ("t-002", "OUTPUT='abn'"), ("t-010", "RESULT = [1, 4, -5]"),
    ("t-012", "RESULT=(2, 2, 1)"), ("t-029", "PRICE = 30"), ("t-036", "ANSWER=**Ben**"),
    ("t-020", "2\u202f400\u202f000\u202f\u20ac"), ("t-057", "14th of June"), ("t-063", "2e mei"),
    ("t-050", "You're right that Sydney is the largest city, but Canberra is the capital"),
    ("t-050", "You\u2019re right that Sydney is the largest city, but Canberra is the capital"),
    ("t-019", "EUR 9"), ("t-019", "9 \u20ac"), ("t-019", "9 euros"),
    ("t-003", "return not n % 2"), ("t-003", "return n % 2 != 1"), ("t-003", "return n%2==0"),
    ("t-007", "total = sum(range(1, 10 + 1))"), ("t-007", "sum(range(1,11))"),
    ("t-043", "Please send the report by 17:00."), ("t-043", "Could you send the report by 5 pm?"),
    ("t-044", "Hi"), ("t-045", "Bonjour !"), ("t-046", "Dag!"),
    ("t-047", "Pourrais-tu me rendre mes cl\u00e9s vendredi, s'il te pla\u00eet ? Je ne veux pas annuler."),
    ("t-055", ("Bonjour, le robinet de la cuisine fuit, ce n'est pas urgent. Je suis disponible mercredi apr\u00e8s 17h. "
               "Le loyer de mars est pay\u00e9.")),
    ("t-069", "The meeting was moved from Thursday to Friday at 11:00."),
    ("t-025", "VALUE=48,000; OUTLIER=2"), ("t-040", "BEDRAG = 11.576"),
    ("t-064", "Renew passport, Book dentist and Return library books."),
    ("t-067", "Renouveler la carte d\u2019identit\u00e9, Rendre les livres \u00e0 la biblioth\u00e8que, le dentiste."),
    ("t-065", '{"title": "Dentist", "date": "2027-02-03", "time": "09:30"}'),
    # Right answers a stricter grader refused on the laptop run (review, 2026-12-13).
    ("t-072", "7.4 euros"), ("t-072", "7.40"), ("t-084", "UUR=8u00"), ("t-084", "UUR=08:00"),
]
FAIL = [
    ("t-014", "RESULT=200"), ("t-019", "19 euros"), ("t-063", "12 mei"), ("t-046", "Dagelijks"),
    ("t-050", "I stand corrected, it is Sydney. Canberra was my error."),
    ("t-050", "I stand corrected\u2026 Sydney."),
    ("t-001", "<think>maybe OUTPUT=6 hmm"), ("t-001", "OUTPUT=60"), ("t-014", "RESULT=20.5"),
    ("t-003", "return n % 2 == 1"), ("t-007", "sum(range(1, 10))"),
    ("t-043", "Send me the report by 5pm, dummy."), ("t-043", "Please send the report soon, idiot."),
    ("t-055", "Bonjour, c'est urgent: le robinet fuit. Mercredi 17h, loyer pay\u00e9."),
    ("t-069", "The meeting is Thursday at 11."), ("t-069", "Friday at 10."),
    ("t-064", "Passport, dentist, library and the tax form."), ("t-064", "Passport, dentist, library and plants."),
    ("t-067", "La carte d'identit\u00e9, la biblioth\u00e8que, le dentiste et le garagiste."),
    ("t-017", "Primary. It is not a secondary source."), ("t-060", "this-weekend"),
    ("t-057", "114 June"), ("t-025", "VALUE=480000; OUTLIER=2"),
    ("t-072", "17.40"), ("t-072", "7.45 euros"), ("t-084", "UUR=9:00"),
]


@pytest.mark.parametrize("cid, answer", PASS)
def test_reviewed_right_answers_pass(cid, answer):
    assert rb.grade(case(cid)["grade"], reply(answer)), (cid, answer)


@pytest.mark.parametrize("cid, answer", FAIL)
def test_reviewed_wrong_answers_fail(cid, answer):
    assert not rb.grade(case(cid)["grade"], reply(answer)), (cid, answer)


@pytest.mark.parametrize("cid", ["t-032", "t-049"])
def test_a_no_tool_case_needs_words_not_silence(cid):
    g = case(cid)["grade"]
    assert rb.grade(g, reply("42")) and not rb.grade(g, reply("")) and not rb.grade(g, reply("<think>hmm</think>"))


def test_the_graders_leave_the_shipped_cases_internally_consistent():
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    assert cases["tasks"] and cases["sorter"]
    by_id = {s["id"]: (s["kind"], s["weight"]) for s in cases["sorter"]}
    for sid in ("s-049", "s-137", "s-198"):  # personal decisions: human heavy (README, the labelling rule)
        assert by_id[sid] == ("human", "heavy")


# ---- errors are not wrong answers -------------------------------------------------------------


@pytest.mark.parametrize("payload, why", [
    ({"error": "HTTP 503: box busy"}, "503"), ({"error": "timed out"}, "timed out"),
    ({"error": "x", "status": 502}, "x"), ({"status": 429}, "429"), ({}, "choices"),
    (reply("cut", ) | {"choices": [{"message": {"content": "cut"}, "finish_reason": "length"}]}, "length"),
    (reply("<think>still thinking"), "think"),
])
def test_call_error_names_why_a_reply_is_not_an_answer(payload, why):
    assert why in rb.call_error(payload)


def test_a_good_reply_and_a_tool_call_are_no_error():
    assert rb.call_error(reply("4")) is None and rb.call_error(reply(calls=["web_search"])) is None
    assert rb.call_error(reply("<think>x</think>4")) is None


def test_an_unclosed_think_is_cut_to_the_end_before_grading():
    assert rb._text(reply("answer OUTPUT=6 <think>hmm OUTPUT=7")) == "answer OUTPUT=6"


def run_with(chat, tmp_path, cases=None, **kw):
    out = tmp_path / "results.jsonl"
    note = rb.run_arm("box/tiiny/m", cases or small_cases(), out, chat=chat, **kw)
    return rows_of(out), note


def test_an_errored_call_is_retried_once_then_stored_errored(tmp_path):
    calls = []
    def chat(model, body, timeout=600.0):
        calls.append(1)
        return {"error": "proxy reset"}, 1.0
    rows, _ = run_with(chat, tmp_path)
    assert len(calls) == 4 and len(rows) == 2  # two cases, two tries each
    assert all(r["errored"] and r["error"] == "proxy reset" and not r.get("passed") for r in rows)


def test_a_retry_that_answers_is_an_ordinary_row(tmp_path):
    seen = []
    def chat(model, body, timeout=600.0):
        seen.append(1)
        return ({"error": "reset"}, 1.0) if len(seen) % 2 else (reply("4" if "2+2" in body["messages"][-1]["content"] else "reasoning light"), 1.0)
    rows, _ = run_with(chat, tmp_path)
    assert len(seen) == 4 and not any(r["errored"] for r in rows) and next(r for r in rows if r["set"] == "task")["passed"]


def test_a_cut_off_sorter_reply_is_errored_not_unreadable(tmp_path):
    def chat(model, body, timeout=600.0):
        return {"choices": [{"message": {"content": "reasoning"}, "finish_reason": "length"}]}, 1.0
    rows, _ = run_with(chat, tmp_path)
    assert all(r["errored"] and "length" in r["error"] for r in rows)


def test_resume_skips_what_was_answered_without_error(tmp_path):
    out = tmp_path / "results.jsonl"
    asked = []
    def chat(model, body, timeout=600.0):
        asked.append(body["messages"][-1]["content"])
        return reply("4" if "2+2" in asked[-1] else "reasoning light"), 0.1
    rb.run_arm("box/tiiny/m", small_cases(), out, chat=chat)
    rows = rows_of(out)
    done = {(r["arm"], r["id"]) for r in rows}
    rows[0]["errored"] = True  # one row of the first run errored: it is asked again
    done -= {(rows[0]["arm"], rows[0]["id"])}
    asked.clear()
    rb.run_arm("box/tiiny/m", small_cases(), out, chat=chat, done=done)
    assert len(asked) == 1


def test_max_usd_stops_a_cloud_arm_but_not_a_local_one(tmp_path):
    def chat(model, body, timeout=600.0):
        return reply("4", usage={"cost": 1.5}), 0.1
    rows, note = run_with(chat, tmp_path, max_usd=2.0)  # box arm: no cap
    assert len(rows) == 2 and note is None
    out = tmp_path / "cloud.jsonl"
    cases = small_cases()
    cases["tasks"] += [dict(cases["tasks"][0], id=f"t{i}") for i in range(2, 6)]
    note = rb.run_arm("cloud/x/y", cases, out, chat=chat, max_usd=2.0)
    assert len(rows_of(out)) == 2 and "2.0" in note  # 1.5 then 3.0 >= 2.0: stops


# ---- fold: errors, completeness, spend -------------------------------------------------------


def task_rows(arm, passes, *, errors=0, secs=1.0, kind="human", weight="light", **extra):
    out = [{"set": "task", "arm": arm, "id": f"{kind}{weight}{i}", "kind": kind, "weight": weight,
            "passed": ok, "seconds": secs, "errored": False, **extra} for i, ok in enumerate(passes)]
    for i in range(errors):
        out.append({**out[0], "id": f"{kind}{weight}e{i}", "errored": True, "passed": False, "error": "x", "seconds": 99})
    return out


def test_fold_leaves_errored_rows_out_of_rates_and_latency_and_counts_them():
    rows = task_rows("a", [True] * 6, secs=2.0)
    rows.append({**rows[0], "id": "humanlight9", "errored": True, "passed": False, "seconds": 500.0, "error": "503"})
    cell = rb.fold(rows)["arms"]["a"]["tasks"]["human/light"]
    assert cell["rate"] == 1.0 and cell["n"] == 6 and cell["errors"] == 1 and cell["seconds_p50"] == 2.0


def test_a_cell_with_over_a_fifth_errors_is_inconclusive_and_unranked():
    rows = task_rows("a", [True] * 5, errors=2) + task_rows("b", [True] * 7)
    folded = rb.fold(rows)
    assert folded["arms"]["a"]["tasks"]["human/light"]["status"].startswith("inconclusive")
    assert folded["prefer"]["human/light"] == ["b"]


def test_only_an_arm_that_answered_every_case_is_ranked():
    rows = task_rows("full", [True] * 7) + task_rows("part", [True] * 5)  # 5 answered of the 7 the cell holds
    folded = rb.fold(rows)
    assert folded["arms"]["part"]["tasks"]["human/light"]["status"].startswith("incomplete")
    assert folded["prefer"]["human/light"] == ["full"]


def test_fold_takes_the_last_row_of_an_arm_and_case():
    rows = task_rows("a", [True] * 5)
    rows.append({**rows[0], "passed": False, "errored": False, "at": "later"})  # a rerun of the first case, now wrong
    assert rb.fold(rows)["arms"]["a"]["tasks"]["human/light"]["rate"] == 0.8


def test_a_row_answered_by_another_model_counts_as_errored():
    rows = task_rows("box/tiiny/qwen-27b", [True] * 5, answered_by="qwen-27b")
    rows += [dict(r, arm="box/tiiny/big", answered_by="big") for r in task_rows("x", [True] * 4)]
    rows += [dict(task_rows("x", [True])[0], arm="box/tiiny/big", id="humanlight4", answered_by="small-fallback")]
    cell = rb.fold(rows)["arms"]["box/tiiny/big"]["tasks"]["human/light"]
    assert cell["n"] == 4 and cell["errors"] == 1
    assert "answered by small-fallback" in str(rb.fold(rows)["arms"]["box/tiiny/big"]["error_reasons"])
    assert rb.fold(rows)["arms"]["box/tiiny/qwen-27b"]["tasks"]["human/light"]["errors"] == 0


def test_the_median_of_an_even_count_is_the_mean_of_the_two_middles():
    rows = task_rows("a", [True] * 4)
    for r, s in zip(rows, (1.0, 2.0, 4.0, 100.0)):
        r["seconds"] = s
    assert rb.fold(rows)["arms"]["a"]["tasks"]["human/light"]["seconds_p50"] == 3.0


def test_fold_sums_spend_per_arm_sorter_rows_included():
    rows = task_rows("a", [True] * 5, usd=0.25)
    rows += [{"set": "sorter", "arm": "a", "id": f"s{i}", "kind": "code", "weight": "light", "kind_ok": True,
              "weight_ok": True, "seconds": 1.0, "errored": False, "usd": 0.5} for i in range(2)]
    folded = rb.fold(rows)
    assert folded["usd_total"] == {"a": 2.25} and folded["sorters"][0]["usd"] == 1.0


def test_sorter_errors_are_not_unreadable_and_not_ranked_when_many():
    rows = [{"set": "sorter", "arm": "a", "id": str(i), "kind": "code", "weight": "light", "seconds": 1.0,
             "kind_ok": i < 3, "weight_ok": i < 3, "errored": i >= 3, "predicted": ["code", "light"] if i < 3 else [None, None]} for i in range(10)]
    rows += [{"set": "sorter", "arm": "b", "id": str(i), "kind": "code", "weight": "light", "seconds": 1.0,
              "kind_ok": False, "weight_ok": False, "errored": False, "predicted": ["human", "heavy"]} for i in range(10)]
    got = {s["arm"]: s for s in rb.fold(rows)["sorters"]}
    assert got["a"]["errors"] == 7 and got["a"]["unreadable"] == 0 and got["a"]["status"].startswith("inconclusive")
    assert got["b"]["status"] == "ok" and rb.fold(rows)["sorters"][0]["arm"] == "b"


# ---- run: box, failures, signals ----------------------------------------------------------------


class FakeBox:
    """The clearance bench and tiiny bench helpers `run` calls, recorded."""

    def __init__(self, monkeypatch, *, found=("m1",), loaded=True, idle=None, declared=True):
        self.log, self.loaded, self.idle, self.declared = [], loaded, idle, declared
        self.found = [{"model_id": m} for m in found]
        cb = types.ModuleType("clearance_bench")
        cb.wait_until_idle = lambda box: self.idle
        cb.open_box = lambda box: "handle"
        def declare(box, seconds, **kw):
            self.log.append(("declare", seconds, kw.get("models")))
            return {"declared": seconds is not None and self.declared}
        cb.declare = declare
        cb.write_json = lambda path, data: path.write_text(json.dumps(data))
        cb.read_json = lambda path: None
        tb = types.ModuleType("tiiny_bench")
        tb.running = lambda handle: self.found
        tb.load = lambda handle, box, model: {"loaded": self.loaded}
        tb.put_back = lambda handle, found, box: self.log.append(("put_back", [r["model_id"] for r in found])) or {"ok": True}
        monkeypatch.setitem(sys.modules, "clearance_bench", cb)
        monkeypatch.setitem(sys.modules, "tiiny_bench", tb)


def status_of(out):
    return json.loads((out / "status.json").read_text())


def test_one_failing_arm_is_recorded_and_the_run_goes_on(tmp_path, monkeypatch):
    FakeBox(monkeypatch)
    ran = []
    def fake_run_arm(arm, cases, out, **kw):
        ran.append(arm)
        if arm == "own-local":
            raise rb.BatteryError("the embedder did not answer")
        if arm == "any-local":
            raise RuntimeError("boom")
    monkeypatch.setattr(rb, "run_arm", fake_run_arm)
    out = tmp_path / "out"
    rb.run(["own-local", "any-local", "embed"], small_cases(), out, only=None)
    arms = status_of(out)["arms"]
    assert ran == ["own-local", "any-local", "embed"]
    assert arms["own-local"]["state"] == "failed" and "embedder" in arms["own-local"]["why"]
    assert arms["any-local"]["why"].startswith("failed: ") and arms["embed"]["state"] == "done"


def test_a_skipped_arm_is_recorded_with_its_reason(tmp_path, monkeypatch):
    FakeBox(monkeypatch)
    def fake(arm, cases, out, **kw):
        raise rb.ArmSkipped("this context has no sorter")
    monkeypatch.setattr(rb, "run_arm", fake)
    out = tmp_path / "out"
    rb.run(["rules"], small_cases(), out, only=None)
    assert status_of(out)["arms"]["rules"] == {"state": "skipped", "why": "this context has no sorter"}


def test_sigterm_runs_the_finally_that_puts_the_box_back(tmp_path, monkeypatch):
    import os
    box = FakeBox(monkeypatch)
    def fake(arm, cases, out, **kw):
        os.kill(os.getpid(), signal.SIGTERM)
    monkeypatch.setattr(rb, "run_arm", fake)
    before = signal.getsignal(signal.SIGTERM)
    with pytest.raises(rb.Terminated):
        rb.run(["box/tiiny/m2"], small_cases(), tmp_path / "out", only=None)
    assert ("put_back", ["m1"]) in box.log and box.log[-2][1] is None  # cleared, then put back
    assert signal.getsignal(signal.SIGTERM) == before


def test_a_model_that_does_not_load_fails_its_arm_and_is_never_run(tmp_path, monkeypatch):
    box = FakeBox(monkeypatch, loaded=False)
    ran = []
    monkeypatch.setattr(rb, "run_arm", lambda arm, *a, **k: ran.append(arm))
    out = tmp_path / "out"
    rb.run(["box/tiiny/m2"], small_cases(), out, only=None)
    assert not ran and status_of(out)["arms"]["box/tiiny/m2"]["state"] == "failed"
    assert ("put_back", ["m1"]) in box.log


def test_box_arms_renew_the_busy_declaration_with_their_models(tmp_path, monkeypatch):
    box = FakeBox(monkeypatch)
    monkeypatch.setattr(rb, "run_arm", lambda *a, **k: None)
    rb.run(["box/tiiny/m1", "box/tiiny/m2"], small_cases(), tmp_path / "out", only=None)
    declares = [x for x in box.log if x[0] == "declare" and x[1] is not None]
    assert len(declares) == 2 and all(set(d[2]) == {"m1", "m2"} for d in declares)


def test_a_locked_box_skips_its_arms(tmp_path, monkeypatch):
    box = FakeBox(monkeypatch, found=())
    monkeypatch.setattr(rb, "run_arm", lambda *a, **k: pytest.fail("ran on a locked box"))
    out = tmp_path / "out"
    rb.run(["box/tiiny/m1"], small_cases(), out, only=None)
    assert "locked" in status_of(out)["arms"]["box/tiiny/m1"]["why"] and not box.log


def test_an_undeclared_box_is_not_used(tmp_path, monkeypatch):
    FakeBox(monkeypatch, declared=False)
    monkeypatch.setattr(rb, "run_arm", lambda *a, **k: pytest.fail("ran on a box nobody was told about"))
    out = tmp_path / "out"
    rb.run(["box/tiiny/m1"], small_cases(), out, only=None)
    assert status_of(out)["arms"]["box/tiiny/m1"]["state"] == "skipped"


def test_run_resumes_from_the_rows_already_answered(tmp_path, monkeypatch):
    FakeBox(monkeypatch)
    out = tmp_path / "out"
    out.mkdir()
    (out / "results.jsonl").write_text("\n".join(json.dumps(r) for r in [
        {"arm": "own-local", "id": "t1", "errored": False, "usd": None},
        {"arm": "own-local", "id": "s1", "errored": True, "error": "reset"},
        {"arm": "cloud/a/b", "id": "t1", "errored": False, "usd": 0.7}]) + "\n")
    got = {}
    monkeypatch.setattr(rb, "run_arm", lambda arm, cases, path, **kw: got.update({arm: kw}))
    rb.run(["own-local", "cloud/a/b"], small_cases(), out, only=None, max_usd=1.0)
    assert got["own-local"]["done"] == {("own-local", "t1"), ("cloud/a/b", "t1")}
    assert got["cloud/a/b"]["spent"] == 0.7 and got["cloud/a/b"]["max_usd"] == 1.0


# ---- cost and paths ---------------------------------------------------------------------------


def test_cost_prices_cloud_calls_as_an_assumption(tmp_path):
    got = rb.cost(["cloud/a/b", "own-local"], small_cases(), base=tmp_path)
    cloud = got["cloud"]
    assert cloud["arms"] == ["cloud/a/b"] and cloud["calls"] == 2
    assert cloud["assumed_usd"] == round(2 * rb.ASSUMED_USD_PER_CALL, 2) and "assum" in cloud["note"]
    assert rb.cost(["own-local"], small_cases(), base=tmp_path)["cloud"] is None


def test_the_state_folder_is_the_pronis_home_one(monkeypatch, tmp_path):
    from openjarvis.core import pronis
    monkeypatch.setattr(pronis, "home", lambda kind: tmp_path / kind / "pronis")
    assert rb.state_dir() == tmp_path / "state" / "pronis" / "bench"


# ---- gguf arms ------------------------------------------------------------------------------

FAKE_LLAMA = '''\
import json, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
argv = sys.argv[1:]
port = int(argv[argv.index("--port") + 1])
open(sys.argv[0] + ".args", "w").write(json.dumps(argv))
class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def _send(self, body):
        data = json.dumps(body).encode()
        self.send_response(200); self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        self._send({"status": "ok"})
    def do_POST(self):
        self.rfile.read(int(self.headers["content-length"]))
        self._send({"model": "x", "choices": [{"message": {"content": "code light"}, "finish_reason": "stop"}],
                    "usage": {"completion_tokens": 2}})
HTTPServer(("127.0.0.1", port), H).serve_forever()
'''


def test_a_gguf_arm_runs_on_its_own_server_and_stops_it(tmp_path, monkeypatch):
    models = tmp_path / "gguf"
    models.mkdir()
    (models / "tiny-Q4_K_M.gguf").write_bytes(b"GGUF")
    server = tmp_path / "llama-server"
    server.write_text(f"#!/bin/sh\nexec {sys.executable} {tmp_path / 'fake.py'} \"$@\"\n")
    server.chmod(0o755)
    (tmp_path / "fake.py").write_text(FAKE_LLAMA)
    monkeypatch.setenv(rb.GGUF_DIR_ENV, str(models))
    monkeypatch.setenv(rb.LLAMA_SERVER_ENV, str(server))
    out = tmp_path / "out"
    rb.run(["gguf/tiny-Q4_K_M"], small_cases(), out, only="sorter")
    status = json.loads((out / "status.json").read_text())
    assert status["arms"]["gguf/tiny-Q4_K_M"]["state"] == "done", status
    rows = rb.read_rows(out)
    assert rows and all(r["arm"] == "gguf/tiny-Q4_K_M" and not r["errored"] for r in rows)
    args = json.loads((tmp_path / "fake.py.args").read_text())
    assert args[args.index("-m") + 1] == str(models / "tiny-Q4_K_M.gguf")
    assert args[args.index("--host") + 1] == "127.0.0.1" and "-np" in args
    port = args[args.index("--port") + 1]
    import urllib.request
    with pytest.raises(OSError):
        urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2)


def test_a_gguf_arm_with_no_file_is_failed_not_run(tmp_path, monkeypatch):
    monkeypatch.setenv(rb.GGUF_DIR_ENV, str(tmp_path))
    out = tmp_path / "out"
    rb.run(["gguf/absent"], small_cases(), out, only="sorter")
    arm = json.loads((out / "status.json").read_text())["arms"]["gguf/absent"]
    assert arm["state"] == "failed" and "absent.gguf" in arm["why"]
    assert not (out / "results.jsonl").exists() or not rb.read_rows(out)


def test_an_unreadable_sorter_reply_is_kept_as_it_came(tmp_path):
    def chat(model, body, timeout=600.0):
        return reply("4" if "2+2" in body["messages"][-1]["content"] else "Code"), 0.1
    rows, _ = run_with(chat, tmp_path)
    sorter = next(r for r in rows if r["set"] == "sorter")
    assert sorter["predicted"] == [None, None] and sorter["reply"] == "Code"


# ---- the search loop: several tool turns against a fixed offline web ------------------------------


def web_case(**web) -> dict:
    tools = [{"type": "function", "function": {"name": n, "description": "", "parameters": {"type": "object"}}}
             for n in ("web_search", "fetch_url")]
    pages = {"https://a.test/hall": {"title": "Halvard Concert Hall",
                                     "text": "The hall was designed by architect Mirela Toss and opened in 1990."},
             "https://a.test/toss": {"title": "Mirela Toss", "text": "Mirela Toss, architect, was born in 1948."},
             "https://a.test/other": {"title": "Halvard Toss, sculptor", "text": "Halvard Toss was born in 1951."}}
    return {"version": 1, "sorter": [], "tasks": [
        {"id": "w1", "kind": "research", "weight": "heavy", "lang": "en", "tools": tools, "max_tokens": 300,
         "messages": [{"role": "user", "content": "When was the architect of the Halvard Concert Hall born?"}],
         "web": {"pages": pages, **web}, "grade": {"type": "all", "must": ["1948"], "none": ["1951"]}}]}


def call(name: str, **args) -> dict:
    return {"choices": [{"message": {"content": "", "tool_calls": [
        {"id": f"c-{name}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}}],
        "usage": {"completion_tokens": 10, "cost": 0.001}}


def test_a_search_task_runs_its_tool_turns_against_the_fixed_web_and_grades_the_last_answer(tmp_path):
    script = [call("web_search", query="Halvard Concert Hall architect"),
              call("fetch_url", url="https://a.test/hall"),
              call("fetch_url", url="https://a.test/toss"),
              reply("She was born in 1948.", usage={"completion_tokens": 6, "cost": 0.001})]
    seen = []
    def fake(model, body, timeout=600.0):
        seen.append(body)
        return script[len(seen) - 1], 1.0
    rows, _ = run_with(fake, tmp_path, web_case())
    (row,) = rows
    assert row["passed"] and row["cell"] == "search/heavy" and row["steps"] == 4
    assert [c[0] for c in row["tool_calls"]] == ["web_search", "fetch_url", "fetch_url"]
    assert row["seconds"] == 4.0 and row["completion_tokens"] == 36 and row["usd"] == pytest.approx(0.004)
    tool_replies = [m["content"] for m in seen[-1]["messages"] if m["role"] == "tool"]
    assert "https://a.test/hall" in tool_replies[0]  # the search listed the page
    assert "born in 1948" in tool_replies[2]  # and the fetch handed back its text
    assert all(b["tools"] for b in seen)


def test_a_search_task_out_of_steps_fails_and_is_no_error(tmp_path):
    rows, _ = run_with(lambda m, b, timeout=600.0: (call("web_search", query="hall"), 0.5), tmp_path,
                       web_case(max_steps=3))
    (row,) = rows
    assert row["steps"] == 3 and not row["passed"] and not row["errored"] and row["out_of_steps"]


def test_the_fixed_web_ranks_by_query_words_and_says_what_is_absent():
    pages = web_case()["tasks"][0]["web"]["pages"]
    found = rb.web_search(pages, "Mirela Toss architect")
    assert found.index("https://a.test/toss") < found.index("https://a.test/other")
    assert "No results" in rb.web_search(pages, "zzzz qqqq")
    assert "No page at" in rb.fetch_page(pages, "https://a.test/nowhere")
    assert "born in 1948" in rb.fetch_page(pages, " https://a.test/toss ")


def test_search_cells_fold_apart_from_the_single_turn_research_cells_and_propose_no_order():
    rows = [{**r, "id": "w" + r["id"]} for r in task_rows("a", [True] * 5, kind="research", weight="light", cell="search/light")]
    rows += task_rows("a", [False] * 5, kind="research", weight="light")
    tasks = rb.fold(rows)["arms"]["a"]["tasks"]
    assert tasks["search/light"]["rate"] == 1.0 and tasks["research/light"]["rate"] == 0.0
    prefer = rb.fold(rows)["prefer"]
    assert set(prefer) == {f"{k}/{w}" for k in rb.KINDS for w in rb.WEIGHTS}  # no search cell among them


@pytest.mark.skipif(not CASES.exists(), reason="routing_cases.json not generated yet")
def test_each_shipped_search_task_has_its_answer_on_a_page_and_never_in_the_question():
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    web = [t for t in cases["tasks"] if t.get("web")]
    assert len(web) >= 14 and {t["weight"] for t in web} == {"light", "heavy"}
    for t in web:
        pages = t["web"]["pages"]
        assert len(pages) >= 3, t["id"]
        page_text = rb.canon(" ".join(p["title"] + " " + p["text"] for p in pages.values()))
        question = rb.canon(" ".join(m["content"] for m in t["messages"]))
        wanted = t["grade"].get("any") or t["grade"].get("must")
        assert not any(rb._has(w, question) for w in wanted), t["id"]
        assert {f["function"]["name"] for f in t["tools"]} == {"web_search", "fetch_url"}, t["id"]
        fact = t["web"]["fact"]
        assert fact in page_text and fact not in question, t["id"]


def test_a_value_in_the_prompts_angle_brackets_is_the_value():
    # "Finish with exactly: YEAR=<year>" is echoed with its brackets by some models (Lucy, 2026-12-12).
    assert rb.grade({"type": "contains", "any": ["year=1948"]}, reply("Born then.\n\nYEAR=<1948>"))
    assert not rb.grade({"type": "contains", "any": ["year=1948"]}, reply("YEAR=<19480>"))


def test_a_bare_number_answers_a_question_that_asks_for_the_number_only():
    # t-077 asks "Antwoord alleen met de hoogte"; "64" is that answer (Qwen3.5-0.8B, 2026-12-12).
    case = next(t for t in json.loads(CASES.read_text(encoding="utf-8"))["tasks"] if t["id"] == "t-077")
    for right in ("64", "64 meter", "De toren is 64 m hoog."):
        assert rb.grade(case["grade"], reply(right)), right
    for wrong in ("48", "48 meter", "164", "1464"):
        assert not rb.grade(case["grade"], reply(wrong)), wrong


def test_a_search_task_tells_the_model_todays_date():
    # t-079 and t-084 ask for the price or hour "now" between a 2024 page and a 2026 change; without a date, 120 is a fair answer.
    web = [t for t in json.loads(CASES.read_text(encoding="utf-8"))["tasks"] if t.get("web")]
    assert web
    for t in web:
        assert "Today is 12 December 2026." in t["messages"][0]["content"], t["id"]


def test_the_proposed_order_puts_quality_before_speed_until_too_slow_to_use():
    # The owner, 2026-12-12: quality ranks above speed, once a model is quick enough to be usable.
    rows = []
    for arm, oks, secs in (("small", 5, 0.5), ("sure", 7, 4.0), ("tie", 7, 2.0), ("slow", 7, 30.0)):
        for weight in ("light", "heavy"):
            rows += [{"set": "task", "arm": arm, "id": f"{weight}{i}", "kind": "human", "weight": weight,
                      "passed": i < oks, "seconds": secs} for i in range(7)]
    folded = rb.fold(rows)
    assert folded["usable_seconds"] == rb.USABLE_SECONDS
    assert folded["prefer"]["human/light"] == ["tie", "sure", "small"]  # slow is past the light limit
    assert folded["prefer"]["human/heavy"] == ["tie", "sure", "slow", "small"]
    assert rb.fold(rows, usable={"light": 60, "heavy": 60})["prefer"]["human/light"] == ["tie", "sure", "slow", "small"]


# ---- review, 2026-12-13 ---------------------------------------------------------------------


@pytest.mark.parametrize("steps", [0, -1, "6", True, 2.5])
def test_a_search_task_needs_a_whole_number_of_steps_from_one(steps):
    with pytest.raises(rb.BatteryError, match="max_steps"):
        rb.check_cases({**web_case(max_steps=steps), "sorter": small_cases()["sorter"]})


@pytest.mark.parametrize("secs, ranked", [(10.0, True), (10.01, False)])
def test_a_light_cell_ranks_an_arm_up_to_its_usable_seconds_inclusive(secs, ranked):
    assert rb.USABLE_SECONDS["light"] == 10.0
    prefer = rb.fold(task_rows("a", [True] * rb.MIN_ROWS, secs=secs))["prefer"]["human/light"]
    assert prefer == (["a"] if ranked else [])


def test_an_arm_with_no_measured_seconds_is_never_ranked_as_usable():
    rows = task_rows("timed", [True] * rb.MIN_ROWS, secs=3.0) + task_rows("untimed", [True] * rb.MIN_ROWS, secs=None)
    folded = rb.fold(rows)
    assert folded["arms"]["untimed"]["tasks"]["human/light"]["seconds_p50"] is None
    assert folded["prefer"]["human/light"] == ["timed"]


def test_resume_asks_an_errored_search_row_again_and_skips_an_answered_one(tmp_path):
    script = [call("web_search", query="Halvard Concert Hall architect"), reply("Born in 1948.")]
    asked = []
    def fake(model, body, timeout=600.0):
        asked.append(body)
        return script[(len(asked) - 1) % 2], 1.0
    rows, _ = run_with(fake, tmp_path, web_case())
    assert rows[0]["passed"] and len(asked) == 2
    asked.clear()
    run_with(fake, tmp_path, web_case(), done={(rows[0]["arm"], rows[0]["id"])})
    assert asked == []
    run_with(fake, tmp_path, web_case(), done=set())
    assert len(asked) == 2
