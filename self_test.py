# -*- coding: utf-8 -*-
"""本地自检：闭环 + 越权拦截 + 篡改检测。不联网、不依赖第三方包。
运行：python self_test.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CLI = os.path.join(HERE, "ledger_cli.py")
if not os.path.exists(CLI):
    CLI = os.path.join(HERE, "skills", "multi-role-judge", "ledger_cli.py")
PY = sys.executable

def main():
    tmp = tempfile.mkdtemp(prefix="mrj-selftest-")
    try:
        cli_copy = os.path.join(tmp, "ledger_cli.py")
        shutil.copy(CLI, cli_copy)
        checks = []
        def run(*args):
            env = dict(os.environ, PYTHONIOENCODING="utf-8")
            p = subprocess.run([PY, cli_copy, *args], cwd=tmp, env=env,
                               capture_output=True, text=True, encoding="utf-8")
            return p.returncode, p.stdout.strip(), p.stderr.strip()

        rc, out, _ = run("init")
        checks.append(("init", rc == 0))
        rc, out, _ = run("create", "--task", "ST", "--subject", "自检",
                         "--owner", "impl", "--verifier", "ver", "--actor", "lead")
        checks.append(("create", rc == 0))
        for cmd, actor, rev, extra in [
            ("claim", "impl", "1", []),
            ("submit", "impl", "2", ["--evidence", "证据"]),
            ("accept", "ver", "3", ["--evidence", "核对通过"]),
        ]:
            rc, out, _ = run(cmd, "--task", "ST", "--actor", actor,
                             "--expected-revision", rev, *extra)
            checks.append((cmd, rc == 0))
        rc, out, _ = run("verify-chain")
        checks.append(("verify-chain", rc == 0 and '"ok": true' in out))
        rc, out, _ = run("list")
        checks.append(("status=accepted", "accepted" in out and '"revision": 4' in out))

        # 越权：同人 owner==verifier
        rc, out, err = run("create", "--task", "BAD", "--subject", "越权",
                           "--owner", "same", "--verifier", "same", "--actor", "lead")
        checks.append(("SAME_ACTOR 拒绝", rc != 0 and "SAME_ACTOR" in err))

        # 篡改：改账本第一条后 verify-chain 必须断链
        ledger = os.path.join(tmp, "ledger.jsonl")
        with open(ledger, "r", encoding="utf-8") as f:
            lines = f.readlines()
        obj = json.loads(lines[0])
        obj["subject"] = "被篡改"
        lines[0] = json.dumps(obj, ensure_ascii=False) + "\n"
        with open(ledger, "w", encoding="utf-8") as f:
            f.writelines(lines)
        rc, out, err = run("verify-chain")
        checks.append(("篡改检测", rc != 0 and "CHAIN_TAMPERED" in err))

        for name, ok in checks:
            print(("PASS " if ok else "FAIL ") + name)
        failed = [n for n, ok in checks if not ok]
        print("\n结果：%d/%d 通过" % (len(checks) - len(failed), len(checks)))
        return 1 if failed else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

if __name__ == "__main__":
    sys.exit(main())
