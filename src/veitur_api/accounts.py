"""API keys for several entities (kennitölur), read from the environment / .env.

    VEITUR_KEY=...                 # optional single key, shown as VEITUR_NAME or "Default"
    VEITUR_KEY_HEIMAR=...          # one line per entity; the suffix is its id
    VEITUR_NAME_HEIMAR=Heimar hf.  # optional display name (may contain Icelandic letters)

Each Veitur key belongs to one customer, so each entity needs its own key.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field

_KEY_VAR = re.compile(r"^VEITUR_KEY_([A-Z0-9_]+)$", re.IGNORECASE)


@dataclass(frozen=True)
class Account:
    id: str
    name: str
    key: str = field(repr=False)  # never shown in logs or repr


def load_accounts(environ: Mapping[str, str] | None = None) -> list[Account]:
    env = os.environ if environ is None else environ
    accounts: list[Account] = []

    base = env.get("VEITUR_KEY", "").strip()
    if base:
        accounts.append(Account("default", env.get("VEITUR_NAME", "").strip() or "Default", base))

    for var in sorted(env):
        m = _KEY_VAR.match(var)
        if not m or not env[var].strip():
            continue
        ident = m.group(1).upper()
        name = env.get(f"VEITUR_NAME_{ident}", "").strip() or ident.replace("_", " ").title()
        accounts.append(Account(ident.lower(), name, env[var].strip()))

    return accounts


def select_accounts(accounts: list[Account], wanted: str | None) -> list[Account]:
    """All accounts, or the one whose id or name matches `wanted` (case-insensitive)."""
    if not wanted:
        return accounts
    w = wanted.strip().lower()
    hits = [a for a in accounts if w in (a.id.lower(), a.name.lower())]
    if not hits:
        names = ", ".join(f"{a.id} ({a.name})" for a in accounts) or "none configured"
        raise ValueError(f"No account '{wanted}'. Available: {names}")
    return hits
