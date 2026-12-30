"""Fakes for install.sh's Homebrew cases: stub commands on a temp PATH, a fake Homebrew installer, a temp home.
Not a test module. Nothing here touches the real home, PATH or network."""
import os, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "install.sh"
SH = shutil.which("sh")
BREW_URL = "https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh"
GENERIC = '#!/bin/sh\necho "{n} $*" >> "$STUB_LOG"\n'
PYTHON = '#!/bin/sh\ncase $1 in --version) echo "Python 3.13.1"; exit 0;; esac\necho "python3 $*" >> "$STUB_LOG"\n'
# mise: `which python` answers from STUB_MISE_PY (empty: mise has no Python); other calls are logged.
MISE = ('#!/bin/sh\nif [ "$1" = which ]; then [ -n "$STUB_MISE_PY" ] || exit 1; echo "$STUB_MISE_PY"; exit 0; fi\n'
        'case $* in *current*) exit 1;; esac\necho "mise $*" >> "$STUB_LOG"\nexit 0\n')
UNAME = '#!/bin/sh\ncase $1 in -m) echo "${STUB_ARCH:-arm64}" ;; *) echo Darwin ;; esac\n'
SYSCTL = '#!/bin/sh\n[ -n "$STUB_ARM64" ] || exit 1\necho "$STUB_ARM64"\n'
ID = '#!/bin/sh\necho "${STUB_UID:-501}"\n'
# ldconfig reports libatomic only while STUB_LIBATOMIC exists: a normal Linux has it, a bare Debian does not.
LDCONFIG = ('#!/bin/sh\nif [ -f "$STUB_LIBATOMIC" ]; then echo "libatomic.so.1 (libc6,x86-64) => /usr/lib/libatomic.so.1"; fi\nexit 0\n')
# xcode-select -p names the folder of Apple's tools only when that folder holds usr/bin/git, as on a real Mac.
XCODE = ('#!/bin/sh\ncase $1 in -p) if [ -f "$STUB_CLT/usr/bin/git" ]; then echo "$STUB_CLT"; else exit 2; fi ;;\n'
         '*) echo "xcode-select $*" >> "$STUB_LOG" ;; esac\n')
CURL = ('#!/bin/sh\necho "curl $*" >> "$STUB_LOG"\ncase ",$STUB_FAIL," in *,curl,*) exit 22;; esac\n'
        'while [ $# -gt 0 ]; do case $1 in -o) out=$2; shift ;; https://*) url=$1 ;; esac; shift; done\n'
        'case $out in *"/$STUB_TMP/"*) ;; *) echo "refused $out" >> "$STUB_LOG"; exit 23;; esac\n'
        'case $url in *Homebrew/install*) cp "$STUB_BREW_INSTALLER" "$out" ;; *) echo "exit 0" > "$out" ;; esac\n')
# The fake Homebrew installer: logs, fails on STUB_FAIL=brew-installer, exits 0 without brew on STUB_HOLLOW,
# creates brew in SOLIS_BREW_DIRS, and installs Apple's git into the CLT folder unless STUB_NO_CLT is set.
BREW_INSTALLER = ('#!/bin/sh\necho "brew-installer $*" >> "$STUB_LOG"\n'
                  'case ",$STUB_FAIL," in *,brew-installer,*) exit 1;; esac\n'
                  '[ -n "$STUB_HOLLOW" ] && exit 0\n'
                  'mkdir -p "$SOLIS_BREW_DIRS" && cp "$STUB_BREW_BIN" "$SOLIS_BREW_DIRS/brew" && chmod +x "$SOLIS_BREW_DIRS/brew"\n'
                  '[ -n "$STUB_NO_CLT" ] || { mkdir -p "$STUB_CLT/usr/bin" && cp "$STUB_GIT_BIN" "$STUB_CLT/usr/bin/git" && chmod +x "$STUB_CLT/usr/bin/git"; }\n')
# The fake brew: `install git` and `install mise` put that tool next to brew, as Homebrew does. STUB_FAIL=brew-mise fails the mise install.
BREW = ('#!/bin/sh\necho "brew $*" >> "$STUB_LOG"\n'
        'case "$*" in\n'
        '  "install git") cp "$STUB_GIT_BIN" "$SOLIS_BREW_DIRS/git" ;;\n'
        '  "install mise") case ",$STUB_FAIL," in *,brew-mise,*) exit 1;; esac; cp "$STUB_MISE_BIN" "$SOLIS_BREW_DIRS/mise" ;;\n'
        'esac\n')


def posix(p):
    return Path(p).as_posix()


def sh_path(p):
    """A folder for PATH inside sh: on Windows 'C:/x' would split at its colon, so it becomes '/c/x'."""
    s = posix(p)
    return "/" + s[0].lower() + s[2:] if s[1:2] == ":" else s


class BrewSandbox(unittest.TestCase):
    """Base for the Homebrew tests. No test methods here."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.stubs, self.home, self.src = self.tmp / "stubs", self.tmp / "home", self.tmp / "src"
        self.brew_dir, self.log, self.clt = self.tmp / "brew-bin", self.tmp / "log", self.tmp / "clt"
        for d in (self.stubs, self.home, self.src, self.tmp / "t"):
            d.mkdir()
        self.log.write_text("")
        real = os.path.dirname(SH)
        for name in ("mkdir", "mktemp", "rm", "cp", "chmod", "grep", "bash"):  # bash runs the Claude Code installer file
            path = shutil.which(name, path=real)
            if not path:
                self.skipTest(f"no real {name} next to sh")
            self.put(self.stubs / name, f'#!/bin/sh\nexec "{posix(path)}" "$@"\n')
        for name, body in (("uname", UNAME), ("sysctl", SYSCTL), ("id", ID), ("xcode-select", XCODE), ("curl", CURL),
                           ("ldconfig", LDCONFIG)):
            self.put(self.stubs / name, body)
        (self.tmp / "libatomic").write_text("")  # a normal Linux has libatomic.so.1
        self.put(self.tmp / "brew-installer", BREW_INSTALLER)
        self.put(self.src / "brew", BREW)
        self.put(self.src / "git", GENERIC.format(n="git"))
        self.put(self.src / "mise", MISE)
        self.put(self.src / "mise-python", PYTHON)

    def put(self, path, body):
        path.write_bytes(body.encode())
        path.chmod(0o755)

    def present(self, *names):
        for n in names:
            self.put(self.stubs / n, {"python3": PYTHON, "mise": MISE}.get(n, GENERIC.format(n=n)))

    def placeholder_git(self):
        """git on PATH, as on a fresh Mac: /usr/bin/git is only Apple's placeholder until its tools are installed."""
        self.present("git")

    def apple_tools_present(self):
        """Apple's command line tools: the folder xcode-select -p names holds usr/bin/git."""
        (self.clt / "usr" / "bin").mkdir(parents=True, exist_ok=True)
        self.put(self.clt / "usr" / "bin" / "git", GENERIC.format(n="git"))

    def mise_at_home(self):
        """mise in ~/.local/bin, where mise's own installer puts it, but that folder is not on PATH yet."""
        (self.home / ".local" / "bin").mkdir(parents=True, exist_ok=True)
        self.put(self.home / ".local" / "bin" / "mise", MISE)

    def brew_on_disk(self):
        """A brew in SOLIS_BREW_DIRS, off PATH: found by install.sh without a question."""
        self.brew_dir.mkdir(exist_ok=True)
        self.put(self.brew_dir / "brew", BREW)

    def reset(self):
        self.log.write_text("")
        shutil.rmtree(self.clt, ignore_errors=True)
        shutil.rmtree(self.brew_dir, ignore_errors=True)
        shutil.rmtree(self.home / ".local", ignore_errors=True)
        (self.home / ".zprofile").unlink(missing_ok=True)

    def lines(self):
        return self.log.read_text().splitlines()

    def order_of(self, log, *prefixes):
        """Index of the first log line starting with each prefix; -1 when missing."""
        return [next((i for i, line in enumerate(log) if line.startswith(p)), -1) for p in prefixes]

    def apple_path(self, name):
        """The path sh prints for a stub command, so install.sh's string checks see the same text."""
        e = {"PATH": str(self.stubs)}
        if os.environ.get("SYSTEMROOT"):
            e["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        r = subprocess.run([SH, "-c", 'command -v "$1"', "sh", name], env=e, capture_output=True, text=True)
        return r.stdout.strip() or posix(self.stubs / name)

    def env(self, os_name="Darwin", shell="/bin/zsh", **extra):
        e = {"PATH": str(self.stubs), "HOME": sh_path(self.home), "SOLIS_FAKE_HOME": sh_path(self.home), "SHELL": shell,
             "SOLIS_OS": os_name, "TMPDIR": posix(self.tmp / "t"), "SOLIS_DOWNLOAD_CMD": posix(self.stubs / "curl"),
             "SOLIS_BREW_DIRS": sh_path(self.brew_dir), "SOLIS_APPLE_GIT": self.apple_path("git"),
             "SOLIS_APPLE_PYTHON": self.apple_path("python3"),
             "STUB_LOG": posix(self.log), "STUB_CLT": posix(self.clt), "STUB_LIBATOMIC": posix(self.tmp / "libatomic"),
             "STUB_TMP": self.tmp.name,  # sh may spell the temp folder as /tmp/<name>, so match the name
             "STUB_BREW_INSTALLER": posix(self.tmp / "brew-installer"), "STUB_BREW_BIN": posix(self.src / "brew"),
             "STUB_GIT_BIN": posix(self.src / "git"), "STUB_MISE_BIN": posix(self.src / "mise"),
             "STUB_MISE_PY": sh_path(self.src / "mise-python"),
             "SOLIS_HOME": posix(self.tmp / "solis"), "CLAUDE_CONFIG_DIR": posix(self.tmp / "claude"),
             "SOLIS_BIN": posix(self.tmp / "bin")}
        if os.environ.get("SYSTEMROOT"):
            e["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        e.update(extra)
        return e

    def run_sh(self, *args, os_name="Darwin", shell="/bin/zsh", script=SCRIPT, **extra):
        r = subprocess.run([SH, posix(script), *args], env=self.env(os_name, shell, **extra),
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, cwd=self.tmp)
        return r.returncode, r.stdout + r.stderr, self.lines()
