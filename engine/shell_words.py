"""Split a shell command into its parts, the way the shell does: only at ; newline | |& & && || that are outside quotes,
substitutions, braces and comments. One left-to-right pass, linear in the length of the command.
Bash and PowerShell read the same text differently (a backslash escapes in Bash only; a backtick is an escape in PowerShell
and a substitution in Bash), so callers split under both dialects and combine the results."""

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
