"""Remembered answers to Legion's asks, kept in LEGION_HOME: the pending questions, the one-time tokens and the saved rules."""
import datetime
import hashlib
import json
import os
import secrets
from pathlib import Path

from installer import paths
from installer.floor import write_atomic

ONCE_MINUTES = 2  # a "Run once" answer covers every guard for this long, so a guard pair does not ask twice
PENDING_DAYS = 1
SESSION_DAYS = 7


def legion_home(env=None):
    return paths.legion_home(os.environ if env is None else env)


def project_key(project):
    """The resolved project folder; casefolded on Windows, where the same folder can be spelt two ways."""
    key = os.path.realpath(str(project))
    return key.casefold() if os.name == "nt" else key


def now_iso():
    return datetime.datetime.now().astimezone().isoformat()


def fresh(stamp, days=None, minutes=None):
    """True when the ISO timestamp is no older than the window (and not in the future)."""
    try:
        at = datetime.datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return False
    if at.tzinfo is None:
        at = at.astimezone()
    window = datetime.timedelta(days=days) if days is not None else datetime.timedelta(minutes=minutes)
    return datetime.timedelta(0) <= datetime.datetime.now().astimezone() - at < window


def _read_json(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def store_path(home):
    return home / "approvals-asks.json"


def read_store(home):
    """{"projects": {key: entry}, "all": entry, "sessions": {id: entry}}; a damaged file counts as empty (fewer approvals)."""
    data = _read_json(store_path(home)) or {}
    return {"projects": data.get("projects") if isinstance(data.get("projects"), dict) else {},
            "all": data.get("all") if isinstance(data.get("all"), dict) else {},
            "sessions": data.get("sessions") if isinstance(data.get("sessions"), dict) else {}}


def write_store(home, store):
    store["sessions"] = {k: v for k, v in store["sessions"].items()
                         if isinstance(v, dict) and fresh(v.get("created"), days=SESSION_DAYS)}
    write_atomic(store_path(home), json.dumps(store, indent=2, ensure_ascii=False) + "\n")


def _lists(entry):
    for key in ("exact", "patterns"):
        if not isinstance(entry.get(key), list):
            entry[key] = []
    return entry


def save(home, scope, project, session, exact=(), patterns=()):
    """Remember rules in one scope: "project" (folder key), "all", or "session" (session id). Returns False when there is no session."""
    store = read_store(home)
    if scope == "project":
        entry = store["projects"].setdefault(project, {})
    elif scope == "all":
        entry = store["all"]
    elif session:
        entry = store["sessions"].setdefault(session, {"created": now_iso()})
    else:
        return False
    _lists(entry)
    for value in exact:
        if value not in entry["exact"]:
            entry["exact"].append(value)
    for value in patterns:
        if value not in entry["patterns"]:
            entry["patterns"].append(value)
    write_store(home, store)
    return True


def forget(home, project, all_=False):
    """Clear this project's rules (or every rule with all_). Returns how many rules were removed."""
    store = read_store(home)
    entries = list(store["projects"].values()) + [store["all"]] + list(store["sessions"].values()) if all_ else \
        [store["projects"].pop(project, {})]
    count = sum(len(e.get(k) or []) for e in entries if isinstance(e, dict) for k in ("exact", "patterns"))
    if all_:
        store = {"projects": {}, "all": {}, "sessions": {}}
    write_store(home, store)
    return count


def _rule_lines(entry, indent):
    """The saved rules of one entry as plain lines; a "part:" pattern is an exact sub-command of a chained command."""
    entry = entry if isinstance(entry, dict) else {}
    lines = [f"{indent}exact: {text}" for text in entry.get("exact") or [] if isinstance(text, str)]
    for pattern in entry.get("patterns") or []:
        if isinstance(pattern, str):
            lines.append(f"{indent}exact part: {pattern[5:]}" if pattern.startswith("part:") else f"{indent}rule: {pattern}")
    return lines


def describe_rules(home, project_path, project):
    """The saved rules as plain lines: this project, all projects, then the sessions with rules. "None saved." when there are none."""
    store = read_store(home)
    here = _rule_lines(store["projects"].get(project), "  ")
    everywhere = _rule_lines(store["all"], "  ")
    sessions = sum(1 for e in store["sessions"].values()
                   if fresh(e.get("created") if isinstance(e, dict) else None, days=SESSION_DAYS) and _rule_lines(e, ""))
    if not (here or everywhere or sessions):
        return "None saved."
    return "\n".join([f"This project ({project_path}):", *(here or ["  none"]),
                      "All projects:", *(everywhere or ["  none"]),
                      f"Sessions: {sessions} with saved rules",
                      "To clear them: legion security forget (this project) or legion security forget --all."])


def pending_path(home, pid):
    return home / "asks" / f"{pid}.json"


def new_pending(home, record):
    """Write the question's record under a free 4-hex id; returns the record with its id."""
    folder = home / "asks"
    folder.mkdir(parents=True, exist_ok=True)
    for _ in range(100):
        pid = secrets.token_hex(2)
        if not pending_path(home, pid).exists():
            record = {**record, "id": pid}
            write_atomic(pending_path(home, pid), json.dumps(record, ensure_ascii=False))
            return record
    raise RuntimeError("no free ask id")


def update_pending(home, record):
    """Keep a pending question's record (its progress through the boxes), written atomically."""
    write_atomic(pending_path(home, record["id"]), json.dumps(record, ensure_ascii=False))


def read_pending(home, pid):
    data = _read_json(pending_path(home, pid))
    if data is None or not fresh(data.get("created"), days=PENDING_DAYS):
        return None
    return data


def drop_pending(home, pid):
    try:
        pending_path(home, pid).unlink()
    except OSError:
        pass


def once_path(home, project, target):
    digest = hashlib.sha256(json.dumps([project, target], ensure_ascii=False).encode("utf-8")).hexdigest()
    return home / "asks" / f"once-{digest}.json"


def make_once(home, project, target):
    write_atomic(once_path(home, project, target), json.dumps({"created": now_iso()}))


def take_once(home, project, target):
    """True when a once-token for this call is still fresh (it is not used up, so every guard can pass within the window). Expired tokens are removed."""
    path = once_path(home, project, target)
    if not path.exists():
        return False
    data = _read_json(path) or {}
    if fresh(data.get("created"), minutes=ONCE_MINUTES):
        return True
    try:
        path.unlink()
    except OSError:
        pass
    return False
