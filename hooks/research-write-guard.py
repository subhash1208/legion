"""PreToolUse: the researcher may only write markdown files under docs/research/, and may not use a shell.

Other callers are not limited. The researcher agent has no shell tools; any shell call from it is blocked here
too, so a shell added back later cannot write around the path check. Any error blocks the researcher.
"""
import json, os, sys
from pathlib import Path

SHELLS = ('Bash', 'PowerShell', 'Monitor')


def is_researcher(agent_type):
    return isinstance(agent_type, str) and (agent_type in ('researcher', 'solis-researcher', 'legion-researcher')
                                            or agent_type.endswith(':researcher'))


def allowed(path, project):
    root = os.path.normcase(os.path.realpath(Path(project) / 'docs/research'))
    target = os.path.normcase(os.path.realpath(Path(project) / path))
    return target.startswith(root + os.sep) and target.lower().endswith('.md')


def main():
    try:
        data = json.loads(sys.stdin.buffer.read().decode('utf-8'))
        if not is_researcher(data.get('agent_type')):
            sys.exit(0)
        project = os.environ.get('CLAUDE_PROJECT_DIR') or data['cwd']
        tool, args = data['tool_name'], data['tool_input']
        if tool in SHELLS:
            print('The researcher has no shell. Use Read, Grep, the web and docs tools.', file=sys.stderr)
            sys.exit(2)
        ok, reason = allowed(args['file_path'], project), ''
    except Exception as exc:
        ok, reason = False, f' Could not check this call ({type(exc).__name__}: {exc}).'
    if not ok:
        print('The researcher may only write .md files under docs/research/.' + reason, file=sys.stderr)
        sys.exit(2)


if __name__ == '__main__':
    main()
