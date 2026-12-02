"""PreToolUse: the researcher may only write markdown files under docs/research/. Other callers are not limited.

File tools are checked by their file_path. Shell calls are checked by the targets of their write forms:
redirects (>, >>, &>, >|, 2>, *>), tee / Tee-Object, Set-Content, Add-Content, Out-File, cp, mv, Copy-Item,
Move-Item and Python open(..., 'w'). A shell call with no write form is allowed. Any error blocks the researcher.
"""
import json, os, re, shlex, sys
from pathlib import Path

# shortcut: only the write forms above are caught (not rm, sed -i, touch, New-Item, scripts, ...),
# and a `cd` inside the command is not followed; widen this list if the researcher starts using others.
WRITERS = {'tee': 'all', 'tee-object': 'all', 'set-content': 'first', 'add-content': 'first', 'out-file': 'first',
           'cp': 'last', 'mv': 'last', 'copy-item': 'last', 'move-item': 'last'}
SWITCHES = {'force', 'nonewline', 'append', 'noclobber', 'passthru', 'whatif', 'confirm', 'asbytestream',
            'verbose', 'debug'}
NULL_TARGETS = {'/dev/null', '$null', 'nul'}
OPEN = re.compile(r'''\bopen\(\s*(?:(['"])(.*?)\1\s*(?:,\s*(?:mode\s*=\s*)?(['"])(.*?)\3)?)?''')


def is_researcher(agent_type):
    return isinstance(agent_type, str) and (agent_type == 'researcher' or agent_type.endswith(':researcher'))


def allowed(path, project):
    root = os.path.normcase(os.path.realpath(Path(project) / 'docs/research'))
    target = os.path.normcase(os.path.realpath(Path(project) / path))
    return target.startswith(root + os.sep) and target.lower().endswith('.md')


def is_target_key(kind, key):
    if kind == 'last':
        return key in ('t', 'target-directory') or (len(key) > 1 and 'destination'.startswith(key))
    return bool(key) and (key in ('lp', 'pspath') or any(n.startswith(key) for n in ('path', 'literalpath', 'filepath')))


def command_targets(words):
    kind = WRITERS.get(words[0].rsplit('/', 1)[-1].lower().removesuffix('.exe'))
    if not kind:
        return []
    named, positional, args = [], [], iter(words[1:])
    for word in args:
        if len(word) < 2 or word[0] != '-':
            positional.append(word)
            continue
        key, sep, value = re.match(r'-+([^:=]*)([:=]?)(.*)', word).groups()
        key = key.lower()
        if is_target_key(kind, key):
            named.append(value if sep else next(args, ''))
        elif kind == 'first' and not sep and key not in SWITCHES:
            next(args, None)  # a PowerShell parameter value such as -Value x
    if kind == 'all':
        return named + positional
    return named or (positional[:1] if kind == 'first' else positional[-1:])


def write_targets(command, powershell):
    if powershell:
        command = command.replace('\\', '/')  # a path separator in PowerShell, not an escape
    targets = []
    for m in OPEN.finditer(command):
        if m.group(1) is None:
            raise ValueError('open( with a path that is not a plain string')
        if set(m.group(4) or '') & set('wax+'):
            targets.append(m.group(2))
    lexer = shlex.shlex(re.sub(r'[\r\n]+', ' ; ', command), posix=True, punctuation_chars=True)
    lexer.whitespace_split, lexer.commenters = True, ''
    tokens, words, i = list(lexer), [], 0
    while i < len(tokens):
        tok, i = tokens[i], i + 1
        if not set(tok) <= set('();<>|&'):
            words.append(tok)
        elif '>' in tok:
            if words and (words[-1].isdigit() or words[-1] == '*'):
                words.pop()  # the stream number of 2> or *>
            target, i = tokens[i], i + 1
            if not (tok.endswith('&') and (target.isdigit() or target == '-')) and target.lower() not in NULL_TARGETS:
                targets.append(target)
        elif '<' in tok:
            i += 1
        else:
            targets += command_targets(words) if words else []
            words = []
    return targets + (command_targets(words) if words else [])


def main():
    try:
        data = json.loads(sys.stdin.buffer.read().decode('utf-8'))
        if not is_researcher(data.get('agent_type')):
            sys.exit(0)
        project = os.environ.get('CLAUDE_PROJECT_DIR') or data['cwd']
        tool, args = data['tool_name'], data['tool_input']
        if tool in ('Bash', 'PowerShell'):
            cwd = data.get('cwd') or project
            ok = all(allowed(os.path.join(cwd, t), project) for t in write_targets(args['command'], tool == 'PowerShell'))
        else:
            ok = allowed(args['file_path'], project)
        reason = ''
    except Exception as exc:
        ok, reason = False, f' Could not check this call ({type(exc).__name__}: {exc}).'
    if not ok:
        print('The researcher may only write .md files under docs/research/.' + reason, file=sys.stderr)
        sys.exit(2)


if __name__ == '__main__':
    main()
