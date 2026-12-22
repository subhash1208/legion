"""Builders for the chat transcript lines that the chat-yes tests write: a user's typed message, a project thread's wrapper,
Claude's text or tool input, a thread post with its result, and the pending check record (made through engine.asks)."""
import datetime, json, shutil, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'hooks'))
sys.path.insert(0, str(ROOT))
import _chat_yes  # noqa: E402
from engine import asks  # noqa: E402

TARGET = 'npm publish --access public'
POST = _chat_yes.POST


def stamp(at):
    """A timestamp as Claude Code writes it: UTC with a Z."""
    return at.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'


def human(at, text, **extra):
    """A message the user typed in the laptop chat."""
    return {'type': 'user', 'origin': {'kind': 'human'}, 'promptSource': 'typed', 'timestamp': stamp(at),
            'message': {'role': 'user', 'content': text}, **extra}


def wrapped(at, body, trust='principal', **extra):
    """A project thread's message: the body is already HTML-escaped, as the wrapper holds it."""
    attrs = 'trigger="true" from="human"' + (f' trust="{trust}"' if trust else '')
    text = f'<wake reason="thread"><message {attrs}>{body}</message></wake>'
    return human(at, text, **{'projectsUserTurn': True, 'ownTypedPost': True, **extra})


def said(at, *blocks):
    """Claude's message: each string is a text block, each dict a tool_use input."""
    content = [{'type': 'text', 'text': b} if isinstance(b, str) else {'type': 'tool_use', 'name': 'AskUserQuestion', 'input': b}
               for b in blocks]
    return {'type': 'assistant', 'timestamp': stamp(at), 'message': {'role': 'assistant', 'content': content}}


def shown(rid, target=TARGET, reason='publish the package', tool='Bash'):
    """The question a check puts in the chat, built by the same code the guard uses."""
    return _chat_yes.question(rid, reason, tool, target)


def posted(at, text, tool_id='p1', is_error=False, name=POST):
    """A thread post of `text` (its tool_use) and the result the thread gave back."""
    call = {'type': 'assistant', 'timestamp': stamp(at), 'message': {'role': 'assistant', 'content': [
        {'type': 'tool_use', 'id': tool_id, 'name': name, 'input': {'text': text}}]}}
    result = {'type': 'user', 'timestamp': stamp(at + datetime.timedelta(milliseconds=500)), 'message': {'role': 'user', 'content': [
        {'type': 'tool_result', 'tool_use_id': tool_id, 'content': 'posted', 'is_error': is_error}]}}
    return [call, result]


def write(path, entries, raw=()):
    """A transcript file: one JSON line per entry, then any raw lines (for garbage or filler)."""
    lines = [json.dumps(e) for e in entries] + list(raw)
    Path(path).write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return str(path)


class Chat:
    """A temp folder, a pending check record made the way the guard makes it, and times relative to its creation."""
    def __init__(self, target=TARGET, session='s1'):
        self.tmp = Path(tempfile.mkdtemp())
        self.home, self.path = self.tmp / 'home', self.tmp / 'session.jsonl'
        self.project = str(self.tmp / 'proj')
        self.record = asks.new_pending(self.home, {'project': self.project, 'session': session, 'tool': 'Bash',
                                                   'target': target, 'reason': 'publish the package',
                                                   'created': asks.now_iso(), 'stage': 0})
        self.rid = self.record['id']
        self.base = datetime.datetime.fromisoformat(self.record['created'])

    def at(self, seconds):
        return self.base + datetime.timedelta(seconds=seconds)

    def cleanup(self):
        shutil.rmtree(self.tmp, True)

    def file(self, entries, raw=()):
        return write(self.path, entries, raw)
