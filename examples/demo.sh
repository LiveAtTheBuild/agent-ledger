#!/usr/bin/env bash
# End-to-end demo in a throwaway directory. Run: bash examples/demo.sh
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
export LEDGER_DIR="$(mktemp -d)"
mkdir -p "$LEDGER_DIR/watchers" && cp "$HERE"/examples/watchers/*.json "$LEDGER_DIR/watchers/"
L="python3 $HERE/ledger.py --actor demo"
$L add TODO-1 --title "Send Q4 report to accountant" --kind todo --owner me --due 2026-12-01 --next "attach PDF"
$L reconcile
echo "--- due now:"; $L due
echo "--- closing without evidence is refused:"; $L close TODO-1 || true
$L close TODO-1 --evidence "msg:18c2f0 sent 2026-12-02 09:14" --resolution "report sent"
$L update BILL-1002 --verified
echo "--- everything active:"; $L due --all
$L render
echo "--- audit trail:"; wc -l "$LEDGER_DIR/events.jsonl"
