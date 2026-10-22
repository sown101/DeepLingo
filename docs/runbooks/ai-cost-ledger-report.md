# AI cost report from the ledger (M2.3)

Read-only report of what the cost ledger recorded: `backend/scripts/learning/ledger_cost_report.py`, reading
`v3.ai_cost_call_charges`. It is the ledger's companion to the log report (`llm_cost_report.py`, unchanged); the log
report prices calls from `llm_usage` lines, this one reports the ledger's own rows. Nothing is written, no model is
called, no migration is involved.

## Run

From `backend/`, against a database you are authorized to read (never assume development):

```bash
python3 -m scripts.learning.ledger_cost_report --dsn-env DEEPLINGO_LEDGER_PG_DSN --from 2026-10-01 --to 2026-10-31 --json report.json --csv report.csv
```

The DSN is read from the named environment variable and never printed. The DSN should be a read-only role; the
report also sets the session read-only itself. From exported rows (offline, for review or tests):

```bash
python3 -m scripts.learning.ledger_cost_report --rows-json rows.json --json report.json --csv report.csv
```

Days are UTC. `--from` and `--to` are inclusive. A row's day is the UTC day of `requested_at`.

## What each number means

| Column | Meaning |
|---|---|
| `actual_known_usd` | Real cost of settled calls, counted once. |
| `conservative_usd` | Charged in full without a known real cost: a settle with no actual cost, an overdue reservation never settled (whether or not a sweep ran), or an expired call. |
| `charged_usd` | The ledger's charge. Always `actual_known_usd + conservative_usd`; a row where it does not add up is an `inconsistent_rows` and the group is partial. |
| `open_reserved_usd` | Reserved and not yet expired. Not charged yet; shown so an open budget is visible. |
| `late_actual_usd` | Cost reported after expiry. Information only: never added to any total. |
| `total_actual_usd` | Written only when `status` is `complete`. Otherwise empty. |
| `status` | `complete` or `partial`. |
| `reasons` | Why a group is partial: `open_reservations`, `overdue_unsettled`, `expired_unsettled`, `settled_without_actual`, `late_bound_violation`, `unattributed_calls`, `inconsistent_rows`, `charge_does_not_add_up`. |

Empty CSV cells mean "not known", never 0.

## Rules that prevent double counting

- A late settle (after expiry) is recorded in `late_actual_usd` and is not added to the charge: the charge stays the
  reservation.
- A `bound_violation` on a settled call is a cost above its reservation that is in `actual_known_usd` once. It is counted
  in `bound_violations` and does not make a complete group partial.
- A `bound_violation` on an expired call means the real overrun was never charged, so the group is partial
  (`late_bound_violation`).
- Rows are grouped by UTC day, model, price version, kind and work key (the region or video). Totals are sums of the
  groups.

## Limits

- Completeness is about what the ledger holds. A model call that never reached the ledger (recording off, or an
  unrecorded request) is not in the report, and the report cannot say so.
- The ledger has no tokens; this report does not recompute cost from tokens and does not check provider invoices.
- A reservation is charged in full until it is settled, so `conservative_usd` can exceed the real cost. That is the
  design; the report keeps it visible rather than hiding it.
- Study-session (M2.3s) costs are not in the ledger yet and are not in this report.
