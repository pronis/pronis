#!/usr/bin/env python3
"""Empty the model log's text past its days: the Background panel's `trim-model-log` job.

context keeps every request to a model and its reply word for word, which on a box
used all day adds about half a gigabyte a day. This asks it, over
`POST /v1/context/drop-text`, to empty the text older than `PRONIS_MODEL_LOG_DAYS`
(the panel's "keeps ... days", 7 when unset) until none is left. Each row keeps when,
who, the model and its token counts. context does the writing, so its database has one
writer. The text cannot be brought back, which is why the job ships switched off.

Run by `runner.py`; by hand: `engine/.venv/bin/python background/trim_model_log.py`.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import runner  # noqa: E402
from openjarvis.core.pronis import env as pronis_env  # noqa: E402

URL = runner.TOKEN_METER_URL.removesuffix("/v1/tokens/spent") + "/v1/context/drop-text"
DEFAULT_DAYS = 7
#: One call empties for at most 50 seconds before it answers (context's `DROP_TEXT_S`).
TIMEOUT_S = 120
#: The first pass on a log from before incremental vacuum rewrites it whole and holds context's
#: loop past one call's timeout (5 GB: about 105 s, 2026-12-26), so a timed-out call is asked
#: again, behind the rewrite, this many times.
TRIES = 5
RETRY_WAIT_S = 5


def main() -> int:
    raw = pronis_env("PRONIS_MODEL_LOG_DAYS") or str(DEFAULT_DAYS)
    try:
        days = int(raw)
    except ValueError:
        days = 0
    if days < 1:
        print(f"trim-model-log: {raw!r} is not a whole number of days from 1", file=sys.stderr)
        return 2
    token = runner.token_for(runner.read_tokens(runner.TOKEN_DIR, runner.TOKEN_FILE), runner.SCHEDULER)
    if token is None:
        print(f"trim-model-log: no usable token in {runner.TOKEN_DIR}", file=sys.stderr)
        return 1
    emptied, more, tries = 0, True, TRIES
    while more:
        request = urllib.request.Request(
            URL, data=json.dumps({"days": days}).encode(), method="POST",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
                answer = json.loads(response.read())
            emptied, more = emptied + answer["emptied"], answer["more"]
        except TimeoutError:
            tries -= 1
            if tries:
                time.sleep(RETRY_WAIT_S)
                continue
            print(f"trim-model-log: context did not answer {TRIES} times in {TIMEOUT_S} s "
                  f"after {emptied} emptied", file=sys.stderr)
            return 1
        except urllib.error.HTTPError as err:
            print(f"trim-model-log: context answered {err.code} after {emptied} emptied: "
                  f"{err.read(300).decode(errors='replace')}", file=sys.stderr)
            return 1
        except (OSError, ValueError, KeyError, TypeError) as err:
            print(f"trim-model-log: no usable answer from context after {emptied} emptied: {err!r}", file=sys.stderr)
            return 1
    said = f"Emptied the text of {emptied:,} model calls older than {days} days."
    print(said)
    report = pronis_env("PRONIS_JOB_REPORT")
    if report and emptied:
        Path(report).write_text(said, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
