#!/bin/sh
# Runs hooks/<name>.py with the first working Python 3.10+. A guard blocks (exit 2) when none works,
# because a hook that cannot start would otherwise let every call through; context hooks stay silent.
name=$1
case "$name" in
  safety-guard|secret-path-guard|settings-guard|research-write-guard) guard=1 ;;
  session-rules|memory-guard|validate-memory) guard=0 ;;
  *) echo "[legion] BLOCKED: unknown hook '$name'" >&2; exit 2 ;;
esac
dir=${0%/*}
[ "$dir" = "$0" ] && dir=${0%\\*}  # a Windows path with backslashes
script="$dir/$name.py"
# shortcut: probes the interpreter on every call (~50 ms); cache the choice if hooks feel slow.
for py in python3 python py; do
  if command -v "$py" >/dev/null 2>&1 &&
     "$py" -c 'import sys; sys.exit(sys.version_info < (3, 10))' </dev/null >/dev/null 2>&1; then
    exec "$py" -B "$script"
  fi
done
if [ "$guard" = 1 ]; then
  echo "[legion] BLOCKED: no working Python 3.10+ was found, so the $name safety check cannot run. Install Python 3 (the Legion installer does this)." >&2
  exit 2
fi
exit 0
