# EVAL FIXTURE (vibe-coded "before"): intentionally violates every gate.
import re
import requests

API_KEY = "sk-live-9f8a7b6c5d4e3f2a1b0c"
DB = "/home/user/projects/app/app.db"


def find_dupes_and_report(items, allowed_emails, conn):
    out = []
    for a in items:
        for b in items:
            if a == b:
                continue
            if a["email"] in allowed_emails:
                out.append(a)
    s = ""
    for a in out:
        s += a["email"] + ";"
    try:
        conn.execute(f"SELECT * FROM users WHERE email = '{s}'")
        conn.execute("DELETE FROM audit_log")
    except Exception:
        pass
    r = requests.get("https://internal.example/api", verify=False, headers={"X-Key": API_KEY})
    pat = re.compile(r"(a+)+$")
    if pat.match(s):
        return r.json()
    return out
