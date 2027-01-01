"""Whether a PowerShell command is plain: every piece is understood and only listed cmdlets run, so a $name in command
position can only be a value. approvals.kinds then skips its fail-closed raise for such a name."""
import re

__all__ = ['plain_powershell']

PS_NOT_PLAIN = re.compile(r"""[`^#<]|@["']|::|[^\x00-\x7f]|\r|alias:|function:|variable:|\$(?:executioncontext|pscmdlet|host|myinvocation|input)\b""", re.I)
PS_VAR = re.compile(r'\$(?:env:)?[A-Za-z_]\w*', re.I)
PS_DQ_VAR = re.compile(r'\$(?:\{env:[A-Za-z_]\w*(?:\(x86\))?\}|(?:env:)?[A-Za-z_]\w*)', re.I)  # all that "..." may interpolate
PS_WORD = re.compile(r'[\w\-/\\:*?~%][\w\-./\\:*?~%=]*')  # = inside a word: --test-coverage-lines=80
PS_MEMBER = re.compile(r'\.([A-Za-z_]\w*)')
PS_INDEX = re.compile(r'\[\d+\]')
PS_REDIR_AMP = re.compile(r'&\d+')  # the &1 of 2>&1
PS_NUMBER = re.compile(r'-?\d+(?:\.\d+)?')
PS_DRIVE = re.compile(r'[A-Za-z][A-Za-z0-9]+:')  # a drive of two or more letters (alias:, function:, env:), anywhere in a text
PS_ALIAS = {'ls': 'get-childitem', 'dir': 'get-childitem', 'gci': 'get-childitem', 'gc': 'get-content', 'cat': 'get-content',
            'gi': 'get-item', 'gps': 'get-process', 'cd': 'set-location', 'sl': 'set-location', 'where': 'where-object',
            '?': 'where-object', '%': 'foreach-object', 'select': 'select-object', 'sls': 'select-string',
            'sort': 'sort-object', 'measure': 'measure-object', 'ft': 'format-table', 'fl': 'format-list',
            'echo': 'write-output', 'copy': 'copy-item', 'cp': 'copy-item', 'sleep': 'start-sleep'}
PS_CMDS = {'get-childitem', 'get-item', 'get-content', 'get-ciminstance', 'get-process', 'get-date', 'get-location',
           'get-filehash', 'test-path', 'resolve-path', 'join-path', 'split-path', 'where-object', 'foreach-object',
           'select-object', 'select-string', 'sort-object', 'group-object', 'measure-object', 'format-table',
           'format-list', 'out-string', 'out-null', 'write-output', 'write-host', 'new-item', 'copy-item', 'set-location',
           'start-sleep', 'convertfrom-json', 'convertto-json', 'mkdir'}
PS_BLOCK = {'where-object', 'foreach-object'}  # these take a { } block; foreach-object takes only that block
PS_PATH = {'copy-item', 'new-item', 'set-location', 'mkdir'}  # path arguments: no drive of two or more letters, no group
PS_PROGRAMS = {'node', 'python', 'git', 'npm', 'pnpm', 'yarn', 'npx'}  # only as the head of their own pipeline, with no $ in it
PS_NODE = {'node', 'python'}  # before the script name only these flags; any -e, -c, -m, -p, -r and long loaders fail
PS_NODE_FLAGS = {'--version', '-v', '--check', '--test', '--experimental-test-coverage'}
PS_PARAMS = ('outvariable', 'pipelinevariable', 'errorvariable', 'informationvariable', 'warningvariable', 'membername',
             'ov', 'pv', 'ev', 'iv', 'wv')  # any prefix is banned
PS_AUTO = {'_', 'psitem', 'foreach', 'switch', 'matches', 'args', 'this', 'pwd', 'error', 'ofs'}  # PowerShell sets these itself
PS_METHODS = {'contains', 'startswith', 'endswith', 'tostring', 'trim', 'split', 'replace', 'tolower', 'toupper',
              'substring', 'adddays', 'addhours', 'addminutes'}
PS_BINOPS = {'-and', '-or', '-eq', '-ne', '-gt', '-lt', '-ge', '-le', '-like', '-notlike', '-match', '-notmatch', '-contains',
             '-f', '-join', 'in'}
PS_FOLLOW = {';', '|', '&&', '||', '\n', '}', ')', ',', '=', '+=', '+', '>'}  # what may end a value at command position
PS_KEYWORDS = {'-not', '!', 'foreach', 'if', 'elseif'}
PS_CONT_OPS = {'|', '&&', '||', ',', '+', '=', '+=', '>', '(', '@(', '{'}  # a newline after these does not end the statement
PS_CONT_WORDS = PS_BINOPS | {'-not', '!'}
PS_STARTS = {('op', ';'), ('op', '\n'), ('op', '&&'), ('op', '||')}
PS_ENDS = {('op', ';'), ('op', '\n'), ('op', '|'), ('op', '&&'), ('op', '||'), ('op', '}'), ('op', ')')}


class _Unplain(Exception):
    """PowerShell the plain check does not understand: the `$name` raise stays."""


def _ps_sq(text, i):
    """Index after the single-quoted string whose body starts at i ('' is an escaped quote)."""
    while True:
        k = text.find("'", i)
        if k < 0:
            raise _Unplain
        if text[k + 1:k + 2] != "'":
            return k + 1
        i = k + 2


def _ps_dq(text, i):
    """(index after the double-quoted string whose body starts at i, whether it interpolates); each $ part is checked."""
    interp = False
    while i < len(text):
        ch = text[i]
        if ch == '"':
            if text[i + 1:i + 2] != '"':
                return i + 1, interp
            i += 2
        elif ch == '$':
            interp = True
            if text[i + 1:i + 2] == '(':
                toks, i = _ps_tokens(text, i + 2, ')')
                _ps_check(toks)
            else:
                m = PS_DQ_VAR.match(text, i)
                if not m or text[m.end():m.end() + 1] in ('.', '[', ':'):
                    raise _Unplain
                i = m.end()
        else:
            i += 1
    raise _Unplain


def _ps_tokens(text, i, closer=None):
    """(tokens, index after them): to the end, or to the ) that closes a $( ) when closer is ')'."""
    toks, depth = [], 0
    while i < len(text):
        ch, two = text[i], text[i:i + 2]
        # a quote, $ or word glued to the token before it (alia's:iex', alia$s, 'a'b) is one name split in two: unknown
        touch = i > 0 and text[i - 1] not in ' \t\n' and bool(toks) and toks[-1][0] in ('word', 'str', 'var')
        if touch and (ch in '\'"$' or PS_WORD.match(text, i)):
            raise _Unplain
        if ch in ' \t':
            i += 1
        elif ch == '\n':  # a newline after an operator that needs an operand continues the statement
            last = toks[-1] if toks else None
            if not last or not (last[0] == 'op' and last[1] in PS_CONT_OPS or last[0] == 'word' and last[1].lower() in PS_CONT_WORDS):
                toks.append(('op', ch))
            i += 1
        elif ch == '"':
            end, interp = _ps_dq(text, i + 1)
            toks.append(('str', None if interp else text[i + 1:end - 1]))
            i = end
        elif ch == "'":
            end = _ps_sq(text, i + 1)
            toks.append(('str', text[i + 1:end - 1]))
            i = end
        elif ch == '$':
            m = PS_VAR.match(text, i)  # $( and ${ outside a string fall here and fail
            if not m:
                raise _Unplain
            toks.append(('var', m.group()[1:].lower()))
            i = m.end()
        elif ch == '.':  # a property or a method right after a value; a call operator fails here
            m = PS_MEMBER.match(text, i)
            if not m or i == 0 or not (text[i - 1].isalnum() or text[i - 1] in '_)]\'"'):
                raise _Unplain
            toks.append(('member', m.group(1)))
            i = m.end()
        elif ch == '[':  # only an index of digits after a name
            m = PS_INDEX.match(text, i)
            if not m or i == 0 or not text[i - 1].isalnum():
                raise _Unplain
            toks.append(('index', m.group()))
            i = m.end()
        elif two == '@(':
            depth += 1
            toks.append(('op', two))
            i += 2
        elif ch == '(':
            depth += 1
            toks.append(('op', ch))
            i += 1
        elif ch == ')':
            if closer and depth == 0:
                return toks, i + 1
            depth -= 1
            toks.append(('op', ch))
            i += 1
        elif two in ('||', '&&', '+='):
            toks.append(('op', two))
            i += 2
        elif ch == '>':
            toks.append(('op', ch))
            m = PS_REDIR_AMP.match(text, i + 1)
            if m:
                toks.append(('word', m.group()))
            i = m.end() if m else i + 1
        elif ch in ';,{}|=+':
            toks.append(('op', ch))
            i += 1
        elif ch == '!':
            toks.append(('word', ch))
            i += 1
        else:
            m = PS_WORD.match(text, i)
            if not m:
                raise _Unplain
            toks.append(('word', m.group()))
            i = m.end()
    if closer:
        raise _Unplain
    return toks, i


def _ps_bad_param(word):
    """True for a switch that is a prefix of a parameter that takes a variable or a scriptblock result (-OutVariable, -ov)."""
    name = word[1:].split(':')[0].lower() if word.startswith('-') else ''
    return bool(name) and any(p.startswith(name) for p in PS_PARAMS)


AFTER_NAME = re.compile(r'\s*(?:[,.\[]|[-+*/%?|&^!<>]*=(?!=))')  # what makes a bare name more than a plain $name use


def _literal_value(toks, name):
    """True when the tokens hold `$name = <one whole literal string with no drive>` at a statement start."""
    for n, tok in enumerate(toks):
        if tok == ('var', name) and toks[n + 1:n + 2] == [('op', '=')] and (n == 0 or toks[n - 1] in PS_STARTS):
            value = toks[n + 2] if n + 2 < len(toks) else None
            end = toks[n + 3] if n + 3 < len(toks) else ('op', ';')
            if value and value[0] == 'str' and value[1] is not None and not PS_DRIVE.search(value[1]) and end in PS_ENDS:
                return True
    return False


def _plain_use(command, p, name):
    """True when the bare name at p is a plain $name: directly after $, not in a list or group, not a member, scope or assignment."""
    if p < 1 or command[p - 1] != '$':
        return False
    j = p - 2
    while j >= 0 and command[j] in ' \t\n':
        j -= 1
    if j >= 0 and command[j] in ',(':
        return False
    return not AFTER_NAME.match(command, p + len(name))


def _safe_names(command, toks):
    """Names a path cmdlet may take: assigned once in the raw text, at a statement start, from one whole literal string with no
    drive, and every other bare mention of the name in the raw text is a plain $name use. Strings count too."""
    safe = set()
    for name in {val for kind, val in toks if kind == 'var' and ':' not in val} - PS_AUTO:
        esc = re.escape(name)
        assigns = list(re.finditer(r'\$' + esc + r'\s*=', command, re.I))
        if len(assigns) != 1:
            continue
        at = assigns[0].start() + 1
        before = command[:at - 1].rstrip(' \t')
        if (before and before[-1] not in ';\n&|') or not _literal_value(toks, name):
            continue
        if all(_plain_use(command, m.start(), name) for m in re.finditer(r'(?<!\w)' + esc + r'(?!\w)', command, re.I)
               if m.start() != at):
            safe.add(name)
    return frozenset(safe)


class _PsPlain:
    """Reads one PowerShell statement list token by token; a token it does not understand raises _Unplain."""

    def __init__(self, safe):
        self.safe = safe  # names that may be passed to the path cmdlets (see _safe_names)
        self.cmd = True  # a command or an expression starts at the next token
        self.args = False  # the next words are arguments of `cur`
        self.pend = False  # a value at command position: the next token ends it or joins it with an operator
        self.prog = False  # inside a program's pipeline: no variables, no interpolated strings
        self.script = False  # node or python has read its script name
        self.cur, self.cur_args = None, []  # the command whose arguments are read, and those (lower case)
        self.blockable, self.has_block = False, False  # a { block may come next; cur has had its block
        self.redir, self.assignable = False, False  # the next token is a redirect target; the last token is a $name to assign
        self.frames = []  # (kind, saved state) for each open ( @( {
        self.prev = (None, None)

    def feed(self, kind, val):
        prev, self.prev = self.prev, (kind, val)
        assignable, self.assignable = self.assignable, False
        if self.redir:
            self.redir = False
            if kind not in ('word', 'str', 'var'):
                raise _Unplain
        elif kind == 'member':
            if prev[0] not in ('var', 'str', 'index', 'member') and prev != ('op', ')'):
                raise _Unplain
        elif kind == 'index':
            if prev[0] != 'var':
                raise _Unplain
        elif kind == 'op' and val == '(' and prev[0] == 'member':  # a method call: the value goes on
            if prev[1].lower() not in PS_METHODS:
                raise _Unplain
            self._open('group')
        else:
            follow, self.pend = self.pend, False
            if follow and not (kind == 'op' and val in PS_FOLLOW or kind == 'word' and val.lower() in PS_BINOPS):
                raise _Unplain
            if kind == 'op':
                self._op(val, prev, assignable, follow)
            elif kind == 'word':
                self._word(val, prev, follow)
            else:
                self._value(kind, val)

    def finish(self):
        if self.frames:
            raise _Unplain
        self._end_command()

    def _op(self, val, prev, assignable, follow):
        if val in (';', '|', '&&', '||', '\n'):
            self._end_command()
            self.cmd, self.args, self.blockable = True, False, False
            self.prog = self.prog and val == '|'
        elif val == ',':
            self.cmd = not self.args
        elif val in ('=', '+='):
            if not assignable:
                raise _Unplain
            self.cmd = True
        elif val == '+':
            if not follow:
                raise _Unplain
            self.cmd = True
        elif val == '>':
            self.redir = True
        elif val in ('(', '@('):
            if not (self.cmd or self.args):
                raise _Unplain
            header = prev[0] == 'word' and prev[1].lower() in ('if', 'elseif', 'foreach')
            self._open('header' if header else 'group')
        elif val == ')':
            if not self.frames or self.frames[-1][0] == 'block':
                raise _Unplain
            self._end_command()
            header = self.frames[-1][0] == 'header'
            self._restore()
            if header:  # the block of if / elseif / foreach comes next
                self.pend, self.cmd, self.blockable = False, False, True
        elif val == '{':
            if not self.blockable:
                raise _Unplain
            self._open('block')
        else:  # }
            if not self.frames or self.frames[-1][0] != 'block':
                raise _Unplain
            self._end_command()
            self._restore()
            self.cmd, self.pend, self.has_block = True, False, True

    def _word(self, w, prev, follow):
        wl = w.lower()
        if follow:  # an operator word after a value: -and, -f, in
            self.cmd = True
        elif self.args:
            if self.cur == 'foreach-object':  # only its block: no bare words either
                raise _Unplain
            if self.cur in PS_NODE:
                self._node_arg(w)
            if self.cur in PS_PATH and PS_DRIVE.search(w) or self.cur in PS_CMDS and _ps_bad_param(w):
                raise _Unplain
            self.cur_args.append(wl)
        elif not self.cmd:
            raise _Unplain
        elif PS_NUMBER.fullmatch(w):
            self._value('num', w)
        elif wl in PS_KEYWORDS:
            pass
        elif wl == 'else':
            self.cmd, self.blockable = False, True
        elif PS_ALIAS.get(wl, wl) in PS_CMDS:
            name = PS_ALIAS.get(wl, wl)
            if name in PS_PATH and prev == ('op', '|'):  # no pipeline input for the path cmdlets
                raise _Unplain
            self.cur = name
            self.cmd, self.args, self.cur_args, self.blockable = False, True, [], name in PS_BLOCK
        elif wl in PS_PROGRAMS and prev not in (('op', '|'), ('op', '&&'), ('op', '||')):  # nothing is piped into a program
            self.cmd, self.args, self.prog, self.script, self.cur, self.cur_args = False, True, True, False, wl, []
        else:
            raise _Unplain

    def _node_arg(self, text):
        """node and python: before the script name only the flags in PS_NODE_FLAGS and --test-coverage-*; the first other word is the script."""
        if self.script:
            return
        low = text.lower()
        if low in PS_NODE_FLAGS or low.startswith('--test-coverage-'):
            return
        if text.startswith('-'):
            raise _Unplain
        self.script = True

    def _value(self, kind, val):
        if self.prog and (kind == 'var' or val is None):
            raise _Unplain
        if self.args:
            if self.cur in PS_BLOCK and kind in ('var', 'str'):  # block cmdlets take their block only
                raise _Unplain
            if self.cur in PS_PATH and (kind == 'var' and val not in self.safe or kind == 'str' and (val is None or PS_DRIVE.search(val))):
                raise _Unplain
            if self.cur in PS_NODE and kind == 'str':
                self._node_arg(val)
            return
        if not self.cmd:
            raise _Unplain
        self.cmd, self.pend = False, True
        self.assignable = kind == 'var' and not val.startswith('env:')

    def _open(self, kind):
        if self.args and self.cur in PS_PATH | PS_PROGRAMS:  # no group and no method call inside their arguments
            raise _Unplain
        self.frames.append((kind, (self.cmd, self.args, self.pend, self.prog, self.script, self.cur, self.cur_args, self.has_block)))
        self.cmd, self.args, self.pend, self.blockable, self.has_block = True, False, False, False, False
        self.cur, self.cur_args = None, []

    def _restore(self):
        _, (self.cmd, self.args, pend, self.prog, self.script, self.cur, self.cur_args, self.has_block) = self.frames.pop()
        self.pend, self.cmd, self.blockable = pend or self.cmd, False, False  # a closed group is a value

    def _end_command(self):
        """Checks the command that just ended: New-Item needs -ItemType Directory, ForEach-Object needs its block."""
        if self.cur == 'new-item' and not any(self.cur_args[k:k + 2] == ['-itemtype', 'directory'] for k in range(len(self.cur_args))):
            raise _Unplain
        if self.cur == 'foreach-object' and not self.has_block:
            raise _Unplain
        self.cur, self.cur_args, self.has_block = None, [], False


def _ps_check(toks, safe=frozenset()):
    """Raise _Unplain unless the tokens of one PowerShell statement list are plain."""
    walk = _PsPlain(safe)
    for kind, val in toks:
        walk.feed(kind, val)
    walk.finish()


def plain_powershell(command):
    """True when PowerShell reads the whole raw command as plain text and listed cmdlets, so a $name in command position runs
    nothing. Any doubt is False, which keeps the raise."""
    if PS_NOT_PLAIN.search(command):
        return False
    try:
        toks = _ps_tokens(command, 0)[0]
        _ps_check(toks, _safe_names(command, toks))
    except (_Unplain, RecursionError):
        return False
    return True
