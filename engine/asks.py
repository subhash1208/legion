"""Remembered answers to Solis's asks, kept in SOLIS_HOME: the pending questions, the one-time tokens and the saved rules."""
import datetime
import hashlib
import json
import os
import re
import secrets
import time
from pathlib import Path

from installer import paths
from installer.floor import write_atomic

ONCE_MINUTES = 2  # a "Run once" answer covers every guard for this long, so a guard pair does not ask twice
ALSO_MINUTES = 30  # a yes is still listed as held for the other checks of its call this long (a slow answer on a phone)
PENDING_DAYS = 1
ASK_FILE = re.compile(r"[0-9a-f]{4}\.json")  # a pending ask's record; the once-tokens have other names (see other_once)
SESSION_DAYS = 7


def solis_home(env=None):
    return paths.solis_home(os.environ if env is None else env)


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


def _entry_rules(entry):
    """(kind, value) for each saved rule of one entry: exact commands first, then patterns."""
    entry = entry if isinstance(entry, dict) else {}
    return [(kind, value) for kind in ("exact", "patterns") if isinstance(entry.get(kind), list)
            for value in entry[kind] if isinstance(value, str)]


def _rules(store, project):
    """(scope, key, kind, value) for every saved rule, in the order describe_rules numbers them."""
    return ([("project", project, kind, value) for kind, value in _entry_rules(store["projects"].get(project))]
            + [("all", None, kind, value) for kind, value in _entry_rules(store["all"])])


def _shown(kind, value):
    """A rule's text as people see it: a "part:" pattern is an exact sub-command of a chained command."""
    return value[5:] if kind == "patterns" and value.startswith("part:") else value


def _label(kind, value):
    if kind == "exact":
        return f"exact: {value}"
    return f"exact part: {_shown(kind, value)}" if value.startswith("part:") else f"rule: {value}"


def rule_list(home, project):
    """Every saved rule as (scope, key, kind, value): this project's, then all projects'; key is the project key or None."""
    return _rules(read_store(home), project)


def forget_one(home, project, which):
    """Clear the rules matching `which` (a number from rule_list, or a rule's text); returns one line per removal."""
    store = read_store(home)
    rules = _rules(store, project)
    if which.isdigit() and 1 <= int(which) <= len(rules):
        hits = [rules[int(which) - 1]]  # a number clears only the rule listed under it
    else:
        hits = [r for r in rules if which in (r[3], _shown(r[2], r[3]))]
    lines = []
    for scope, key, kind, value in hits:
        entry = store["projects"][key] if scope == "project" else store["all"]
        entry[kind].remove(value)
        lines.append(f"Removed from {'this project' if scope == 'project' else 'all projects'}: {_shown(kind, value)}")
    if hits:
        write_store(home, store)
    return lines


def describe_rules(home, project_path, project):
    """The saved rules as numbered lines: this project, all projects, then the sessions with rules. "None saved." when there are none."""
    store = read_store(home)
    rules = _rules(store, project)
    numbered = [f"  {n}. {_label(kind, value)}" for n, (_, _, kind, value) in enumerate(rules, 1)]
    here = sum(1 for rule in rules if rule[0] == "project")
    sessions = sum(1 for e in store["sessions"].values()
                   if fresh(e.get("created") if isinstance(e, dict) else None, days=SESSION_DAYS) and _entry_rules(e))
    if not (rules or sessions):
        return "None saved."
    return "\n".join([f"This project ({project_path}):", *(numbered[:here] or ["  none"]),
                      "All projects:", *(numbered[here:] or ["  none"]),
                      f"Sessions: {sessions} with saved rules",
                      "To clear one: solis security forget <number or rule>. All of this project's: solis security forget. "
                      "Everything: solis security forget --all."])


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
    if data is None or data.get("used") or not fresh(data.get("created"), days=PENDING_DAYS):
        return None
    return data


def fresh_pending(home, project, session, tool, target):
    """The pending asks still inside their window for this project, session, tool and target. Expired ones are removed on the way."""
    folder = home / "asks"
    if not folder.is_dir():
        return []
    same = (project, session, tool, target)
    found = []
    for path in folder.glob("*.json"):
        if not ASK_FILE.fullmatch(path.name):
            continue
        r = _read_json(path)
        if r is None:
            continue
        if not fresh(r.get("created"), days=PENDING_DAYS):
            drop_pending(home, path.stem)
        elif not r.get("used") and (r.get("project"), r.get("session"), r.get("tool"), r.get("target")) == same:
            found.append(r)
    return found


def drop_pending(home, pid):
    try:
        pending_path(home, pid).unlink()
    except OSError:
        pass


def spend_pending(home, pid):
    """Use up a pending ask's yes so it cannot approve again: delete its record, or mark it used if it cannot be deleted.
    A missing record counts as spent: the other guard of the same call used this yes a moment ago. False when neither
    delete nor mark works, and the yes must not approve."""
    path = pending_path(home, pid)
    for _ in range(10):
        try:
            path.unlink()
            return True
        except FileNotFoundError:
            return True
        except OSError:  # Windows: a parallel guard is reading or deleting the record at this moment
            time.sleep(0.02)
    data = _read_json(path)
    if data is None or data.get("used"):
        return False
    try:
        write_atomic(path, json.dumps({**data, "used": True}, ensure_ascii=False))
    except OSError:
        return False
    return True


def once_path(home, project, target, reason):
    """The once-token of one check's question (its reason) for a call: a token never answers another check's question."""
    digest = hashlib.sha256(json.dumps([project, target, reason], ensure_ascii=False).encode("utf-8")).hexdigest()
    return home / "asks" / f"once-{digest}.json"


def call_key(project, target):
    """What a once-token keeps of its call: a hash, since a command can hold a password and the token outlives the question."""
    return hashlib.sha256(json.dumps([project, target], ensure_ascii=False).encode("utf-8")).hexdigest()


def make_once(home, project, target, reason):
    path = once_path(home, project, target, reason)
    text = json.dumps({"created": now_iso(), "call": call_key(project, target), "reason": reason})
    for left in range(9, -1, -1):
        try:
            return write_atomic(path, text)
        except PermissionError:  # Windows: a parallel guard is writing or reading the same token at this moment
            if not left:
                raise
            time.sleep(0.02)


def drop_once(home, project, target, reason):
    """Remove the once-token of a yes that could not be spent. Any error but a missing token raises, so the call stays blocked."""
    try:
        once_path(home, project, target, reason).unlink()
    except FileNotFoundError:
        pass


def take_once(home, project, target, reason):
    """True when a once-token for this call and reason is still fresh. Not used up, so every guard of the call can pass within
    the window; expired tokens are removed."""
    path = once_path(home, project, target, reason)
    if not path.exists():
        return False
    data = _read_json(path)
    for _ in range(5):
        if data is not None:
            break
        time.sleep(0.02)  # Windows: a parallel guard is writing the token at this moment
        data = _read_json(path)
    if data is None:  # unreadable: no yes, but nothing to remove either
        return False
    if fresh(data.get("created"), minutes=ONCE_MINUTES):
        return True
    try:
        path.unlink()
    except OSError:
        pass
    return False


def other_once(home, project, target, reason):
    """The reasons of the other checks with a fresh once-token for this call (a token without a reason, from an older version,
    does not count). Tokens too old to matter are removed on the way."""
    folder = home / "asks"
    if not folder.is_dir():
        return []
    found, call = set(), call_key(project, target)
    for path in folder.glob("once-*.json"):
        data = _read_json(path)
        if data is None:  # being written by a parallel guard, perhaps
            continue
        if not fresh(data.get("created"), minutes=ALSO_MINUTES):
            try:
                path.unlink()
            except OSError:
                pass
        elif data.get("call") == call and isinstance(data.get("reason"), str) and data["reason"] != reason:
            found.add(data["reason"])
    return sorted(found)
