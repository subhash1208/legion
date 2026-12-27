"""Split a shell command into its parts, the way the shell does: only at ; newline | |& & && || that are outside quotes,
substitutions, braces and comments. One left-to-right pass, linear in the length of the command.
Bash and PowerShell read the same text differently (a backslash escapes in Bash only; a backtick is an escape in PowerShell
and a substitution in Bash), so callers split under both dialects and combine the results."""
import re

BASH, POWERSHELL = 'bash', 'powershell'
DIALECTS = (BASH, POWERSHELL)
ANSI_C_STRING = 'A'  # stack entry for a $'...' string: it closes at ', and a backslash escapes inside it
OPENERS = {'$(': ')', '<(': ')', '>(': ')', '${': '}', "$'": ANSI_C_STRING}
QUOTED_BRACE = 'Q'  # stack entry for a ${...} inside "...": whether a " inside it opens a quote differs by shell, so it is Unclear
WORD_START = ' ' + chr(9) + chr(10) + ';|&('  # a # after one of these (or at the start) begins a comment; a CR is not a boundary to Bash
FANCY_QUOTES = str.maketrans('‘’‚‛“”„', "''''" + '"""')  # PowerShell reads these as ' and "


class Unclear(Exception):
    """An unclosed quote, substitution, brace or block comment: the command cannot be split, so the caller fails closed."""


def split(command, dialect=BASH):
    """(parts, separators): len(separators) == len(parts) - 1. Raises Unclear when something is left open."""
    bash = dialect == BASH
    if not bash:
        command = command.translate(FANCY_QUOTES)
    escape = chr(92) if bash else '`'
    openers = OPENERS if bash else {k: v for k, v in OPENERS.items() if k != "$'"}
    parts, seps, stack, start, i = [], [], [], 0, 0  # stack: the closer each open context waits for
    while i < len(command):
        ch, two, top = command[i], command[i:i + 2], stack[-1] if stack else ''
        if top == "'":
            if ch == "'":
                stack.pop()
            i += 1
        elif ch == escape:
            i += 2
        elif top == ANSI_C_STRING:
            if ch == "'":
                stack.pop()
            i += 1
        elif top == QUOTED_BRACE and ch == '}' or ch == top:
            stack.pop()
            i += 1
        elif top == QUOTED_BRACE and ch == '"':
            raise Unclear('a " inside "${...}"')
        elif two in openers and not (top == '"' and two in ('<(', '>(', "$'")):
            stack.append(QUOTED_BRACE if two == '${' and top in ('"', QUOTED_BRACE) else openers[two])
            i += 2
        elif ch == '"' or ch == '`' and bash or ch == "'" and top != '"':
            stack.append(ch)
            i += 1
        elif ch == '(' and top != '"' and stack:
            stack.append(')')
            i += 1
        elif stack:
            i += 1
        elif not bash and two == '<#':  # a PowerShell block comment
            end = command.find('#>', i + 2)
            if end < 0:
                raise Unclear('unclosed <#')
            i = end + 2
        elif ch == '#' and (i == 0 or command[i - 1] in WORD_START):  # a comment: to the end of the line
            ends = [e for e in (command.find(chr(10), i), None if bash else command.find(chr(13), i)) if e is not None and e >= 0]
            i = min(ends, default=len(command))
        elif ch in (';', chr(10)) or ch == chr(13) and not bash and command[i + 1:i + 2] != chr(10) or ch == '|' or ch == '&' and command[i - 1:i] not in ('>', '<') and command[i + 1:i + 2] != '>':
            sep = two if two in ('||', '|&', '&&') else ch
            parts.append(command[start:i])
            seps.append(sep)
            i += len(sep)
            start = i
        else:
            i += 1
    if stack:
        raise Unclear(f'unclosed {stack[-1]!r}')
    return tuple(parts + [command[start:]]), tuple(seps)


# A line that does nothing but let cat write the text below it to one file: `cat > FILE <<'WORD'` or `cat <<'WORD' > FILE`.
# The end word is quoted, so the shell reads nothing in the text; FILE is plain or fully quoted; nothing else is on the line.
_CAT = r"[ \t\n]*(?:(?:/usr)?/bin/)?cat[ \t]*"
_FILE = r">>?[ \t]*(?:~?[\w./:-]+|\"[^\"$`\\\n]*\"|'[^'\n]*')"
_WORD = r"<<(-?)[ \t]*(['\"])(\w+)\2"
WRITE_LINES = [re.compile(p) for p in (rf"{_CAT}{_FILE}[ \t]+{_WORD}[ \t]*\n", rf"{_CAT}{_WORD}[ \t]*{_FILE}[ \t]*\n")]


def written_text(command):
    """(the command without the text of the file writes it starts with, what follows them), or None when it starts with none.
    Anything the pattern above does not spell out counts as none: a \\, a substitution, a second heredoc, a CR."""
    if '\r' in command or '\0' in command:
        return None
    heads, at = '', 0
    while m := next(filter(None, (p.match(command, at) for p in WRITE_LINES)), None):
        dash, word, line = m.group(1), m.group(3), None
        pos = m.end()
        while line != word:  # to the first line that is exactly the end word (after `<<-`: tabs before it are dropped)
            if pos > len(command) - 1:
                return None
            end = command.find('\n', pos)
            end = len(command) if end < 0 else end
            line = command[pos:end].lstrip('\t') if dash else command[pos:end]
            pos = end + 1
        heads, at = heads + m.group(0), min(pos, len(command))
    return (heads + command[at:], command[at:]) if heads else None


def without_written_text(command):
    """The command without the text it writes, when writing text to files is all it does; any other command as it is."""
    found = written_text(command)
    return found[0] if found and not found[1].strip(' \t\n') else command


