"""EVAL FIXTURE (CS-crafted "after"): same behaviour, contract-first and gate-clean."""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence


@dataclass(frozen=True)
class Person:
    email: str


def unique_allowed(items: Sequence[Person], allowed_emails: Mapping[str, bool]) -> list[Person]:
    """Return items whose email is allowed, preserving order and removing duplicates.

    Pre: `items` is a sequence of Person; `allowed_emails` maps email -> enabled flag.
    Post: every returned email is allowed and appears once; O(n) expected time.
    """
    assert all(isinstance(p, Person) for p in items), "items must contain Person"
    seen: set[str] = set()
    out: list[Person] = []
    for p in items:
        if p.email in seen:
            continue
        seen.add(p.email)
        if allowed_emails.get(p.email):
            out.append(p)
    return out


def emails_csv(people: Iterable[Person]) -> str:
    """Join emails with ';'. Pre: iterable of Person. Post: deterministic CSV string, O(n)."""
    return ";".join(p.email for p in people)


def fetch_audit(session, user_email: str) -> str:
    """Fetch the audit row for one email.

    Pre: `user_email` is a non-empty str; `session` verifies TLS.
    Post: returns the response body as text; raises on HTTP/transport failure.
    """
    if not user_email:
        raise ValueError("user_email must be non-empty")
    base = os.environ["AUDIT_API_URL"].rstrip("/")
    resp = session.get(f"{base}/audit", params={"email": user_email}, timeout=10)
    resp.raise_for_status()
    return resp.text


def delete_audit_row(conn, user_email: str) -> None:
    """Delete exactly one audit row by parameterized query.

    Pre: `user_email` is a non-empty str. Post: at most one row deleted; commits on success.
    """
    assert user_email, "user_email is required"
    conn.execute("DELETE FROM audit_log WHERE email = ?", (user_email,))
