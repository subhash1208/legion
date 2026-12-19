#!/bin/sh
# Runs hooks/<name>.py with the Python the installer pinned in $LEGION_HOME/python, else the first working Python 3.9+. A guard blocks (exit 2) when none works,
# because a hook that cannot start would otherwise let every call through, except a read-only tool whose input names no
# secret-looking path. session-rules tells the user once; the other context hooks stay silent.
name=$1
case "$name" in
  safety-guard|secret-path-guard|settings-guard|research-write-guard|run-guard) guard=1 ;;
  session-rules|memory-guard|validate-memory|user-words|run-stop|run-limit|ask-box) guard=0 ;;
  *) echo "[legion] BLOCKED: unknown hook '$name'" >&2; exit 2 ;;
esac
dir=${0%/*}
[ "$dir" = "$0" ] && dir=${0%\\*}  # a Windows path with backslashes
script="$dir/$name.py"
probe='import sys; sys.exit(sys.version_info < (3, 9))'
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
msg="[legion] Legion's safety checks need Python 3.9 or newer, so this action is blocked. Run the Legion installer (one command, see the README), or turn Legion off with: claude plugin disable legion"
if [ "$name" = session-rules ]; then
  printf '{"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":"%s"}}\n' "${msg#\[legion\] }"
  exit 0
fi
if [ "$guard" = 1 ]; then
  # No Python: only a read-only tool may pass, and only when its raw input names nothing secret-looking. When in doubt, block.
  input=$(cat)
  # The key must occur exactly once: a second one (nested in the input) could make this and Claude Code read different tools.
  tool=
  if [ "$(printf '%s' "$input" | grep -o '"tool_name"' | wc -l | tr -d ' ')" = 1 ]; then
    tool=$(printf '%s' "$input" | sed -n 's/.*"tool_name"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)
  fi
  case $tool in
    Read|Glob|LS)  # not Grep: a search over a folder prints the contents of secret files such as .env
      # shortcut: substring match on the whole input (so ".environment" or a pattern like ".*" blocks too); the Python guards are exact.
      low=$(printf '%s' "$input" | tr 'A-Z' 'a-z')
      if ! printf '%s' "$low" | grep -Eq '\.env|id_(rsa|ed25519|ecdsa|dsa)|\.(pem|key|crt|cer|der|p12|pfx|jks|keystore|netrc|npmrc|pypirc|pgpass)|netrc|certs|credential|secret|hosts\.ya?ml|\.config|\.tfstate|\.gnupg|\.htpasswd|\.p8|service[-_]account|\.git[/\\]+config|\.aws|\.ssh|\.kube|\.docker|\.azure|gcloud|\.claude\.json|\.git-|api[-_.]?key|token|[\]u|\.[env?*]*[*?[]'; then
        exit 0
      fi ;;
  esac
  echo "$msg" >&2
  exit 2
fi
exit 0
