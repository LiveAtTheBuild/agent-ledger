# agent-ledger

**A deterministic ledger for the things a person (or a fleet of AI agents) must not forget: bills, renewals, refunds, replies, cases.**

Chat-based agents are great at doing work and bad at remembering it. A renewal slips, a refund is "in progress" for three weeks, two agents both think the other one followed up. `agent-ledger` fixes that with one small, boring rule set and a single writer.

I built it for my own team of AI agents after a missed renewal made it obvious that "the agent will remember" is not a system. It is one Python file with no dependencies.

## The rules it enforces

1. **One obligation per item.** No bundled rows, no hand-typed totals. Totals are computed.
2. **Closing needs evidence.** `close` refuses without `--evidence` (a message id, receipt, statement, or `chat:<id> <time>` when the owner says it is done).
3. **Single writer.** Everything goes through `ledger.py`; `items.json` is never edited by hand.
4. **Append-only history.** Every change is written to `events.jsonl` with who, when, before and after.
5. **Watchers feed it, they don't overrule it.** `reconcile` merges watcher feeds (bill trackers, order trackers, case trackers) idempotently:
   - it never reopens a closed item; disagreements print `CONFLICT` and change nothing,
   - a watcher saying "paid" moves a bill only to `PAID_UNCONFIRMED`,
   - a watcher closes an item only if it carries evidence.
6. **Every reminder is verified first.** Reconcile, check the source of truth, `update --verified`, then surface only items that are still active.

## Quick start

```bash
export LEDGER_DIR=./data          # defaults to ./data next to ledger.py
python3 ledger.py add RENEW-1 --title "Domain renewal" --kind subscription --due 2026-12-20 --owner me
python3 ledger.py due --all
python3 ledger.py close RENEW-1 --evidence "msg:abc123 receipt 2026-12-18"
python3 ledger.py render           # TSV/JSON views, e.g. to paste into a spreadsheet
```

Try the full flow in a scratch directory: `bash examples/demo.sh`. Run the tests: `python3 -m unittest discover -s tests`.

## Commands

```
add ID --title T [--kind K --who W --amount N --due YYYY-MM-DD --status S --next TXT --owner O --source SRC --verify Q --parent P --notes N --nudge DATE --evidence E]
close ID --evidence E [--resolution TXT] [--dropped]
update ID [--status S] [--evidence E] [--notes N] [--next TXT] [--due D] [--nudge D] [--verified] ...
reconcile            # merge watcher feeds from $LEDGER_DIR/watchers/*.json
due [--all] [--json] # active items due or past their next nudge
render [--ack]       # open view + closed rows not yet archived, as TSV and JSON
```

Statuses: `OPEN`, `WAITING`, `PAID_UNCONFIRMED`, `FYI` (never nudged), `DONE`, `DROPPED`.

## Watcher feed format

```json
{"items": [{"id": "BILL-1001", "title": "Acme Hosting invoice", "kind": "bill",
            "amount": 49.0, "due": "2026-12-15", "status": "OPEN", "evidence": []}]}
```

Drop any number of these in `$LEDGER_DIR/watchers/`. Items match on `source` (default `<file>:<id>`).

## Why it works with agents

Agents can call a CLI reliably and can't "forget" an `OPEN` row. The evidence requirement means an agent can't mark something done because it feels done; it has to point at a receipt. The event log means I can always answer "who changed this and why".

Stack: Python 3 standard library. Built while running a Grok Bot team.
