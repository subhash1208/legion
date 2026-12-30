#!/bin/sh
# Solis bootstrap for macOS, Linux and WSL2. POSIX sh only.
# Order: Homebrew (Mac only, when git or mise needs it), git, mise, node 26 + python 3.14 (through mise),
# mise shims on PATH, check python 3.9+, Claude Code, then hand over to "python -m installer".
# Downloads are saved to a file and then run from it. Nothing is ever piped into a shell.
# Test-only env: SOLIS_OS (Darwin or Linux), SOLIS_FAKE_HOME, SOLIS_DOWNLOAD_CMD,
# SOLIS_BREW_DIRS (folders to look for brew in), SOLIS_APPLE_GIT and SOLIS_APPLE_PYTHON (the Mac's placeholder paths).

MARK="# solis: mise shims"
ENDMARK="# solis: end mise shims"
OLD_MARK="# legion: mise shims"
DL=${SOLIS_DOWNLOAD_CMD:-curl}
OS=${SOLIS_OS:-$(uname -s)}
BREW_DIRS=${SOLIS_BREW_DIRS:-/opt/homebrew/bin /usr/local/bin}
APPLE_GIT=${SOLIS_APPLE_GIT:-/usr/bin/git}
APPLE_PYTHON=${SOLIS_APPLE_PYTHON:-/usr/bin/python3}
START_PATH=$PATH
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
  [ -n "$DRY" ] || mk_tmp
  f=$TMPD/$2
  if [ -n "$DRY" ]; then
    say "would run: $DL -fsSL -o $f $1"
    say "would run: $3 $f"
    return 0
  fi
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

# brew_path: puts the folder of Homebrew's brew first on PATH for this run, without asking.
brew_path() {
  b=$(command -v brew 2>/dev/null)
  if [ -z "$b" ]; then
    for d in $BREW_DIRS; do if [ -x "$d/brew" ]; then b=$d/brew; break; fi; done
  fi
  [ -n "$b" ] || return 0
  PATH=${b%/*}:$PATH
  export PATH
}

# Apple's command line tools are there only when their git runs: xcode-select -p can succeed alone.
apple_tools() { d=$(xcode-select -p 2>/dev/null) && [ -n "$d" ] && [ -x "$d/usr/bin/git" ]; }

# Apple's python3 is a stub that opens a pop-up when the command line tools are missing: never start it then.
apple_python() { [ "$OS" = Darwin ] && [ "$(command -v "$1")" = "$APPLE_PYTHON" ] && ! apple_tools; }

# Homebrew's installer reads uname -m, so it aborts under Rosetta (uname says x86_64 on Apple Silicon).
check_mac() {
  [ "$(uname -m)" = arm64 ] && return 0
  if [ "$(sysctl -n hw.optional.arm64 2>/dev/null)" = 1 ]; then
    die 'This terminal runs in Intel mode (Rosetta), and Homebrew needs a normal one. Quit Terminal. In Finder, select Terminal, press Command+I, turn off "Open using Rosetta", open Terminal and run this again.'
  fi
  w=
  case $MISSING in *git*) w="Git with xcode-select --install" ;; esac
  case $MISSING in *mise*) w="${w:+$w and }mise from https://mise.jdx.dev/installing-mise.html" ;; esac
  die "Homebrew's installer no longer works on Intel Macs. Install $w, then open a new terminal and run this again."
}

# On a Mac, /usr/bin/git is only a placeholder until Apple's command line tools are installed.
git_ok() {
  have git || return 1
  [ "$OS" = Darwin ] && [ "$(command -v git)" = "$APPLE_GIT" ] || return 0
  apple_tools
}

# libatomic.so.1: Node 26 loads it, and a bare Debian or Ubuntu lacks it. ldconfig may sit in /sbin, off a normal user's PATH.
has_libatomic() {
  l=$(ldconfig -p 2>/dev/null || /sbin/ldconfig -p 2>/dev/null)
  case $l in *libatomic.so.1*) return 0 ;; esac
  return 1
}

# A bare Debian or Ubuntu has empty package lists: apt refreshes once per run, before the first install.
pkg_refresh() {
  [ "$PM" = apt-get ] && [ -z "$REFRESHED" ] || return 0
  REFRESHED=1
  # one broken extra source fails the refresh, but the packages below may still install
  # shellcheck disable=SC2086
  run $SUDO apt-get update || say "The package list was not fully refreshed. I am going on with what is there."
}

# pkg_install <package...>: the system package manager. Pacman is left alone: a refresh without an upgrade is unsafe there.
# shellcheck disable=SC2086
pkg_install() {
  pkg_refresh
  case $PM in
    apt-get) run $SUDO apt-get install -y "$@" ;;
    dnf) run $SUDO dnf install -y "$@" ;;
    pacman) run $SUDO pacman -S --noconfirm "$@" ;;
    zypper) run $SUDO zypper install -y "$@" ;;
  esac
}

brew_explain() {
  wait=
  [ -t 0 ] && wait="Homebrew waits for you to press Return. "
  say "Homebrew is a tool for installing programs on a Mac. Solis uses it to install Git and mise."
  say "Solis downloads Homebrew's own installer and runs it. Homebrew needs an administrator account on this Mac. It may ask for the password: type it to Homebrew, Solis never sees it."
  say "${wait}It also installs Apple's command line tools, which can take several minutes, and a pop-up may appear."
  say "Homebrew sends anonymous usage numbers. Details: https://docs.brew.sh/Analytics"
}

brew_no() {
  say "To install Homebrew yourself, paste this into Terminal, then run this again:"
  say '  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"'
  say "More at https://brew.sh"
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
      if have "$c" && ! apple_python "$c" && py_ok "$c"; then PY=$c; break; fi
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

# sudo from a normal account would install into root's home, and Claude's installer refuses that.
if [ "$(id -u)" = 0 ] && [ -n "$SUDO_USER" ] && [ "$SUDO_USER" != root ]; then
  die "Run this from your normal account, without sudo. Solis asks for your password itself when it needs it."
fi

# ---- 0. what is missing ----
PATH=$HOME/.local/bin:$PATH  # mise's and Claude's own installers put files here; the folder may not be on PATH yet
export PATH
SUDO=
if [ "$(id -u)" != 0 ] && have sudo; then SUDO=sudo; fi
PM=
if [ "$OS" = Darwin ]; then
  PM=brew
  brew_path
else
  for p in apt-get dnf pacman zypper; do
    if have "$p"; then PM=$p; break; fi
  done
fi
REFRESHED=
MISSING=
git_ok || MISSING="$MISSING git"
have mise || MISSING="$MISSING mise"
have claude || MISSING="$MISSING claude"
if [ "$OS" != Darwin ]; then  # a bare Linux may lack curl (the installers need it) and libatomic (Node 26 needs it)
  if ! have "$DL" && { ! have claude || { ! have mise && ! have apt && ! have dnf; }; }; then MISSING="$MISSING curl"; fi
  if [ -n "$PM" ] && [ "$PM" != pacman ] && ! mise_ready && ! has_libatomic; then MISSING="$MISSING libatomic"; fi
fi
BREW=
if [ "$OS" = Darwin ] && ! have brew; then
  case $MISSING in *git*|*mise*) BREW=1 ;; esac
fi
if [ -n "$BREW" ]; then
  check_mac
  [ "$(id -u)" != 0 ] || die "Homebrew will not install when run as administrator. Run this again without sudo."
fi

if [ -z "$PM" ]; then
  by_hand=
  for w in git curl; do case $MISSING in *"$w"*) by_hand="$by_hand $w" ;; esac; done
  [ -z "$by_hand" ] || die "no known package manager (apt-get, dnf, pacman, zypper). Install these by hand, then run this again:$by_hand"
fi

if [ -n "$MISSING" ] && [ -z "$DRY" ]; then
  if [ -z "$YES" ]; then
    if [ -t 0 ]; then
      say "I will install:$MISSING${BREW:+ Homebrew}"
      if [ -n "$BREW" ]; then
        brew_explain
        printf 'Install Homebrew too? [y/N] '
      else
        if [ "$PM" = apt-get ] && [ "$MISSING" != " claude" ]; then  # Claude alone does not come through apt
          say "apt installs the system packages, with the small helpers they need. It may ask for your password."
        fi
        printf 'Install these now? [y/N] '
      fi
      read -r ans
      case $ans in y|Y|yes|YES) ;; *) say "Nothing was installed."; [ -z "$BREW" ] || brew_no; exit 1 ;; esac
    else
      say "Missing:$MISSING${BREW:+ Homebrew}. I cannot ask here, so nothing was installed."
      if [ -n "$BREW" ]; then
        say "Homebrew needs your password, so run this again in a Terminal window."
      else
        say "Run again in a terminal, or add --yes to allow the installs: sh install.sh --yes"
      fi
      exit 1
    fi
  fi
fi

say "Getting ready"
say "  Solis needs Node 26 and Python 3.14. A small tool called mise installs them, and its folder goes on your PATH so Solis's safety checks can find them."

# ---- 0b. Homebrew (Mac only, when git or mise needs it) ----
if [ -n "$BREW" ]; then
  [ -z "$YES" ] || [ -n "$DRY" ] || brew_explain  # with --yes there was no question, so the explanation comes here
  say "I need Homebrew because it installs Git and mise on this Mac."
  fetch_run https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh brew-install.sh /bin/bash \
    || die "Homebrew was not installed (stopped or failed). Install it from https://brew.sh, then run this again."
  if [ -z "$DRY" ]; then
    brew_path
    have brew || die "Homebrew is still not found. Install it from https://brew.sh, then run this again."
    say "You can skip Homebrew's 'Next steps' above. Open a new terminal before you use brew yourself."
  fi
  [ -n "$DRY" ] || set -- "$@" --installed "homebrew=script"
fi

# ---- 0c. curl and libatomic (Linux only, when needed) ----
PKGS=
case $MISSING in *curl*) if [ "$PM" = apt-get ]; then PKGS="curl ca-certificates"; else PKGS=curl; fi ;; esac
case $MISSING in *libatomic*) case $PM in apt-get|zypper) PKGS="$PKGS libatomic1" ;; dnf) PKGS="$PKGS libatomic" ;; esac ;; esac
if [ -n "$PKGS" ]; then
  case $MISSING in *curl*) say "I need curl to download the installers." ;; esac
  case $MISSING in *libatomic*) say "I need libatomic because Node 26 loads it on this Linux." ;; esac
  # shellcheck disable=SC2086
  pkg_install $PKGS || die "the system packages did not install ($PKGS). Install them by hand, or ask the person who manages this computer, then run this again."
  case $MISSING in *curl*) [ -n "$DRY" ] || have "$DL" || die "curl is still not found. Open a new terminal and run this again." ;; esac
fi

# ---- 1. git ----
if ! git_ok; then
  say "I need Git because Solis and Claude Code use it to fetch plugins and track your work."
  case $PM in
    brew) if [ -n "$DRY" ]; then say "would run: brew install git${BREW:+, if git is still missing}"; else brew install git && brew_path; fi ;;
    *) pkg_install git ;;
  esac || die "git did not install. Install git yourself, or ask the person who manages this computer, then run this again."
  if [ -z "$DRY" ] && ! git_ok; then die "git is still not found. Open a new terminal and run this again."; fi
  [ -n "$DRY" ] || set -- "$@" --installed "git=$PM"
fi

# ---- 2. mise ----
if ! have mise; then
  say "I need mise because it installs the Node and Python versions Solis uses, without touching your system ones."
  if [ "$OS" = Darwin ]; then
    run brew install mise || die "mise did not install through Homebrew. Install it from https://mise.jdx.dev/installing-mise.html, then run this again."
    HOW_MISE=brew
  elif have apt; then
    pkg_refresh
    # as in pkg_refresh, a failed update alone does not stop: without mise in the list the install below fails and says so
    run $SUDO apt install -y extrepo && run $SUDO extrepo enable mise && { run $SUDO apt update || :; } \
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
# Apple's git is only a placeholder here, so the block puts Homebrew's git folder first.
GIT_DIR=
if [ "$OS" = Darwin ] && [ -z "$DRY" ] && ! apple_tools; then
  g=$(command -v git)
  b=$(command -v brew)
  [ "${g%/*}" = "${b%/*}" ] && GIT_DIR=${g%/*}
fi
ADDED=
if ! has_block "$PROFILE"; then
  if [ -n "$DRY" ]; then
    say "would add the mise shims to $PROFILE"
  else
    {
      printf '\n%s\n' "$MARK"
      # shellcheck disable=SC2016
      printf '%s\n' "export PATH=\"\$HOME/.local/share/mise/shims:\$HOME/.local/bin:${GIT_DIR:+$GIT_DIR:}"'$PATH"'
      printf '%s\n' "$ENDMARK"
    } >>"$PROFILE" || die "cannot write $PROFILE."
    ADDED=1
    set -- "$@" --profile-added "$PROFILE"
  fi
fi
if [ -n "$GIT_DIR" ] && has_block "$PROFILE" && ! grep -F -q "$GIT_DIR:\$PATH" "$PROFILE"; then
  say "Your Solis lines in $PROFILE are from an older install and lack Homebrew's folder. Add this line there by hand, above the Solis lines: export PATH=\"$GIT_DIR:\$PATH\""
fi

PATH=$HOME/.local/share/mise/shims:$HOME/.local/bin:$PATH  # same order as the profile: mise's Python wins over Homebrew's
export PATH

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
      *:*/fish) ;;  # fish reads no profile: the fish line at the end says what to run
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

# fish reads no profile, so the lines Solis adds do nothing there: say what to run, until the folders are on its PATH.
case ${SHELL:-} in
  */fish)
    case ":$START_PATH:" in
      *":$HOME/.local/share/mise/shims:"*) ;;
      *)
        say "Fish does not read the lines Solis adds. Run this once: fish_add_path ~/.local/share/mise/shims ~/.local/bin${GIT_DIR:+ $GIT_DIR}" ;;
    esac ;;
esac

handover "$@"
