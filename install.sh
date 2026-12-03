#!/bin/sh
# Legion bootstrap for macOS, Linux and WSL2. POSIX sh only.
# Order: git, mise, node 26 + python 3.14 (through mise), mise shims on PATH,
# check python 3.13+, Claude Code, then hand over to "python -m installer".
# Downloads are saved to a file and then run from it. Nothing is ever piped into a shell.
# Test-only env: LEGION_OS (Darwin or Linux), LEGION_FAKE_HOME, LEGION_DOWNLOAD_CMD.

MARK="# legion: mise shims"
ENDMARK="# legion: end mise shims"
DL=${LEGION_DOWNLOAD_CMD:-curl}
OS=${LEGION_OS:-$(uname -s)}
[ -n "$LEGION_FAKE_HOME" ] && HOME=$LEGION_FAKE_HOME && export HOME
TMPD=
DRY=
YES=
for a in "$@"; do
  case $a in
    --dry-run) DRY=1 ;;
    --yes|-y) YES=1 ;;
  esac
done
case $0 in */*) ROOT=${0%/*} ;; *) ROOT=. ;; esac

say() { printf '%s\n' "$*"; }
cleanup() { if [ -n "$TMPD" ] && [ -d "$TMPD" ]; then rm -rf "$TMPD"; fi; }
trap cleanup EXIT
trap 'cleanup; exit 1' INT TERM
die() { say "Problem: $*"; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }
run() {
  if [ -n "$DRY" ]; then say "would run: $*"; return 0; fi
  "$@"
}
# A fresh private folder from mktemp, never a predictable name that someone else could create first.
mk_tmp() { [ -n "$TMPD" ] || TMPD=$(umask 077; mktemp -d "${TMPDIR:-/tmp}/legion-install.XXXXXX") || die "cannot make a temp folder."; }

# fetch_run <url> <file name> <interpreter>: download to a file, then run that file.
fetch_run() {
  f=$TMPD/$2
  if [ -n "$DRY" ]; then
    say "would run: $DL -fsSL -o $f $1"
    say "would run: $3 $f"
    return 0
  fi
  mk_tmp
  if ! $DL -fsSL -o "$f" "$1"; then
    say "Could not download $1, so nothing was run."
    return 1
  fi
  "$3" "$f"
}

# py_ok <cmd> [minor]: prints nothing, succeeds when cmd is Python 3.<minor>+ (default 13).
py_ok() {
  v=$("$1" --version 2>&1) || return 1
  v=${v#Python }
  major=${v%%.*}
  rest=${v#*.}
  minor=${rest%%.*}
  case $major$minor in *[!0-9]*|'') return 1 ;; esac
  [ "$major" -eq 3 ] && [ "$minor" -ge "${2:-13}" ]
}

has_block() {
  [ -f "$1" ] || return 1
  while IFS= read -r l || [ -n "$l" ]; do
    if [ "$l" = "$MARK" ]; then return 0; fi
  done <"$1"
  return 1
}

# ---- 0. what is missing ----
SUDO=
if [ "$(id -u)" != 0 ] && have sudo; then SUDO=sudo; fi
PM=
if [ "$OS" = Darwin ]; then
  PM=brew
else
  for p in apt-get dnf pacman zypper; do
    if have "$p"; then PM=$p; break; fi
  done
fi
MISSING=
have git || MISSING="$MISSING git"
have mise || MISSING="$MISSING mise"
have claude || MISSING="$MISSING claude"

if [ -n "$MISSING" ] && [ -z "$DRY" ]; then
  if [ -z "$YES" ]; then
    if [ -t 0 ]; then
      say "I will install:$MISSING"
      printf 'Install these now? [y/N] '
      read -r ans
      case $ans in y|Y|yes|YES) ;; *) say "Nothing was installed."; exit 1 ;; esac
    else
      say "Missing:$MISSING. I cannot ask here, so nothing was installed."
      say "Run again in a terminal, or add --yes to allow the installs: sh install.sh --yes"
      exit 1
    fi
  fi
fi
if [ "$OS" = Darwin ]; then
  case $MISSING in *git*|*mise*) have brew || die "Homebrew is not installed. Install it from https://brew.sh, then run this again." ;; esac
elif [ -z "$PM" ]; then
  case $MISSING in *git*) die "no known package manager (apt-get, dnf, pacman, zypper) to install git." ;; esac
fi

# ---- 1. git ----
if ! have git; then
  say "I need Git because Legion and Claude Code use it to fetch plugins and track your work."
  case $PM in
    brew) run brew install git ;;
    apt-get) run $SUDO apt-get install -y git ;;
    dnf) run $SUDO dnf install -y git ;;
    pacman) run $SUDO pacman -S --noconfirm git ;;
    zypper) run $SUDO zypper install -y git ;;
  esac || die "git did not install. Install git yourself, then run this again."
  if [ -z "$DRY" ] && ! have git; then die "git is still not found. Open a new terminal and run this again."; fi
fi

# ---- 2. mise ----
if ! have mise; then
  say "I need mise because it installs the Node and Python versions Legion uses, without touching your system ones."
  if [ "$OS" = Darwin ]; then
    run brew install mise || die "mise did not install."
  elif have apt; then
    run $SUDO apt install -y extrepo && run $SUDO extrepo enable mise && run $SUDO apt update \
      && run $SUDO apt install -y mise || die "mise did not install through the package repository."
  elif have dnf; then
    run $SUDO dnf copr enable -y jdxcode/mise && run $SUDO dnf install -y mise \
      || die "mise did not install through dnf."
  else
    fetch_run https://mise.run mise-install.sh sh || die "mise was not installed. See https://mise.jdx.dev/installing-mise.html"
  fi
  PATH=$HOME/.local/bin:$PATH
  export PATH
  if [ -z "$DRY" ] && ! have mise; then die "mise is still not found. Open a new terminal and run this again."; fi
fi

# ---- 3. node 26 and python 3.14 ----
say "I need Node 26 and Python 3.14 because Legion's hooks and tools run on them; mise provides them."
run mise use -g node@26 python@3.14 || die "mise could not install Node 26 and Python 3.14."

# ---- 4. shims on PATH ----
case ${SHELL:-} in
  */zsh) PROFILE=$HOME/.zprofile ;;
  */bash) if [ -f "$HOME/.bash_profile" ]; then PROFILE=$HOME/.bash_profile; else PROFILE=$HOME/.profile; fi ;;
  *) PROFILE=$HOME/.profile ;;
esac
if has_block "$PROFILE"; then
  say "The mise shims are already on your PATH in $PROFILE."
elif [ -n "$DRY" ]; then
  say "would add the mise shims to $PROFILE"
else
  say "I need the mise shims on your PATH because Legion's hooks start in a shell that does not run mise."
  {
    printf '\n%s\n' "$MARK"
    # shellcheck disable=SC2016
    printf '%s\n' 'export PATH="$HOME/.local/share/mise/shims:$HOME/.local/bin:$PATH"'
    printf '%s\n' "$ENDMARK"
  } >>"$PROFILE" || die "cannot write $PROFILE."
fi

# ---- 5. a clean shell sees python 3.13 or newer ----
if [ -n "$DRY" ]; then
  say "would check that a clean shell resolves python3 to 3.13 or newer"
else
  mk_tmp
  inblk=
  while IFS= read -r l || [ -n "$l" ]; do
    if [ "$l" = "$MARK" ]; then inblk=1; fi
    if [ -n "$inblk" ]; then printf '%s\n' "$l"; fi
    if [ "$l" = "$ENDMARK" ]; then inblk=; fi
  done <"$PROFILE" >"$TMPD/block"
  got=$(env -i HOME="$HOME" PATH=/usr/local/bin:/usr/bin:/bin sh -c '. "$1" && python3 --version' sh "$TMPD/block" 2>&1)
  case $got in
    "Python 3."1[3-9]*|"Python 3."[2-9]*) say "Python 3.13 or newer is available to hooks." ;;
    *) die "a clean shell does not find Python 3.13 or newer (got: ${got:-nothing}). Make sure $HOME/.local/share/mise/shims is on your PATH, open a new terminal and run this again." ;;
  esac
fi

# ---- 6. Claude Code ----
if ! have claude; then
  say "I need Claude Code because it is the program Legion extends."
  if [ -n "$DRY" ]; then
    fetch_run https://claude.ai/install.sh claude-install.sh bash
    say "if that fails, would run: npm install -g @anthropic-ai/claude-code"
  elif ! fetch_run https://claude.ai/install.sh claude-install.sh bash; then
    say "The official installer did not work, so I am trying npm instead."
    run npm install -g @anthropic-ai/claude-code \
      || die "Claude Code did not install. See https://code.claude.com/docs/en/setup"
  fi
  PATH=$HOME/.local/bin:$PATH
  export PATH
  if [ -z "$DRY" ] && ! have claude; then
    say "Note: claude is not found yet. Open a new terminal after this finishes."
  fi
fi

# ---- 7. hand over to the Python installer ----
PY=
if have mise; then
  p=$(mise which python 2>/dev/null)
  if [ -n "$p" ] && py_ok "$p"; then PY=$p; fi
fi
if [ -z "$PY" ]; then
  for c in python3 python; do
    if have "$c" && py_ok "$c"; then PY=$c; break; fi
  done
fi
if [ -z "$PY" ]; then
  if [ -n "$DRY" ]; then say "would run: python -m installer $*"; exit 0; fi
  die "no Python 3.13 or newer found. Open a new terminal and run this again."
fi
cd -- "$ROOT" || die "cannot enter $ROOT."
cleanup
exec "$PY" -m installer "$@"
