"""Finds the user's typed "yes <id>" in the chat transcript, for a Solis check that has no answer box (no AskUserQuestion tool).

Claude Code writes every chat message to the transcript. settings-guard blocks ordinary writes to it from a session, so a
yes found here is very likely typed by the user after Solis's check was in the chat. Any doubt means not approved.
The check's question is built here too, so the text Claude shows and the text looked for cannot differ.
"""
import html
import json
import os
import re
import sys
from datetime import datetime

SHELL = ("Bash", "PowerShell", "Monitor")
CHAT_SHOWN = 1500  # the characters of a command a chat check shows; the question says how many it leaves out
TAIL_BYTES = 4 * 1024 * 1024  # a hook that runs too long lets the call through, so only the end of a long chat is read
TRIGGER = re.compile(r'<message\b[^>]*\btrigger="true"[^>]*>')  # a project thread wraps the user's words in this tag
NOTE = re.compile(r"<system-reminder>.*?(?:</system-reminder>|\Z)", re.DOTALL)  # Claude Code attaches these to a message
YES = re.compile(r"yes[\s,:]+([0-9a-f]{4})[.!?]*", re.IGNORECASE)  # "yes<id>" with no separator is refused
POST = "mcp__hearthbot__post_message"  # a project thread shows the user what this posts
RUNS = re.compile(r"[ \t]{5,}")  # a run of spaces and tabs; a long one could push the rest of a line out of view
BLANKS = {0x115F, 0x1160, 0x3164, 0xFFA0, 0x2800}  # characters that look empty, so they are written out
TRY = re.compile(r"\byes[\s,:]*([0-9a-f]{4})\b", re.IGNORECASE)  # TRY, CITED, BY_USER only word a refusal, never approve
CITED = re.compile(r"<cited\b([^<>]*)>([^<]*)</cited>")  # a passed-on message quotes its author's words in this tag
BY_USER = re.compile(r"""\bauthor=["']user["']""")


def _run(match):
    """A long run shown as its count: spaces only (20 or more), tabs only (5 or more), or a mix (20 or more)."""
    run = match.group()
    kinds, n = set(run), len(run)
    if kinds == {" "} and n >= 20:
        return f"[{n} spaces]"
    if kinds == {"\t"} and n >= 5:
        return f"[{n} tabs]"
    if kinds == {" ", "\t"} and n >= 20:
        return f"[{n} spaces and tabs]"
    return run


def printable(text):
    """The text with long runs of spaces and tabs counted, and every character that is not printable (but newline and tab)
    or looks blank written as an escape, so none can hide."""
    text = RUNS.sub(_run, text)
    out = []
    for c in text:
        if c in "\n\t" or (c.isprintable() and ord(c) not in BLANKS):
            out.append(c)
        else:
            out.append(f"\\u{ord(c):04x}" if ord(c) <= 0xFFFF else f"\\U{ord(c):08x}")
    return "".join(out)


def _voids(name):
    """True for a project-thread tool that edits or deletes a message: it changes what the user was shown."""
    return isinstance(name, str) and name.startswith("mcp__hearthbot__") and ("edit" in name or "delete" in name)


ANOTHER_CHECK = "Another check also asks: "  # the lead of a check whose yes other checks of the call already hold


def shown_reason(record):
    """The reason as every question shows it and a typed yes is matched against: a check that other checks' yes is held for names them."""
    also = record.get("also")
    if not also:
        return record["reason"]
    return f"{ANOTHER_CHECK}{record['reason']}. Your yes also covers what you already approved for this command: {'; '.join(also)}"


def question(pid, reason, tool, target):
    """The check's question as the user sees it, and the text the yes is looked for in."""
    word = "command" if tool in SHELL else "call"
    text = printable(target)
    shown = text[:CHAT_SHOWN]
    longest = max((len(run) for run in re.findall("`+", shown)), default=0)
    fence = "`" * max(3, longest + 1)  # longer than any backtick run in the command, so the command cannot close it
    cut = f"\n(This is the first {CHAT_SHOWN} of {len(text)} characters. The rest is not shown.)" if len(text) > CHAT_SHOWN else ""
    return (f"Solis check {pid}: {reason}. The {word}:\n{fence}\n{shown}\n{fence}{cut}\n"
            f"Reply yes {pid} to run it once, or no to skip it.")


def _time(stamp):
    """An aware datetime from a transcript or record timestamp (UTC written with Z), or None."""
    try:
        at = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None
    return at if at.tzinfo else None


def _text(message):
    """The text of a message: its string content, or its text blocks joined."""
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(b["text"] for b in content if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str))


def _human(entry):
    """True for a message a person sent: not Claude's, a helper's, a relay's, a notice or a tool result."""
    if entry.get("type") != "user" or entry.get("isMeta") or entry.get("isSidechain"):
        return False
    origin = entry.get("origin")
    if not isinstance(origin, dict) or origin.get("kind") != "human":
        return False
    content = (entry.get("message") or {}).get("content")
    return not (isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content))


def _queued(entry):
    """True for a message sent while Claude worked: it never approves, but it cancels an earlier yes."""
    att = entry.get("attachment")
    return (entry.get("type") == "attachment" and isinstance(att, dict) and att.get("type") == "queued_command"
            and isinstance(att.get("origin"), dict) and att["origin"].get("kind") == "human")


def without_notes(text):
    """The text without the notes Claude Code attaches (the time, for example): the user did not type them."""
    return NOTE.sub("", text)


def trigger_body(text):
    """The body of the user's message in a project thread's wrapper, HTML-unescaped and without attached notes; None unless
    there is exactly one such tag."""
    tags = TRIGGER.findall(text)
    if len(tags) != 1 or 'from="human"' not in tags[0] or 'trust="principal"' not in tags[0]:
        return None
    start = text.index(tags[0]) + len(tags[0])
    end = text.find("</message>", start)
    return None if end < 0 else without_notes(html.unescape(text[start:end]))


def _typed(entry):
    """The words a person typed, or None when the message cannot be read as typed (it then cancels an earlier yes)."""
    text = without_notes(_text(entry.get("message")))
    if entry.get("projectsUserTurn") is True:
        # Claude Code 2.1.358 leaves ownTypedPost out of a typed reply; a key that is present must still be True
        own = entry.get("ownTypedPost") is True or "ownTypedPost" not in entry and entry.get("verifiedSlackHumanTurn") is True
        return trigger_body(text) if own else None
    if entry.get("promptSource") not in ("typed", "queued"):
        return None
    if (entry.get("mayNotBeTyped") or entry.get("textNotTyped")) and entry.get("ownTypedPost") is not True:
        return None
    return text


def _lines(text):
    """The text line by line: CRLF as LF, spaces and tabs at each line's ends dropped, the line breaks kept. A line held
    as "# note" then "rm -rf build" must not read as one comment line."""
    return "\n".join(ln.strip(" \t") for ln in text.replace("\r\n", "\n").split("\n"))


def _has(text, need):
    """True when the text starts with the whole check (need, from _lines), compared line by line; text after it is allowed."""
    return isinstance(text, str) and _lines(text).strip().startswith(need)


def _input_text(block):
    """The text input of a tool_use block, or None."""
    inp = block.get("input")
    return inp.get("text") if isinstance(inp, dict) else None


def _shown(entries, need, created, thread):
    """True when Claude showed the user the whole check after `created`: in a chat's text, or in a thread's post that
    posted without an error and no edit or delete followed."""
    shown, posts = False, set()  # posts: ids of the thread posts that carry the check and wait for their result
    for entry in entries:
        if entry.get("isSidechain"):
            continue
        content = (entry.get("message") or {}).get("content")
        blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
        if entry.get("type") == "user" and thread:
            for b in blocks:
                if b.get("type") == "tool_result" and b.get("tool_use_id") in posts and not b.get("is_error"):
                    shown = True
                    posts.discard(b["tool_use_id"])
        elif entry.get("type") == "assistant":
            at = _time(entry.get("timestamp") or "")
            late = at is not None and at > created
            for b in blocks:
                if b.get("type") == "text" and not thread and late and _has(b.get("text"), need):
                    shown = True
                elif b.get("type") == "tool_use" and thread and _voids(b.get("name")):
                    shown, posts = False, set()  # an edit or delete after the check voids it
                elif b.get("type") == "tool_use" and thread and b.get("name") == POST and late \
                        and isinstance(b.get("id"), str) and _has(_input_text(b), need):
                    posts.add(b["id"])
    return shown


def _tail_lines(path):
    """The lines of the last TAIL_BYTES of a file, decoded; a cut first line is dropped."""
    with open(path, "rb") as fh:
        start = max(0, fh.seek(0, os.SEEK_END) - TAIL_BYTES)
        fh.seek(start)
        lines = fh.read().split(b"\n")
    if start:
        lines = lines[1:]
    return [raw.decode("utf-8", errors="replace") for raw in lines]


def _entries(transcript_path):
    """The chat entries at the end of the transcript."""
    if not isinstance(transcript_path, str) or not os.path.isfile(transcript_path):
        return []
    entries = []
    for line in _tail_lines(transcript_path):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict):
            entries.append(entry)
    return entries


def _scan(entries, records):
    latest = None  # (position, time, typed words or None) of the newest message a person sent; None words cancel
    for position, entry in enumerate(entries):
        if _human(entry):
            latest = (position, _time(entry.get("timestamp") or ""), _typed(entry))
        elif _queued(entry):
            att = entry["attachment"]
            latest = (position, _time(entry.get("timestamp") or "") or _time(att.get("timestamp") or ""), None)
    if latest is None or latest[1] is None or latest[2] is None:
        return None
    position, at, typed = latest
    match = YES.fullmatch(typed.strip())
    if match is None:
        return None
    record = next((r for r in records if r["id"] == match.group(1).lower()), None)  # only the record the reply names
    if record is None:
        return None
    created = _time(record["created"])
    if created is None or at <= created:
        return None
    need = _lines(question(record["id"], shown_reason(record), record["tool"], record["target"]))
    thread = entries[position].get("projectsUserTurn") is True
    return record if _shown(entries[:position], need, created, thread) else None


def _reply(entry):
    """(words, passed on) of a message that may answer a check: a person's, or one passed on from another chat; else None."""
    if _human(entry) or _queued(entry):
        text = _text({"content": entry["attachment"].get("prompt")} if _queued(entry) else entry.get("message"))
        tags = TRIGGER.findall(text)
        if tags:  # a thread's wrapper also holds earlier posts, so only the tagged message is the reply
            text = html.unescape(text.split(tags[-1], 1)[1].split("</message>", 1)[0])
        return without_notes(text), False
    if entry.get("type") != "user" or entry.get("isSidechain"):
        return None
    text = _text(entry.get("message"))
    if "<relay" not in text:
        return None
    cited = [html.unescape(body) for attrs, body in CITED.findall(text) if BY_USER.search(attrs)]
    return ("\n".join(cited), True) if cited else None


def _names(entry, text):
    """True when Claude's message or thread post holds the text."""
    content = (entry.get("message") or {}).get("content") if entry.get("type") == "assistant" else None
    blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
    return any(text in str(b.get("text") or _input_text(b) or "") for b in blocks)


def _why_not(entries, records):
    """One sentence on why the newest reply, a yes attempt, approved none of these checks; None when it is not one."""
    latest = None
    for position, entry in enumerate(entries):
        reply = _reply(entry)
        if reply:
            latest = (position, entry, *reply)
    if latest is None:
        return None
    position, entry, words, passed_on = latest
    attempt = TRY.search(words)
    at = _time(entry.get("timestamp") or "")
    made = [t for t in (_time(r.get("created")) for r in records) if t]
    if not attempt or at is None or not made or at <= min(made):  # an older yes answered an earlier check
        return None
    code = attempt.group(1).lower()
    record = next((r for r in records if r["id"] == code), None)
    if not record and any(_names(e, f"Solis check {code}:") for e in entries):
        return None  # another check of this chat: its yes may well have counted
    if record and passed_on:
        return "it was typed in another chat and passed on. Type it here, in this thread."
    if record:
        need = _lines(question(record["id"], shown_reason(record), record["tool"], record["target"]))
        # a queued message carries no thread flag of its own, so any message in the chat may give it
        thread = any(e.get("projectsUserTurn") is True for e in (entries if _queued(entry) else [entry]))
        if not _shown(entries[:position], need, _time(record["created"]), thread):
            again = "again" if len(printable(record["target"])) > CHAT_SHOWN else "in full"
            return f"the whole check was not shown before it. It is shown {again} now."
    else:
        return "the code was for another check, or was already used."
    if not YES.fullmatch(words.strip()):
        return "send only yes and the code, nothing else."
    return "Claude Code did not mark it as typed by you."


def approved(transcript_path, records, why=None):
    """The pending record that the user's latest typed "yes <id>" approves, or None. Any doubt, or a read error, is None.
    A list given as `why` gets the sentence on why a yes attempt did not count."""
    try:
        if not records:
            return None
        entries = _entries(transcript_path)
        record = _scan(entries, records)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        sys.stderr.write(f"[chat-yes] {type(exc).__name__}: {exc}\n")  # a read or format failure: not approved
        return None
    if record is None and why is not None:
        try:
            sentence = _why_not(entries, records)
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError) as exc:
            sys.stderr.write(f"[chat-yes] no reason: {type(exc).__name__}: {exc}\n")  # the block stays the same without it
        else:
            why.extend([sentence] if sentence else [])
    return record
