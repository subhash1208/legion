"""Split a shell command into its parts, the way the shell does: only at ; newline | |& & && || that are outside quotes,
substitutions and braces. One left-to-right pass, linear in the length of the command."""


class Unclear(Exception):
    """An unclosed quote, substitution or brace: the command cannot be split, so the caller fails closed."""


OPENERS = {'$(': ')', '<(': ')', '>(': ')', '${': '}', "$'": 'A'}  # 'A': a $'...' string, where a backslash escapes


def split(command):
    """(parts, separators): len(separators) == len(parts) - 1. Raises Unclear when a quote, substitution or brace is left open."""
    parts, seps, stack, start, i = [], [], [], 0, 0  # stack: the closer each open context waits for
    while i < len(command):
        ch, two, top = command[i], command[i:i + 2], stack[-1] if stack else ''
        if top == "'":
            if ch == "'":
                stack.pop()
            i += 1
        elif ch == chr(92) or ch == '`' and top != '`' and command[i + 1:i + 2] in (chr(10), chr(13)):  # an escape, or a PowerShell continuation
            i += 2
        elif top == 'A':
            if ch == "'":
                stack.pop()
            i += 1
        elif ch == top:
            stack.pop()
            i += 1
        elif two in OPENERS and not (top == '"' and two in ('<(', '>(', "$'")):
            stack.append(OPENERS[two])
            i += 2
        elif ch in ('"', '`') or ch == "'" and top != '"':
            stack.append(ch)
            i += 1
        elif ch == '(' and top != '"' and stack:
            stack.append(')')
            i += 1
        elif stack:
            i += 1
        elif ch in (';', chr(10)) or ch == '|' or ch == '&' and command[i - 1:i] not in ('>', '<') and command[i + 1:i + 2] != '>':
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
