"""Legion's ask box: the AskUserQuestion input Legion expects, the rules a shell command can be saved under (Kiro-style), and the answer."""
import json
import os
import re
import shlex
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from engine import asks  # noqa: E402
import _chat_yes  # noqa: E402

SHELL = ("Bash", "PowerShell", "Monitor")
RUN_ONCE, ALWAYS, DONT = "Run once", "Always allow", "Don't run"
EXACT_CMD, EXACT_CALL, SUBCMD, BASE = "This exact command", "This exact call", "Subcommand", "Base command"
ONCE_INSTEAD = "Run once instead"
EXACT_PART, DONT_SAVE = "Exact", "Don't save"  # the per-part choices of a chained command
PROJECT, ALL, SESSION = "This project", "All projects", "This session"
PART = "part:"  # a saved pattern for one exact sub-command; base and subcommand patterns always end in " *", so no clash
# A sub-command starting with these gets exact-only rules: an assignment, a shell builtin or a program that runs others.
EXACT_ONLY = {"sudo", "env", "doas", "export", "declare", "typeset", "readonly", "local", "set", "eval", "exec", "source", "."}
PLAIN_WORD = re.compile(r"[A-Za-z][\w.-]*")
SUBSTITUTION = re.compile(r"\$\(|`|<\(|>\(")
SHOWN = 300  # the question shows this many characters of the target; a longer one gets the simple box
FIRST_BOX_PARTS = 2  # parts asked in the first box, next to the run question and the Where question
LATER_BOX_PARTS = 4  # parts asked in each later box (the question box holds at most 4 questions)


HEREDOC_START = re.compile(r"<<(-?)[ \t]*(['\"]?)([\w.-]+)\2")
HEREDOC = re.compile(r"(?<!<)<<(?!<)")  # `<<` but not the here-string `<<<`
SAFE_REDIRECT = re.compile(r"\d*>>?\s*(?:&(?:\d+|-)|/dev/null|\$null|nul)(?![\w./-])", re.I)  # copied from settings-guard


def _unquoted(text):
    """The text with every quoted span blanked out, so only the shell's own characters are left to look at."""
    out, quote, i = [], None, 0
    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\" and quote == '"':
                i += 2
                continue
            if c == quote:
                quote = None
            out.append(" ")
        elif c == "\\":
            out.append(c + text[i + 1:i + 2])
            i += 2
            continue
        elif c in "'\"":
            quote = c
            out.append(" ")
        else:
            out.append(c)
        i += 1
    return "".join(out)


def has_heredoc(text):
    return bool(HEREDOC.search(_unquoted(text)))


def has_write_redirect(text):
    return ">" in SAFE_REDIRECT.sub(" ", _unquoted(text))


def split_commands(command):
    """The sub-commands, split on ; && || | and newlines outside quotes (a backslash escapes the next character).
    A heredoc's body lines (up to its end word) stay in the sub-command that starts it."""
    parts, cur, quote, i, pending = [], [], None, 0, []
    while i < len(command):
        c = command[i]
        if quote:
            cur.append(c)
            if c == "\\" and quote == '"' and i + 1 < len(command):
                cur.append(command[i + 1])
                i += 2
                continue
            if c == quote:
                quote = None
        elif c == "\\" and i + 1 < len(command):
            cur += [c, command[i + 1]]
            i += 2
            continue
        elif c == "<" and (start := HEREDOC_START.match(command, i)) and not command.startswith("<<<", i):
            pending.append(start.group(3))
            cur.append(start.group(0))
            i = start.end()
            continue
        elif c in "'\"":
            quote = c
            cur.append(c)
        elif c == "\n" and pending:  # the body of each heredoc started on this line, up to its end word
            cur.append(c)
            i += 1
            for word in pending:
                while i < len(command):
                    end = command.find("\n", i)
                    line_end = len(command) if end == -1 else end
                    line = command[i:line_end]
                    cur.append(line)
                    i = line_end
                    if line.strip() == word:  # the end word: its newline is a separator again
                        break
                    if i < len(command):
                        cur.append("\n")
                        i += 1
            pending = []
            continue
        elif command.startswith(("&&", "||"), i):
            parts.append("".join(cur))
            cur = []
            i += 2
            continue
        elif c in ";|\n":
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    parts.append("".join(cur))
    return [p.strip() for p in parts if p.strip()]


def program(word):
    """The program name a word runs: path cut off, casefolded, .exe removed."""
    name = word.replace("\\", "/").split("/")[-1].casefold()
    return name[:-4] if name.endswith(".exe") else name


def _tiers(text):
    """(subcommand pattern, base pattern) of one sub-command, or (None, None) when only its exact text may be saved."""
    if SUBSTITUTION.search(text) or has_heredoc(text) or has_write_redirect(text):  # a write cannot be saved as a pattern
        return None, None
    try:
        lexer = shlex.shlex(text, posix=True)
        lexer.whitespace_split = True
        lexer.commenters = ""
        lexer.escape = ""  # a backslash is a path separator in the Windows paths a command names, not an escape
        words = list(lexer)
    except ValueError:
        return None, None
    if not words or re.match(r"\w+=", words[0]):
        return None, None
    w0 = program(words[0])
    if w0 in EXACT_ONLY:
        return None, None
    sub = f"{w0} {words[1]} *" if len(words) > 1 and PLAIN_WORD.fullmatch(words[1]) and words[1] != w0 else None
    return sub, f"{w0} *"


def subcommands(command):
    """One entry per sub-command: its text, its subcommand pattern and its base pattern (None when it has none)."""
    out = []
    for text in split_commands(command):
        sub, base = _tiers(text)
        out.append({"text": text, "subcommand": sub, "base": base})
    return out


def target_of(tool, args):
    """What a call is: its shell command, or the tool with the path it touches."""
    if tool in SHELL:
        return args.get("command") or ""
    path = args.get("file_path") or args.get("notebook_path") or args.get("path") or args.get("url")
    if isinstance(path, str) and path:
        return f"{tool} {path}"
    return f"{tool} {json.dumps(args, sort_keys=True, ensure_ascii=False)}"


def _rules(entry):
    entry = entry if isinstance(entry, dict) else {}
    return ([x for x in entry.get("exact") or [] if isinstance(x, str)],
            [x for x in entry.get("patterns") or [] if isinstance(x, str)])


def is_simple(target):
    """A target the box cannot show whole, or that a rule could not safely describe: it gets Run once or Don't run only."""
    return has_heredoc(target) or "\n" in target or len(target) > SHOWN


def box_text(target):
    """The target as the question box shows it: unprintables escaped, the first 300 characters, and how many are left out."""
    text = _chat_yes.printable(target)
    if len(text) <= SHOWN:
        return text
    return f"{text[:SHOWN]} (first {SHOWN} of {len(text)} characters; the rest is not shown)"


def _entry_approves(entry, tool, target):
    exact, patterns = _rules(entry)
    if target in exact:
        return True
    if is_simple(target) or tool not in SHELL or not (exact or patterns):
        return False
    subs = subcommands(target)
    # a part saved as exact ("part:" + its text) matches an identical sub-command; a pattern matches its subcommand or base tier
    return bool(subs) and all(f"{PART}{s['text']}" in patterns or any(p in (s["base"], s["subcommand"]) for p in patterns)
                              for s in subs)


def approved(store, project, session, tool, target):
    """True when this project's rules, the all-projects rules or this session's rules approve the call."""
    scopes = [store["projects"].get(project), store["all"]]
    if session:
        scopes.append(store["sessions"].get(session))
    return any(_entry_approves(entry, tool, target) for entry in scopes)


def _unique(values):
    return list(dict.fromkeys(v for v in values if v))


def _part_question(number, sub, header=None):
    options = [{"label": EXACT_PART, "description": sub["text"]}]
    if sub["subcommand"]:
        options.append({"label": SUBCMD, "description": sub["subcommand"]})
    if sub["base"]:
        options.append({"label": BASE, "description": sub["base"]})
    if len(options) == 1:
        options.append({"label": DONT_SAVE, "description": "Ask again for this part"})
    return {"header": header or f"Part {number}", "multiSelect": False,
            "question": f"Which rule for part {number}: {sub['text'][:80]}?", "options": options}


def _box_range(stage, count):
    """(first, end): the part indexes the box of this stage asks. Box 0 holds the first two parts, each later box up to four more."""
    if stage == 0:
        return 0, min(FIRST_BOX_PARTS, count)
    start = FIRST_BOX_PARTS + LATER_BOX_PARTS * (stage - 1)
    return start, min(start + LATER_BOX_PARTS, count)


def ask_box(record):
    """The canonical AskUserQuestion input for the box a pending ask is at (its "stage"). Claude passes it on unchanged."""
    tool, target = record["tool"], record["target"]
    stage = record.get("stage", 0)
    if is_simple(target):  # run it once or not at all: nothing here can be saved
        return {"questions": [{"header": f"Legion {record['id']}", "multiSelect": False,
                               "question": f"Legion check: {record['reason']}. Run this? {box_text(target)}",
                               "options": [{"label": RUN_ONCE, "description": "Run it now; ask again next time"},
                                           {"label": DONT, "description": "Skip it"}]}]}
    subs = subcommands(target) if tool in SHELL else []
    if stage:  # a later box of a long chain: parts only; the first question carries the ask's id
        first, end = _box_range(stage, len(subs))
        return {"questions": [_part_question(i + 1, subs[i], f"Legion {record['id']}" if i == first else None)
                              for i in range(first, end)]}
    first_q = {"header": f"Legion {record['id']}", "multiSelect": False,
               "question": f"Legion check: {record['reason']}. Run this? {box_text(target)}",
               "options": [{"label": RUN_ONCE, "description": "Run it now; ask again next time"},
                           {"label": ALWAYS, "description": "Save a rule so this does not ask again; choose the rule and where below"},
                           {"label": DONT, "description": "Skip it"}]}
    where = {"header": "Where", "multiSelect": False, "question": "Where should the rule apply?",
             "options": [{"label": PROJECT, "description": "Saved for this project folder"},
                         {"label": ALL, "description": "Saved for every project on this computer"},
                         {"label": SESSION, "description": "Forgotten when this Claude session ends"}]}
    if len(subs) >= 2:  # a chained command: one question per part, so each part can be saved at its own tier
        first, end = _box_range(0, len(subs))
        return {"questions": [first_q, *[_part_question(i + 1, subs[i]) for i in range(first, end)], where]}
    subcommand_ok = bool(subs) and all(s["subcommand"] for s in subs)
    base_ok = bool(subs) and all(s["base"] for s in subs)
    rule_options = [{"label": EXACT_CMD if tool in SHELL else EXACT_CALL, "description": target[:120]}]
    if subcommand_ok:
        rule_options.append({"label": SUBCMD, "description": ", ".join(_unique(s["subcommand"] for s in subs))})
    if base_ok:
        rule_options.append({"label": BASE, "description": ", ".join(_unique(s["base"] for s in subs))})
    if len(rule_options) == 1:
        rule_options.append({"label": ONCE_INSTEAD, "description": "Do not save anything"})
    rule = {"header": "Rule", "multiSelect": False, "question": "Which rule should Legion save?", "options": rule_options}
    return {"questions": [first_q, rule, where]}


def _labels(question):
    return {o["label"] for o in question.get("options", [])}


def hold(reason, tool, args, data):
    """The Ask path of a guard. None when the call may go on (approved, or a once-token was used); else the block message."""
    reason = reason.rstrip(".")  # the messages add their own full stop
    project = asks.project_key(os.environ.get("CLAUDE_PROJECT_DIR") or (data.get("cwd") if isinstance(data.get("cwd"), str) else os.getcwd()))
    session = data.get("session_id") if isinstance(data.get("session_id"), str) else ""
    target = target_of(tool, args)
    home = asks.legion_home()
    if approved(asks.read_store(home), project, session, tool, target) or asks.take_once(home, project, target):
        return None
    pending = asks.fresh_pending(home, project, session, tool, target)
    match = _chat_yes.approved(data.get("transcript_path"), pending) if pending else None  # the user typed "yes <id>" in the chat
    if match:
        asks.make_once(home, project, target)  # written first, so a parallel guard of this call finds the token
        if asks.spend_pending(home, match["id"]):
            return None
        asks.drop_once(home, project, target)  # the yes could not be spent: it does not approve
    if asks.take_once(home, project, target):  # another guard of this call may have used the same yes a moment ago
        return None
    record = asks.new_pending(home, {"project": project, "session": session, "tool": tool, "target": target,
                                     "reason": reason, "created": asks.now_iso(), "stage": 0})
    box = json.dumps(ask_box(record), separators=(",", ":"), ensure_ascii=False)
    pid = record["id"]
    chat = (' If you do not have the AskUserQuestion tool, send the user exactly the text below as its own message, word for word, '
            'with nothing before it, and end your turn. '
            f'Run the same call again only after they reply yes {pid}.\n\n{_chat_yes.question(pid, reason, tool, target)}')
    return (f"Legion check: {reason}. Ask the user before running this. Call AskUserQuestion with exactly this input, "
            f"unchanged, then do what they chose: {box}{chat}")


def _scope(record, choice):
    """(scope kind, project key) for the "Where" label picked, or None when none was picked."""
    return {PROJECT: ("project", record["project"]), ALL: ("all", ""), SESSION: ("session", record["session"])}.get(choice)


def _pick(question, answers):
    """The user's label for a question, or None when it was not answered with one of its options."""
    pick = answers.get(question["question"])
    return pick if isinstance(pick, str) and pick in _labels(question) else None


def _part_rule(sub, pick):
    """(pattern or None, skipped) for one part's choice."""
    if pick == EXACT_PART:
        return PART + sub["text"], False
    if pick == SUBCMD and sub["subcommand"]:
        return sub["subcommand"], False
    if pick == BASE and sub["base"]:
        return sub["base"], False
    return None, True


def answer(home, record, answers):
    """Act on the user's answers to the box the pending ask is at. Returns the next box to ask (the record is kept for it),
    or None when the question is over: a once-token or saved rules, or nothing (a skipped, unanswered or freeform reply)."""
    box = ask_box(record)["questions"]
    if is_simple(record["target"]):  # the simple box: Run once is the only answer that does anything; nothing is saved
        if _pick(box[0], answers) == RUN_ONCE:
            asks.make_once(home, record["project"], record["target"])
        return None
    stage = record.get("stage", 0)
    subs = subcommands(record["target"]) if record["tool"] in SHELL else []
    if stage:  # a later box: its parts, added to the progress so far
        first, _ = _box_range(stage, len(subs))
        patterns, skipped = list(record.get("patterns", [])), record.get("skipped", False)
        for offset, question in enumerate(box):
            pick = _pick(question, answers)
            if pick is None:
                return None
            pattern, miss = _part_rule(subs[first + offset], pick)
            patterns += [pattern] if pattern else []
            skipped = skipped or miss
        return _advance(home, record, patterns, skipped, subs)
    choice = _pick(box[0], answers)
    if choice == RUN_ONCE:
        asks.make_once(home, record["project"], record["target"])
        return None
    if choice != ALWAYS:
        return None
    where = _pick(box[-1], answers)
    if not where:
        return None
    if len(subs) >= 2:  # chained: the parts of the first box, then the later boxes if any
        patterns, skipped = [], False
        for question, sub in zip(box[1:-1], subs):
            pick = _pick(question, answers)
            if pick is None:
                return None
            pattern, miss = _part_rule(sub, pick)
            patterns += [pattern] if pattern else []
            skipped = skipped or miss
        return _advance(home, {**record, "where": where}, patterns, skipped, subs)
    pick = _pick(box[1], answers)
    if pick is None or pick == ONCE_INSTEAD:
        if pick == ONCE_INSTEAD:
            asks.make_once(home, record["project"], record["target"])
        return None
    scope = _scope(record, where)
    if pick in (EXACT_CMD, EXACT_CALL):
        asks.save(home, scope[0], scope[1], record["session"], exact=[record["target"]])
    elif pick == SUBCMD:
        asks.save(home, scope[0], scope[1], record["session"], patterns=_unique(s["subcommand"] for s in subs))
    elif pick == BASE:
        asks.save(home, scope[0], scope[1], record["session"], patterns=_unique(s["base"] for s in subs))
    return None


def _advance(home, record, patterns, skipped, subs):
    """After a box: the next box if parts are left (the progress is kept in the pending record), else save and finish."""
    stage = record.get("stage", 0)
    if FIRST_BOX_PARTS + LATER_BOX_PARTS * stage < len(subs):
        progress = {**record, "stage": stage + 1, "patterns": patterns, "skipped": skipped}
        asks.update_pending(home, progress)
        return ask_box(progress)
    if skipped:  # a part left at "Don't save": the line runs once, and asks again next time
        asks.make_once(home, record["project"], record["target"])
    scope = _scope(record, record.get("where"))
    if scope and patterns:
        asks.save(home, scope[0], scope[1], record["session"], patterns=patterns)
    return None
