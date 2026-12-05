#!/usr/bin/env python3
"""agent-ledger: a deterministic, evidence-gated ledger of obligations for humans and AI agents.

Stdlib only. Every write goes through this file. See README.md.
"""
import argparse, json, os, sys, datetime as dt, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("LEDGER_DIR") or os.path.join(HERE, "data")   # where items.json lives
WATCH_DIR = os.path.join(DATA, "watchers")                           # watcher feeds for `reconcile`
ITEMS = os.path.join(DATA, "items.json")
EVENTS = os.path.join(DATA, "events.jsonl")
RENDER_DIR = os.path.join(DATA, "render")
os.makedirs(DATA, exist_ok=True)

STATUSES = ["OPEN", "WAITING", "PAID_UNCONFIRMED", "FYI", "DONE", "DROPPED"]
ACTIVE = {"OPEN", "WAITING", "PAID_UNCONFIRMED"}      # surfaced by `due`
CLOSED = {"DONE", "DROPPED"}
FIELDS = ["id", "title", "kind", "counterparty", "amount", "due", "status",
          "next_action", "owner", "evidence", "source", "verify_query",
          "parent_id", "notes", "opened", "last_verified_at", "next_nudge",
          "last_nudged", "closed_at", "resolution", "done_tab_pushed"]
KINDS = ["bill", "todo", "rma", "case", "reply", "subscription", "order", "fyi"]
OPEN_COLS = ["ID", "Item", "Kind", "Who/Org", "Amount", "Due", "Status",
             "Next action", "Owner", "Evidence", "Source", "Last verified",
             "Next nudge", "Notes"]
DONE_COLS = ["ID", "Item", "Category", "Who/Org", "Thread/Msg ID", "Next action",
             "Owner", "Date opened", "Due/Nudge date", "Last nudged", "Status",
             "Notes", "Date closed", "Resolution"]


def now_et():
    # Local clock with UTC offset.
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def today():
    return dt.date.today().isoformat()


def load():
    if not os.path.exists(ITEMS):
        return {"meta": {"schema": 1, "open_tab_rows": 0}, "items": {}}
    with open(ITEMS) as f:
        return json.load(f)


def save(db):
    fd, tmp = tempfile.mkstemp(dir=DATA, prefix=".items.", suffix=".tmp")
    with os.fdopen(fd, "w") as f:
        json.dump(db, f, indent=1, sort_keys=True)
        f.write("\n")
    os.chmod(tmp, 0o644)
    os.replace(tmp, ITEMS)


def log(event, item_id, actor, **detail):
    rec = {"ts": now_et(), "event": event, "id": item_id, "actor": actor}
    rec.update(detail)
    with open(EVENTS, "a") as f:
        f.write(json.dumps(rec, sort_keys=True) + "\n")


def new_item(**kw):
    it = {k: None for k in FIELDS}
    it["evidence"] = []
    it["done_tab_pushed"] = False
    it["opened"] = today()
    it.update({k: v for k, v in kw.items() if v is not None})
    if it["status"] not in STATUSES:
        raise SystemExit(f"bad status {it['status']}; use one of {STATUSES}")
    return it


def find_by_source(db, source):
    for it in db["items"].values():
        if it.get("source") == source:
            return it
    return None


# ---------------------------------------------------------------- commands
def cmd_add(db, a):
    if a.id in db["items"]:
        raise SystemExit(f"{a.id} exists; use update")
    if a.status in CLOSED:
        raise SystemExit("add as open, then `close --evidence`")
    it = new_item(id=a.id, title=a.title, kind=a.kind, counterparty=a.who,
                  amount=a.amount, due=a.due, status=a.status,
                  next_action=a.next, owner=a.owner, source=a.source,
                  verify_query=a.verify, parent_id=a.parent, notes=a.notes,
                  next_nudge=a.nudge)
    if a.evidence:
        it["evidence"] = list(a.evidence)
    db["items"][a.id] = it
    log("add", a.id, a.actor, item=it)
    print(f"added {a.id}")


def _get(db, item_id):
    if item_id not in db["items"]:
        raise SystemExit(f"no item {item_id}")
    return db["items"][item_id]


def cmd_close(db, a):
    if not a.evidence:
        raise SystemExit("close requires --evidence (a message id, receipt, statement, or chat:<msg id> <time>)")
    it = _get(db, a.id)
    status = "DROPPED" if a.dropped else "DONE"
    ev = [e for e in a.evidence if e not in it["evidence"]]
    if it["status"] == status and not ev:
        print(f"{a.id} already {status}; no change")
        return
    before = it["status"]
    it["evidence"] += ev
    it["status"] = status
    it["closed_at"] = it["closed_at"] or now_et()
    it["resolution"] = a.resolution or it["resolution"] or "; ".join(a.evidence)
    it["last_verified_at"] = now_et()
    log("close", a.id, a.actor, before=before, after=status, evidence=ev,
        resolution=it["resolution"])
    print(f"{a.id}: {before} -> {status}")


def cmd_update(db, a):
    it = _get(db, a.id)
    changes = {}
    for flag, field in [("title", "title"), ("kind", "kind"), ("who", "counterparty"),
                        ("amount", "amount"), ("due", "due"), ("next", "next_action"),
                        ("owner", "owner"), ("source", "source"), ("verify", "verify_query"),
                        ("parent", "parent_id"), ("notes", "notes"), ("nudge", "next_nudge"),
                        ("nudged", "last_nudged")]:
        v = getattr(a, flag)
        if v is not None and it.get(field) != v:
            changes[field] = [it.get(field), v]
            it[field] = v
    if a.status:
        if a.status in CLOSED:
            raise SystemExit("use `close --evidence` to close")
        if a.status == "PAID_UNCONFIRMED" and not a.evidence:
            raise SystemExit("PAID_UNCONFIRMED needs --evidence")
        if it["status"] != a.status:
            changes["status"] = [it["status"], a.status]
            if it["status"] in CLOSED:
                it["closed_at"] = None
                it["done_tab_pushed"] = False
            it["status"] = a.status
    for e in a.evidence or []:
        if e not in it["evidence"]:
            it["evidence"].append(e)
            changes.setdefault("evidence_added", []).append(e)
    if a.verified:
        it["last_verified_at"] = now_et()
        changes["last_verified_at"] = it["last_verified_at"]
    if not changes:
        print(f"{a.id}: no change")
        return
    log("update", a.id, a.actor, changes=changes)
    print(f"{a.id}: updated {sorted(changes)}")


# ---------------------------------------------------------------- reconcile
def _read(name):
    p = os.path.join(WATCH_DIR, name)
    if not os.path.exists(p):
        return None
    with open(p) as f:
        return json.load(f)


def _upsert(db, report, source, proposed, actor="reconcile"):
    """Create or update a watcher-backed item. Never reopens; reports conflicts."""
    it = find_by_source(db, source)
    st = proposed.pop("status")
    ev = proposed.pop("evidence", [])
    if it is None:
        iid = proposed.pop("id")
        if iid in db["items"]:
            iid = f"{iid}-{source.split(':')[0]}"
        it = new_item(id=iid, status=st, source=source, evidence=ev, **proposed)
        if st in CLOSED:
            it["closed_at"] = now_et()
            it["resolution"] = it["resolution"] or "closed by watcher: " + "; ".join(ev)
        db["items"][iid] = it
        log("add", iid, actor, item=it)
        report.append(f"NEW {iid} [{st}] {it['title']}")
        return
    proposed.pop("id", None)
    rank = {"OPEN": 0, "WAITING": 0, "FYI": 0, "PAID_UNCONFIRMED": 1, "DONE": 2, "DROPPED": 2}
    changes = {}
    if st != it["status"]:
        if rank[st] > rank[it["status"]] and (st != "DONE" or ev):
            changes["status"] = [it["status"], st]
            it["status"] = st
            if st in CLOSED:
                it["closed_at"] = now_et()
                it["resolution"] = it["resolution"] or "closed by watcher: " + "; ".join(ev)
        elif rank[st] == 0 and rank[it["status"]] > 0:
            report.append(f"CONFLICT {it['id']}: ledger {it['status']} but watcher says {st} ({source}); not changed")
    for e in ev:
        if e not in it["evidence"]:
            it["evidence"].append(e)
            changes.setdefault("evidence_added", []).append(e)
    for k in ("due", "amount"):
        v = proposed.get(k)
        if v is not None and it.get(k) != v:
            changes[k] = [it.get(k), v]
            it[k] = v
    w = proposed.get("notes")
    if w and it.get("watcher_status") != w:
        changes["watcher_status"] = [it.get("watcher_status"), w]
        it["watcher_status"] = w
    if changes:
        log("reconcile", it["id"], actor, changes=changes)
        report.append(f"UPDATED {it['id']}: {sorted(changes)}")


def cmd_reconcile(db, a):
    """Merge every watcher feed in WATCH_DIR/*.json into the ledger.

    Feed format: {"items": [{"id", "title", "status", "source", "kind", "counterparty", "amount",
                             "due", "evidence": [...], "owner", "notes"}]}
    Rules (see README): never reopen; a watcher "paid" only reaches PAID_UNCONFIRMED; a watcher
    closes an item only when it carries evidence; open-vs-closed disagreements print CONFLICT.
    """
    report = []
    if os.path.isdir(WATCH_DIR):
        for fn in sorted(os.listdir(WATCH_DIR)):
            if not fn.endswith(".json"):
                continue
            feed = _read(fn) or {}
            for w in feed.get("items", []):
                p = dict(w)
                source = p.pop("source", None) or f"{fn[:-5]}:{p['id']}"
                p.setdefault("status", "OPEN")
                p.setdefault("evidence", [])
                _upsert(db, report, source, p)
    db["meta"]["last_reconcile"] = now_et()
    print("\n".join(report) if report else "reconcile: no changes")


# ---------------------------------------------------------------- due / render
def _sort_key(it):
    return ({"OPEN": 0, "PAID_UNCONFIRMED": 1, "WAITING": 2, "FYI": 3}.get(it["status"], 9),
            it.get("due") or "9999", it["id"])


def cmd_due(db, a):
    t = today()
    rows = []
    for it in sorted(db["items"].values(), key=_sort_key):
        if it["status"] not in ACTIVE:
            continue
        due_now = (it.get("due") and it["due"] <= t) or (it.get("next_nudge") and it["next_nudge"] <= t)
        if a.all or due_now:
            rows.append(it)
    if a.json:
        print(json.dumps(rows, indent=1))
        return
    for it in rows:
        amt = f" ${it['amount']:.2f}" if isinstance(it.get("amount"), (int, float)) else ""
        print(f"{it['id']} [{it['status']}]{amt} {it['title']} | due {it.get('due') or '-'} | next: {it.get('next_action') or '-'} | verified {it.get('last_verified_at') or 'never'}")
    print(f"-- {len(rows)} item(s)")


def _fmt_amt(v):
    return f"${v:,.2f}" if isinstance(v, (int, float)) else ""


def cmd_render(db, a):
    os.makedirs(RENDER_DIR, exist_ok=True)
    if a.ack:
        n = 0
        for it in db["items"].values():
            if it["status"] in CLOSED and not it.get("done_tab_pushed"):
                it["done_tab_pushed"] = True
                n += 1
        db["meta"]["open_tab_rows"] = db["meta"].get("pending_open_tab_rows", db["meta"].get("open_tab_rows", 0))
        db["meta"]["last_render_pushed"] = now_et()
        log("render-ack", "*", a.actor, done_rows_marked=n)
        print(f"ack: {n} closed item(s) marked as pushed to Done tab")
        return
    items = [it for it in db["items"].values() if it["status"] not in CLOSED]
    items.sort(key=_sort_key)
    rows = [OPEN_COLS]
    for it in items:
        rows.append([it["id"], it.get("title") or "", it.get("kind") or "", it.get("counterparty") or "",
                     _fmt_amt(it.get("amount")), it.get("due") or "", it["status"],
                     it.get("next_action") or "", it.get("owner") or "", "; ".join(it.get("evidence") or []),
                     it.get("source") or "", it.get("last_verified_at") or "", it.get("next_nudge") or "",
                     it.get("notes") or ""])
    bills_open = sum(it["amount"] for it in items if it["kind"] == "bill" and it["status"] == "OPEN" and isinstance(it.get("amount"), (int, float)))
    bills_puc = sum(it["amount"] for it in items if it["kind"] == "bill" and it["status"] == "PAID_UNCONFIRMED" and isinstance(it.get("amount"), (int, float)))
    rows.append([""] * len(OPEN_COLS))
    rows.append(["TOTAL", "Bills OPEN (unpaid)", "", "", _fmt_amt(bills_open)] + [""] * (len(OPEN_COLS) - 5))
    rows.append(["TOTAL", "Bills PAID_UNCONFIRMED (awaiting receipt)", "", "", _fmt_amt(bills_puc)] + [""] * (len(OPEN_COLS) - 5))
    rows.append(["GENERATED", f"by ledger.py render {now_et()} from items.json. Do not edit; changes are overwritten."] + [""] * (len(OPEN_COLS) - 2))
    prev = db["meta"].get("open_tab_rows", 0)
    while len(rows) < prev:
        rows.append([""] * len(OPEN_COLS))
    db["meta"]["pending_open_tab_rows"] = len([r for r in rows if any(r)])
    done_rows = []
    for it in sorted(db["items"].values(), key=lambda x: x["id"]):
        if it["status"] in CLOSED and not it.get("done_tab_pushed"):
            done_rows.append([it["id"], it.get("title") or "", it.get("kind") or "", it.get("counterparty") or "",
                              "; ".join(it.get("evidence") or []), it.get("next_action") or "", it.get("owner") or "",
                              it.get("opened") or "", it.get("due") or "", it.get("last_nudged") or "", it["status"],
                              it.get("notes") or "", (it.get("closed_at") or "")[:10], it.get("resolution") or ""])
    with open(os.path.join(RENDER_DIR, "open_tab.json"), "w") as f:
        json.dump(rows, f)
    with open(os.path.join(RENDER_DIR, "done_append.json"), "w") as f:
        json.dump(done_rows, f)
    def tsv(rs):
        return "\n".join("\t".join(str(c).replace("\t", " ").replace("\r", " ").replace("\n", " ") for c in r) for r in rs)
    with open(os.path.join(RENDER_DIR, "open_tab.tsv"), "w") as f:
        f.write(tsv(rows))
    with open(os.path.join(RENDER_DIR, "done_append.tsv"), "w") as f:
        f.write(tsv(done_rows))
    print(json.dumps({"open_tab": os.path.join(RENDER_DIR, "open_tab.json"), "open_rows": len(rows),
                      "active_items": len(items), "done_append": os.path.join(RENDER_DIR, "done_append.json"),
                      "done_rows": len(done_rows), "bills_open": round(bills_open, 2),
                      "bills_paid_unconfirmed": round(bills_puc, 2)}, indent=1))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--actor", default=os.environ.get("LEDGER_ACTOR", "agent"))
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp, need_title=False):
        sp.add_argument("id")
        sp.add_argument("--title", required=need_title)
        sp.add_argument("--kind", choices=KINDS)
        sp.add_argument("--who")
        sp.add_argument("--amount", type=float)
        sp.add_argument("--due")
        sp.add_argument("--next")
        sp.add_argument("--owner")
        sp.add_argument("--source")
        sp.add_argument("--verify")
        sp.add_argument("--parent")
        sp.add_argument("--notes")
        sp.add_argument("--nudge")
        sp.add_argument("--evidence", action="append")

    sp = sub.add_parser("add"); common(sp, True); sp.add_argument("--status", default="OPEN", choices=STATUSES)
    sp = sub.add_parser("update"); common(sp); sp.add_argument("--status", choices=STATUSES)
    sp.add_argument("--nudged"); sp.add_argument("--verified", action="store_true")
    sp = sub.add_parser("close"); sp.add_argument("id"); sp.add_argument("--evidence", action="append")
    sp.add_argument("--resolution"); sp.add_argument("--dropped", action="store_true")
    sub.add_parser("reconcile")
    sp = sub.add_parser("due"); sp.add_argument("--all", action="store_true"); sp.add_argument("--json", action="store_true")
    sp = sub.add_parser("render"); sp.add_argument("--ack", action="store_true",
                                                  help="after pushing render/*.json to the sheet, mark Done rows as pushed")
    a = p.parse_args()
    db = load()
    {"add": cmd_add, "close": cmd_close, "update": cmd_update, "reconcile": cmd_reconcile,
     "due": cmd_due, "render": cmd_render}[a.cmd](db, a)
    if a.cmd != "due":
        save(db)


if __name__ == "__main__":
    main()
