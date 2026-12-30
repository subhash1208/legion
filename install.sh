#!/bin/sh
# Solis bootstrap for macOS, Linux and WSL2. POSIX sh only.
# Order: git, mise, node 26 + python 3.14 (through mise), mise shims on PATH,
# check python 3.9+, Claude Code, then hand over to "python -m installer".
# Downloads are saved to a file and then run from it. Nothing is ever piped into a shell.
# Test-only env: SOLIS_OS (Darwin or Linux), SOLIS_FAKE_HOME, SOLIS_DOWNLOAD_CMD.

MARK="# solis: mise shims"
ENDMARK="# solis: end mise shims"
OLD_MARK="# legion: mise shims"
DL=${SOLIS_DOWNLOAD_CMD:-curl}
OS=${SOLIS_OS:-$(uname -s)}
[ -n "$SOLIS_FAKE_HOME" ] && HOME=$SOLIS_FAKE_HOME && export HOME
TMPD=
DRY=
YES=
CLOUD=
for a in "$@"; do
  case $a in
    --dry-run) DRY=1 ;;
    --yes|-y) YES=1 ;;
    --cloud) CLOUD=1 ;;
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
mk_tmp() { [ -n "$TMPD" ] || TMPD=$(umask 077; mktemp -d "${TMPDIR:-/tmp}/solis-install.XXXXXX") || die "cannot make a temp folder."; }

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

# py_ok <cmd> [minor]: prints nothing, succeeds when cmd is Python 3.<minor>+ (default 9).
py_ok() {
  v=$("$1" --version 2>&1) || return 1
  v=${v#Python }
  major=${v%%.*}
  rest=${v#*.}
  minor=${rest%%.*}
  case $major$minor in *[!0-9]*|'') return 1 ;; esac
  [ "$major" -eq 3 ] && [ "$minor" -ge "${2:-9}" ]
}

has_block() {
  [ -f "$1" ] || return 1
  while IFS= read -r l || [ -n "$l" ]; do
    if [ "$l" = "$MARK" ] || [ "$l" = "$OLD_MARK" ]; then return 0; fi  # a block from Legion 0.8 counts: never add a second one
  done <"$1"
  return 1
}

# mise_ready: succeeds when mise already gives Node 26 and Python 3.14 outside any project folder.
mise_ready() {
  n=$(mise -C "$HOME" current node 2>/dev/null) || return 1
  p=$(mise -C "$HOME" current python 2>/dev/null) || return 1
  case $n in 26.*) ;; *) return 1 ;; esac
  case $p in 3.14.*) ;; *) return 1 ;; esac
}

# ---- hand over to the Python installer ----
handover() {
  PY=
  if [ -z "$CLOUD" ] && have mise; then
    p=$(mise which python 2>/dev/null)
    if [ -n "$p" ] && py_ok "$p"; then PY=$p; fi
  fi
  if [ -z "$PY" ]; then
    for c in python3 python; do
      if have "$c" && py_ok "$c"; then PY=$c; break; fi
    done
  fi
  if [ -n "$DRY" ]; then say "would run: python -m installer $*"; fi
  if [ -z "$PY" ]; then
    if [ -n "$DRY" ]; then exit 0; fi
    die "no Python 3.9 or newer found. Open a new terminal and run this again."
  fi
  cd -- "$ROOT" || die "cannot enter $ROOT."
  cleanup
  exec "$PY" -m installer "$@"
}

# --cloud: Claude Code on the web already has git, Python and Claude; install nothing, hand over.
if [ -n "$CLOUD" ]; then handover "$@"; fi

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

say "Getting ready"
say "  Solis needs Node 26 and Python 3.14. A small tool called mise installs them, and its folder goes on your PATH so Solis's safety checks can find them."

# ---- 1. git ----
if ! have git; then
  say "I need Git because Solis and Claude Code use it to fetch plugins and track your work."
  case $PM in
    brew) run brew install git ;;
    apt-get) run $SUDO apt-get install -y git ;;
    dnf) run $SUDO dnf install -y git ;;
    pacman) run $SUDO pacman -S --noconfirm git ;;
    zypper) run $SUDO zypper install -y git ;;
  esac || die "git did not install. Install git yourself, then run this again."
  if [ -z "$DRY" ] && ! have git; then die "git is still not found. Open a new terminal and run this again."; fi
  [ -n "$DRY" ] || set -- "$@" --installed "git=$PM"
fi

# ---- 2. mise ----
if ! have mise; then
  say "I need mise because it installs the Node and Python versions Solis uses, without touching your system ones."
  if [ "$OS" = Darwin ]; then
    run brew install mise || die "mise did not install."
    HOW_MISE=brew
  elif have apt; then
    run $SUDO apt install -y extrepo && run $SUDO extrepo enable mise && run $SUDO apt update \
      && run $SUDO apt install -y mise || die "mise did not install through the package repository."
    HOW_MISE=apt
  elif have dnf; then
    run $SUDO dnf copr enable -y jdxcode/mise && run $SUDO dnf install -y mise \
      || die "mise did not install through dnf."
    HOW_MISE=dnf
  else
    fetch_run https://mise.run mise-install.sh sh || die "mise was not installed. See https://mise.jdx.dev/installing-mise.html"
    HOW_MISE=script
  fi
  PATH=$HOME/.local/bin:$PATH
  export PATH
  if [ -z "$DRY" ] && ! have mise; then die "mise is still not found. Open a new terminal and run this again."; fi
  [ -n "$DRY" ] || set -- "$@" --installed "mise=$HOW_MISE"
fi

# ---- 3. node 26 and python 3.14 ----
TOOLS=
if ! mise_ready; then
  if [ -z "$DRY" ]; then say "Installing Node 26 and Python 3.14 with mise..."; fi
  run mise use -g node@26 python@3.14 || die "mise could not install Node 26 and Python 3.14."
  TOOLS=1
  [ -n "$DRY" ] || set -- "$@" --installed mise_tools=yes
fi

# ---- 4. shims on PATH ----
case ${SHELL:-} in
  */zsh) PROFILE=$HOME/.zprofile ;;
  */bash) if [ -f "$HOME/.bash_profile" ]; then PROFILE=$HOME/.bash_profile; else PROFILE=$HOME/.profile; fi ;;
  *) PROFILE=$HOME/.profile ;;
esac
ADDED=
if ! has_block "$PROFILE"; then
  if [ -n "$DRY" ]; then
    say "would add the mise shims to $PROFILE"
  else
    {
      printf '\n%s\n' "$MARK"
      # shellcheck disable=SC2016
      printf '%s\n' 'export PATH="$HOME/.local/share/mise/shims:$HOME/.local/bin:$PATH"'
      printf '%s\n' "$ENDMARK"
    } >>"$PROFILE" || die "cannot write $PROFILE."
    ADDED=1
    set -- "$@" --profile-added "$PROFILE"
  fi
fi

# ---- 5. (no clean-shell Python check: hooks use the Python the installer pins in Solis's folder) ----

# ---- 6. Claude Code ----
if ! have claude; then
  say "I need Claude Code because it is the program Solis extends."
  say "Downloading and installing Claude Code. This can take a few minutes, and nothing may show until it is done."
  if [ -n "$DRY" ]; then
    fetch_run https://claude.ai/install.sh claude-install.sh bash
    say "if that fails, would run: npm install -g @anthropic-ai/claude-code"
  elif fetch_run https://claude.ai/install.sh claude-install.sh bash; then
    case "$OS:${SHELL:-}" in
      Darwin:*/zsh|Darwin:*/bash) say "If the text above asks you to change your PATH yourself, skip that: Solis does it for you." ;;
      *:*/fish) ;;  # fish does not read the profile, so Claude's own PATH advice above is the one to follow
      *) say "If claude is not found in a new terminal, log out and in again once." ;;
    esac
    HOW_CLAUDE=script
  else
    say "The official installer did not work, so I am trying npm instead."
    run npm install -g @anthropic-ai/claude-code \
      || die "Claude Code did not install. See https://code.claude.com/docs/en/setup"
    HOW_CLAUDE=npm
  fi
  PATH=$HOME/.local/bin:$PATH
  export PATH
  if [ -z "$DRY" ] && ! have claude; then
    say "Note: claude is not found yet. Open a new terminal after this finishes."
  fi
  [ -n "$DRY" ] || set -- "$@" --installed "claude=$HOW_CLAUDE"
fi

if [ -z "$DRY" ]; then
  if [ -z "$MISSING" ] && [ -z "$TOOLS" ] && [ -z "$ADDED" ]; then
    say "Checked. Node 26 and Python 3.14 are ready, and the mise shims are on your PATH."
  else
    msg="Done."
    if [ -n "$MISSING" ]; then msg="$msg Installed the missing tools."; fi
    if [ -n "$TOOLS" ]; then msg="$msg Installed Node 26 and Python 3.14."; fi
    if [ -n "$ADDED" ]; then msg="$msg Added the mise shims to $PROFILE."; fi
    say "$msg"
  fi
fi

handover "$@"
