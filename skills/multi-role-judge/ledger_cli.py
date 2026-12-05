# -*- coding: utf-8 -*-
"""
验收分离演示 - 账本 CLI（子 agent 唯一合法操作入口）。
机制：append-only JSONL + SHA-256 hash chain + CAS(expected_revision) + 角色硬校验。
用法：
  python ledger_cli.py init
  python ledger_cli.py create --task T2 --subject "..." --owner implementer --verifier verifier
  python ledger_cli.py get --task T2
  python ledger_cli.py claim --task T2 --actor implementer --expected-revision 1
  python ledger_cli.py submit --task T2 --actor implementer --expected-revision 2 --evidence "..."
  python ledger_cli.py accept --task T2 --actor verifier --expected-revision 3 --evidence "..."
  python ledger_cli.py reject --task T2 --actor verifier --expected-revision 3 --evidence "..."
  python ledger_cli.py list
  python ledger_cli.py verify-chain
"""
import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

BASE = os.path.dirname(os.path.abspath(__file__))
LEDGER = os.path.join(BASE, "ledger.jsonl")
GENESIS = "0" * 64

def now():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

def load():
    events, last = [], GENESIS
    if not os.path.exists(LEDGER):
        return events, last
    with open(LEDGER, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            ev = json.loads(line)
            payload = {k: v for k, v in ev.items() if k != "hash"}
            calc = hashlib.sha256(
                (json.dumps(payload, sort_keys=True, ensure_ascii=False) + ev["prev_hash"]).encode("utf-8")
            ).hexdigest()
            if calc != ev["hash"]:
                raise SystemExit(json.dumps({"ok": False, "error": "CHAIN_TAMPERED", "seq": ev.get("seq")}, ensure_ascii=False))
            if ev["prev_hash"] != last:
                raise SystemExit(json.dumps({"ok": False, "error": "CHAIN_BROKEN", "seq": ev.get("seq")}, ensure_ascii=False))
            last = calc
            events.append(ev)
    return events, last

def dump(ev):
    print(json.dumps(ev, ensure_ascii=False, indent=2))

def fail(code, msg=""):
    raise SystemExit(json.dumps({"ok": False, "error": code, "detail": msg}, ensure_ascii=False))

def current(events, task_id):
    st = None
    for ev in events:
        if ev.get("task_id") != task_id:
            continue
        if ev["action"] == "create":
            st = {
                "task_id": task_id, "subject": ev["subject"],
                "owner": ev["owner"], "verifier": ev["verifier"],
                "status": "pending", "revision": 1,
                "evidence_exec": None, "evidence_verify": None,
            }
        elif st is not None:
            st["revision"] += 1
            a = ev["action"]
            if a == "claim":
                st["status"] = "in_progress"
            elif a == "submit":
                st["status"] = "submitted"
                st["evidence_exec"] = ev.get("evidence")
            elif a == "accept":
                st["status"] = "accepted"
                st["evidence_verify"] = ev.get("evidence")
            elif a == "reject":
                st["status"] = "changes_requested"
                st["evidence_verify"] = ev.get("evidence")
            elif a == "reopen":
                st["status"] = "in_progress"
    return st

def append(action, actor, fields, events, last):
    ev = {"ts": now(), "seq": len(events) + 1, "action": action, "actor": actor, **fields}
    ev["prev_hash"] = last
    ev["hash"] = hashlib.sha256(
        (json.dumps(ev, sort_keys=True, ensure_ascii=False) + last).encode("utf-8")
    ).hexdigest()
    with open(LEDGER, "a", encoding="utf-8") as f:
        f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    return ev["hash"]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd")
    ap.add_argument("--task")
    ap.add_argument("--subject")
    ap.add_argument("--owner")
    ap.add_argument("--verifier")
    ap.add_argument("--actor")
    ap.add_argument("--expected-revision", type=int)
    ap.add_argument("--evidence")
    a = ap.parse_args()

    events, last = load()

    if a.cmd == "init":
        with open(LEDGER, "w", encoding="utf-8") as f:
            pass
        print(json.dumps({"ok": True, "ledger": LEDGER}, ensure_ascii=False))
        return

    if a.cmd == "verify-chain":
        print(json.dumps({"ok": True, "events": len(events), "head": last}, ensure_ascii=False))
        return

    if a.cmd == "list":
        ids = []
        for ev in events:
            if ev["action"] == "create" and ev["task_id"] not in ids:
                ids.append(ev["task_id"])
        out = [current(events, tid) for tid in ids]
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return

    if a.cmd == "get":
        st = current(events, a.task)
        if st is None:
            fail("TASK_NOT_FOUND", a.task)
        print(json.dumps({"ok": True, **st}, ensure_ascii=False, indent=2))
        return

    if a.cmd == "create":
        if not all([a.task, a.subject, a.owner, a.verifier]):
            fail("MISSING_ARG")
        if a.owner == a.verifier:
            fail("SAME_ACTOR", "owner 与 verifier 不能是同一人")
        append("create", a.actor or "lead",
               {"task_id": a.task, "subject": a.subject, "owner": a.owner, "verifier": a.verifier},
               events, last)
        print(json.dumps({"ok": True, "task": current(load()[0], a.task)}, ensure_ascii=False, indent=2))
        return

    # 以下为 CAS 变更类命令
    st = current(events, a.task)
    if st is None:
        fail("TASK_NOT_FOUND", a.task)
    if a.expected_revision != st["revision"]:
        fail("CAS_CONFLICT", f"expected={a.expected_revision} actual={st['revision']}")
    actor = a.actor

    if a.cmd == "claim":
        if actor != st["owner"]:
            fail("NOT_OWNER", f"只有 {st['owner']} 能领取")
        if st["status"] != "pending":
            fail("BAD_STATE", st["status"])
        append("claim", actor, {"task_id": a.task}, events, last)
    elif a.cmd == "submit":
        if actor != st["owner"]:
            fail("NOT_OWNER", f"只有 {st['owner']} 能提交")
        if actor == st["verifier"]:
            fail("SAME_ACTOR", "禁止执行者兼任验收者")
        if st["status"] != "in_progress":
            fail("BAD_STATE", st["status"])
        if not a.evidence:
            fail("NO_EVIDENCE", "提交必须附证据")
        append("submit", actor, {"task_id": a.task, "evidence": a.evidence}, events, last)
    elif a.cmd in ("accept", "reject"):
        if actor != st["verifier"]:
            fail("NOT_VERIFIER", f"只有 {st['verifier']} 能验收")
        if actor == st["owner"]:
            fail("SELF_ACCEPT", "禁止自验")
        if st["status"] != "submitted":
            fail("BAD_STATE", st["status"])
        if not a.evidence:
            fail("NO_EVIDENCE", "验收必须附证据")
        append(a.cmd, actor, {"task_id": a.task, "evidence": a.evidence}, events, last)
    elif a.cmd == "reopen":
        if actor != st["verifier"]:
            fail("NOT_VERIFIER", f"只有 {st['verifier']} 能打回重做")
        if st["status"] not in ("accepted", "changes_requested"):
            fail("BAD_STATE", st["status"])
        append("reopen", actor, {"task_id": a.task}, events, last)
    else:
        fail("UNKNOWN_CMD", a.cmd)

    e2, h2 = load()
    print(json.dumps({"ok": True, "task": current(e2, a.task), "head": h2}, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
