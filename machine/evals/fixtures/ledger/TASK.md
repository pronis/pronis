# Task: exact amounts, filters, budgets and a monthly report

The `ledger` CLI (`python -m ledger`, entry point `ledger.cli.main(argv) -> int`) records
expenses in a JSON file. Extend it as follows. Output lines are tab-separated. Every amount
printed or stored has exactly two decimal places. Run the tests with `python -m pytest`;
test files live in `tests/` and are named `check_*.py`, which is the only name it collects.

## 1. Exact amounts

- Amounts are exact decimals, never floats. The file stores each amount as a string with
  two decimals (`"12.50"`).
- A ledger file written before this change stores amounts as JSON numbers (`12.5`). It
  must still load.
- `add` refuses an amount that is not a number, is zero or negative, or has more than two
  decimal places (`1.005`). A refused command exits with code 2, prints a message containing
  `error:` on stderr, and writes nothing.

## 2. Filters on `list`

- `list --category <name>` shows only that category.
- `list --month YYYY-MM` shows only that month.
- The two flags combine. Output stays oldest first, in the existing line format.

## 3. Budgets

- `budget set <category> <amount>` stores a monthly budget for a category, replacing any
  earlier one. The amount is validated like `add`'s, with the same exit code 2 on refusal.
- The file keeps budgets beside the entries:
  `{"entries": [...], "budgets": {"food": "200.00"}}`. A file with no `budgets` key has no
  budgets. Adding an entry must never drop existing budgets.
- `budget list` prints one line per budget, sorted by category: `food\t200.00`.

## 4. `report --month YYYY-MM`

One line per category that has spending in that month or has a budget, sorted by category:

```
<category>\t<spent>\t<budget>\t<remaining><flag>
```

- `spent` is that category's total for the month (`0.00` when there is none).
- `budget` and `remaining` (budget minus spent) are `-` when the category has no budget.
- `flag` is ` !` (a space and an exclamation mark) when spent is greater than the budget,
  otherwise nothing.
- Negative amounts print with a leading minus: `-2.50`.

The last line is always:

```
TOTAL\t<all spending that month>\t<sum of all budgets>\t<sum of budgets minus all spending>
```

A month argument that is not `YYYY-MM` exits with code 2 and an `error:` message.

Example, for a month where food spent 42.50 against 40.00, rent 900.00 against 900.00, travel
45.25 with no budget, and books has a 20.00 budget and no spending:

```
books	0.00	20.00	20.00
food	42.50	40.00	-2.50 !
rent	900.00	900.00	0.00
travel	45.25	-	-
TOTAL	987.75	960.00	-27.75
```
