#!/bin/sh
# Runs hooks/<name>.py with the Python the installer pinned in $LEGION_HOME/python, else the first working Python 3.13+. A guard blocks (exit 2) when none works,
# because a hook that cannot start would otherwise let every call through; context hooks stay silent.
name=$1
case "$name" in
  safety-guard|secret-path-guard|settings-guard|research-write-guard|run-guard) guard=1 ;;
  session-rules|memory-guard|validate-memory|user-words|run-stop|run-limit) guard=0 ;;
  *) echo "[legion] BLOCKED: unknown hook '$name'" >&2; exit 2 ;;
esac
dir=${0%/*}
[ "$dir" = "$0" ] && dir=${0%\\*}  # a Windows path with backslashes
script="$dir/$name.py"
probe='import sys; sys.exit(sys.version_info < (3, 13))'
# The pin names the Python the installer installed, because Windows searches the system Path before the user's
# and an older Python can come first. Only an absolute path counts: a relative one would run whatever sits in cwd.
pin=
{ IFS= read -r pin || [ -n "$pin" ]; } 2>/dev/null <"${LEGION_HOME:-$HOME/.legion}/python"
pin=${pin%"$(printf '\r')"}
case $pin in
  /*|[A-Za-z]:/*)
    if [ -x "$pin" ] && "$pin" -c "$probe" </dev/null >/dev/null 2>&1; then exec "$pin" -B "$script"; fi ;;
esac
# shortcut: probes the interpreter on every call (~50 ms); cache the choice if hooks feel slow.
for py in python3 python py; do
  if command -v "$py" >/dev/null 2>&1 && "$py" -c "$probe" </dev/null >/dev/null 2>&1; then
    exec "$py" -B "$script"
  fi
done
if [ "$guard" = 1 ]; then
  echo "[legion] BLOCKED: no working Python 3.13+ was found, so the $name safety check cannot run. Install Python 3 (the Legion installer does this)." >&2
  exit 2
fi
exit 0
