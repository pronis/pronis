# claude1-runN-spec

67 rows of an expected 68 (17 turn(s) x 4 variant(s) x 1 repeat(s)).

## Gate pass rate

| variant | runs | passed | pass rate | per-repeat |
| --- | --- | --- | --- | --- |
| `lane-opus-plan` | 17 | 8 | 0.47 | 0.47 |
| `lane-tiiny-plan` | 16 | 8 | 0.50 | 0.50 |
| `coder-context` | 17 | 11 | 0.65 | 0.65 |
| `coder-reply16k` | 17 | 14 | 0.82 | 0.82 |

## Spread of every measure

Mean alone hides the variance this harness exists to measure, so low/high and the spread between them are reported beside it.

| variant | measure | n | mean | low | high | spread |
| --- | --- | --- | --- | --- | --- | --- |
| `lane-opus-plan` | `cost_usd` | 17 | 0.238 | 0.030 | 0.860 | 0.830 |
| `lane-opus-plan` | `turns` | 17 | 3.176 | 3.000 | 4.000 | 1.000 |
| `lane-opus-plan` | `wall_clock_s` | 17 | 1482.468 | 161.707 | 3612.166 | 3450.458 |
| `lane-opus-plan` | `diff_files_touched` | 17 | 1.647 | 0.000 | 5.000 | 5.000 |
| `lane-opus-plan` | `diff_lines_changed` | 17 | 16.824 | 0.000 | 51.000 | 51.000 |
| `lane-opus-plan` | `file_overlap_precision` | 9 | 0.863 | 0.500 | 1.000 | 0.500 |
| `lane-opus-plan` | `file_overlap_recall` | 9 | 1.000 | 1.000 | 1.000 | 0.000 |
| `lane-tiiny-plan` | `cost_usd` | 16 | 0.168 | 0.033 | 0.336 | 0.303 |
| `lane-tiiny-plan` | `turns` | 16 | 3.250 | 3.000 | 5.000 | 2.000 |
| `lane-tiiny-plan` | `wall_clock_s` | 16 | 849.100 | 164.705 | 3371.556 | 3206.851 |
| `lane-tiiny-plan` | `diff_files_touched` | 16 | 1.250 | 0.000 | 4.000 | 4.000 |
| `lane-tiiny-plan` | `diff_lines_changed` | 16 | 9.500 | 0.000 | 42.000 | 42.000 |
| `lane-tiiny-plan` | `file_overlap_precision` | 8 | 0.958 | 0.667 | 1.000 | 0.333 |
| `lane-tiiny-plan` | `file_overlap_recall` | 8 | 0.875 | 0.500 | 1.000 | 0.500 |
| `coder-context` | `cost_usd` | 17 | 0.013 | 0.000 | 0.215 | 0.215 |
| `coder-context` | `turns` | 17 | 1.000 | 1.000 | 1.000 | 0.000 |
| `coder-context` | `wall_clock_s` | 17 | 608.547 | 77.060 | 1803.817 | 1726.757 |
| `coder-context` | `diff_files_touched` | 17 | 1.471 | 0.000 | 3.000 | 3.000 |
| `coder-context` | `diff_lines_changed` | 17 | 30.588 | 0.000 | 221.000 | 221.000 |
| `coder-context` | `file_overlap_precision` | 15 | 1.000 | 1.000 | 1.000 | 0.000 |
| `coder-context` | `file_overlap_recall` | 15 | 0.706 | 0.333 | 1.000 | 0.667 |
| `coder-reply16k` | `cost_usd` | 17 | 0.003 | 0.000 | 0.029 | 0.029 |
| `coder-reply16k` | `turns` | 17 | 1.000 | 1.000 | 1.000 | 0.000 |
| `coder-reply16k` | `wall_clock_s` | 17 | 617.333 | 42.396 | 1804.244 | 1761.849 |
| `coder-reply16k` | `diff_files_touched` | 17 | 1.529 | 0.000 | 3.000 | 3.000 |
| `coder-reply16k` | `diff_lines_changed` | 17 | 24.529 | 0.000 | 72.000 | 72.000 |
| `coder-reply16k` | `file_overlap_precision` | 16 | 1.000 | 1.000 | 1.000 | 0.000 |
| `coder-reply16k` | `file_overlap_recall` | 16 | 0.667 | 0.250 | 1.000 | 0.750 |

## Per task

Passes out of runs for each task. The last column compares each variant with its baseline (`lane-opus-plan`, the first variant, unless the variant names another): a task flips up when the variant's pass rate on it exceeds the baseline's by at least 0.5, down when it falls short by as much. Self-comparison lanes are shown but never counted. The first column is the untouched start state graded the same way: a task whose start already passes is trivial, cannot show a flip, and is left out of the flips and Unlocked counts.

| task | start | `lane-opus-plan` | `lane-tiiny-plan` | `coder-context` | `coder-reply16k` | flips |
| --- | --- | --- | --- | --- | --- | --- |
| `0b6452afeef37ca37b4a39f26a663a64010a294f` | fail | 0/1 | 1/1 | 0/1 | 1/1 | lane-tiiny-plan: fail→pass; coder-reply16k: fail→pass |
| `1c0f895991d545e879abecb405763f512077d8b8` | fail | 1/1 | 0/1 | 1/1 | 1/1 | lane-tiiny-plan: pass→fail |
| `21692bb0f360d6fff85783fd526864db6ff97033` | fail | 0/1 | 0/1 | 1/1 | 1/1 | coder-context: fail→pass |
| `2dc3bcad3c4b4ebbeac6eb93a6ad3219a4a74ae5` | fail | 1/1 | 1/1 | 1/1 | 1/1 | — |
| `364690e2bfd9947b0141185958f4e8ba2d93c0ba` | fail | 1/1 | 1/1 | 0/1 | 0/1 | coder-context: pass→fail |
| `398bf829d78fc8994a94babb803f9bbb4042ab00` | fail | 0/1 | 0/1 | 0/1 | 0/1 | — |
| `4cdcc85a4bf6d9461a56cf414001805385775d82` | fail | 0/1 | 0/1 | 0/1 | 1/1 | coder-reply16k: fail→pass |
| `6d1c85c354c485cc39d682b090bcd63fde976ba0` | fail | 1/1 | 0/1 | 0/1 | 1/1 | lane-tiiny-plan: pass→fail; coder-context: pass→fail; coder-reply16k: fail→pass |
| `6ed72ff2fd832ba7c66864d40778a127ea4d3972` | fail | 1/1 | 1/1 | 1/1 | 1/1 | — |
| `77830816c2be0a90bb45885a7fe931c0fc6d2289` | fail | 1/1 | 1/1 | 1/1 | 0/1 | coder-reply16k: pass→fail |
| `8656f08d532b2dc9772656f4ea62133e311dd645` | fail | 1/1 | 1/1 | 0/1 | 1/1 | coder-context: pass→fail; coder-reply16k: fail→pass |
| `8a39f44566e2ec17bd46d95b3bc3c15925da0624` | fail | 0/1 | 0/1 | 1/1 | 1/1 | coder-context: fail→pass |
| `a0d7472a274a88d91cc7641333b7f7c1bbc2a9a2` | fail | 0/1 | 1/1 | 1/1 | 1/1 | lane-tiiny-plan: fail→pass; coder-context: fail→pass |
| `ae26333b3900f5f84ea99815b7e97349cfa436c1` | fail | 0/1 | 0/1 | 1/1 | 1/1 | coder-context: fail→pass |
| `d312304b6032851a0f9ead94c7eea83bdc3bf56a` | fail | 0/1 | — | 1/1 | 1/1 | coder-context: fail→pass |
| `d4effb414ffa0f17cbe98ec42c3a3c0da0c845d8` | fail | 1/1 | 1/1 | 1/1 | 1/1 | — |
| `e054984d412b3080009fea02aaccc4ae7519a0b1` | fail | 0/1 | 0/1 | 1/1 | 1/1 | coder-context: fail→pass |

## Unlocked

| variant | flipped up | flipped down |
| --- | --- | --- |
| `lane-tiiny-plan` | 2 | 2 |
| `coder-context` | 6 | 3 |
| `coder-reply16k` | 4 | 1 |

## Cost per solved task

Summed `cost_usd` of every run of the variant, divided by its passed runs.

| variant | total cost | passed | cost per solved |
| --- | --- | --- | --- |
| `lane-opus-plan` | 4.049 | 8 | 0.506 |
| `lane-tiiny-plan` | 2.696 | 8 | 0.337 |
| `coder-context` | 0.215 | 11 | 0.020 |
| `coder-reply16k` | 0.047 | 14 | 0.003 |

## Verdict

**No winner named.** no self-comparison lane in this plan, so this run has no measurement of its own noise. Any difference below could be run-to-run variation. Add `self_comparison = true` to `[plan]` and rerun.
