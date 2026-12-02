"""Model routing tables for the Pro and Max plans, read from routing/routing.json."""
import json
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "routing" / "routing.json"


def table(plan: str) -> dict[str, tuple[str, str]]:
    """{role: (model, effort)} for a plan ('pro' or 'max'). Raises ValueError for an unknown plan."""
    tables = json.loads(DATA.read_text(encoding="utf-8"))
    if plan not in tables:
        raise ValueError(f"unknown plan {plan!r}; expected one of {sorted(tables)}")
    return {role: (r["model"], r["effort"]) for role, r in tables[plan].items()}
