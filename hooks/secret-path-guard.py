#!/usr/bin/env python3
"""PreToolUse guard: block or ask on tool calls that touch secret or credential material.

Union of two rule sets: the golden path/token scan (names, segments, backup suffixes,
symlinks, globs), which asks, and the project guardrails (PATH_RULES, CONTENT_RULES,
SHELL_RULES), which block. Shell commands are token-scanned, so a command that merely
mentions "credentials" asks too. File-body arguments are scanned only for live credential shapes.
"""
import fnmatch
import os
import re
import shlex

from _hooklib import TOO_COMPLEX, Ask, AskOnce, run_guard, too_complex

BACKUP_SUFFIX_RE = re.compile(
    r"(?:\.bak|\.backup|\.orig|\.old|\.save|\.copy|\.tmp|\.swp|\.swo|\.rej)(-[^./]*)?$|~$", re.I)
TEMPLATE_RE = re.compile(r"\.env(\.[\w-]+)*\.(example|sample|template)")
GLOB_SPLIT_RE = re.compile(r"[\s,{}]+")  # one glob can name several files: check each name on its own
BRACE_RE = re.compile(r"\{[^{}]*\}")  # an innermost group, so nested groups expand inside out
GLOB_BRACE_CAP = 256  # names one glob may expand to before the guard asks instead of checking them all
BRACKET_RE = re.compile(r"\[[^\]]*[{},]")  # a brace or comma in a character class: how the glob splits is unclear
KEY_EXT_RE = re.compile(r"\.(pem|key|p12|pfx|jks|crt|cer|der|keystore)$")
CREDENTIAL_FILES = {".netrc", "_netrc", ".git-credentials", ".pgpass", ".npmrc", ".pypirc"}
# Source files are not secrets because of their name: src/auth/credentials.ts is allowed, credentials.json is not.
CODE_EXT = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".py", ".go", ".rs", ".java", ".kt", ".cs", ".rb", ".php",
            ".swift")
# Concrete names a glob pattern must not be able to match.
GLOB_SAMPLES = (".env", ".env.local", "server.pem", "server.key", "credentials.json")
FRAGMENT_SPLIT_RE = re.compile(r"[\s;|&()<>\"'`=,{}]+")  # braces end a word too: cat {a,server.key} names server.key
# a bare name.key passed inside call brackets (S.KEY in mem.setItem(S.KEY, ..)) is an identifier, not a key file
CALL_KEY_RE = re.compile(r"(\.\w+\()\w+\.KEY(?=[,)])")  # a method argument such as S.KEY is an identifier; lowercase files still ask

PATH_RULES = [(re.compile(p, re.I), why) for p, why in (
    (r"(^|[\\/])\.env(?![\w.-]*\.(example|sample|template)$)(\.|$)", "Environment files hold secrets."),
    (r"\.(pem|p12|pfx|p8|keystore|jks)$", "Key material must never be read or written by an agent."),
    (r"\.tfstate(\.|$)", "Terraform state holds secrets in clear text."),
    (r"(^|[\\/])\.gnupg[\\/]", "GPG keys are out of bounds."),
    (r"(^|[\\/])\.htpasswd$", "Password files are out of bounds."),
    (r"(^|[\\/])service[-_]account[^\\/]*\.json$", "Cloud service-account keys are out of bounds."),
    (r"(^|[\\/])\.git[\\/]config$", "Git config can hold tokens in remote URLs."),
    (r"(^|[\\/])(id_rsa|id_ed25519|id_ecdsa|id_dsa)", "SSH private keys must never be read or written by an agent."),
    (r"(^|[\\/])\.ssh[\\/]", "SSH configuration is out of bounds."),
    (r"(^|[\\/])\.aws[\\/]", "Cloud credentials are out of bounds."),
    (r"(^|[\\/])[^\\/]*credentials?[^\\/]*\.(json|ya?ml|txt|ini|cfg|env)$",
     "Credential files must be handled by a human."),
    # design-tokens.json is a design file, not a token store
    (r"(^|[\\/])[^\\/]*(secrets?|(?<!design)[-_.]tokens?)[^\\/]*\.(json|ya?ml|txt|ini|cfg|env|pem)$",
     "File looks like it holds a secret."),
    (r"(^|[\\/])[^\\/]*api[-_.]?keys?[^\\/]*\.(json|ya?ml|ini|cfg|env|pem)$", "File looks like it holds a secret."),
    (r"(^|[\\/])(\.netrc|_netrc|\.git-credentials)$", "Login credentials are out of bounds."),
    (r"(^|[\\/])((gh|GitHub CLI)[\\/]hosts\.ya?ml|\.kube[\\/]config|\.docker[\\/]config\.json|\.azure[\\/]"
     r"|gcloud[\\/](credentials|access_tokens)\.db)", "CLI login tokens are out of bounds."),
    (r"(^|[\\/])\.claude\.json$", "Holds live session state and machine-wide project trust."),
)]

CONTENT_RULES = [(re.compile(p, f), label) for p, f, label in (
    (r"\bAKIA[0-9A-Z]{16}\b", 0, "AWS access key ID"),
    (r"\bASIA[0-9A-Z]{16}\b", 0, "AWS temporary access key ID"),
    (r"aws_secret_access_key\s*=", re.I, "AWS secret access key assignment"),
    (r"\bgh[pousr]_[A-Za-z0-9]{36,}\b", 0, "GitHub token"),
    (r"\bgithub_pat_[A-Za-z0-9_]{60,}\b", 0, "GitHub fine-grained PAT"),
    (r"\b(sk|rk)-live_[A-Za-z0-9]{10,}\b", 0, "live secret key"),
    (r"\bsk-(ant-)?[A-Za-z0-9_\-]{28,}\b", 0, "AI provider secret key"),
    (r"\bre_[A-Za-z0-9_\-]{24,}\b", 0, "Resend API key"),
    (r"\bxox[abprs]-[A-Za-z0-9\-]{10,}\b", 0, "Slack token"),
    (r"-----BEGIN (RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----", 0, "inline private key"),
)]

# shortcut: a content search over the tree (`grep -r "=" .`, Grep with path ".") can surface secrets
# and text matching cannot tell it from a normal search; left allowed, upgrade to output redaction if needed.
SHELL_RULES = [(re.compile(p, f), why) for p, f, why in (
    (r"\b(cat|type|less|more|head|tail|strings|xxd|od|Get-Content)\s+[^|;&]*\.env(?!(?:\.[\w-]+)*\.(?:example|sample|template)(?!['\"\\`]*[\w.-]))", re.I,
     "Reads a .env file into the transcript."),
    (r"\b(cat|type|less|more|head|tail|strings|xxd|od|Get-Content)\s+[^|;&]*(id_rsa|id_ed25519|\.pem)\b",
     re.I, "Reads key material into the transcript."),
    # A glob that can expand to .env: only e/n/v and glob characters after the dot.
    (r"\b(cat|type|less|more|head|tail|strings|xxd|od|Get-Content)\s+[^|;&]*?(?<![\w.])\.[env?*\[\]]*[*?\[]",
     re.I, "Reads a .env file into the transcript through a glob."),
    # Bare env / set only where a command starts: `env FOO=1 make` and `python -m venv env` stay allowed.
    # A command start may carry wrappers (sudo, xargs, sh -c "...") and a path (/usr/bin/env).
    (r"(?:^|[;&|({]|\bcmd(?:\.exe)?\s+/[ck]|\b(?:ba|z|da)?sh\s+-c)[^\S\n]*[\"']?"
     r"(?:(?:sudo|exec|nohup|time|command|xargs|nice)\s+)*(?:[^\s;&|({]*/)?(?:env|set)[\"']?\s*(?:$|[|;&>)}\"'])",
     re.I | re.M, "Dumps the whole environment, including secrets."),
    (r"(?:^|[;&|({]|\b(?:ba|z|da)?sh\s+-c)[^\S\n]*[\"']?(?:(?:sudo|exec|nohup|time|command|xargs|nice)\s+)*"
     r"(?:[^\s;&|({]*/)?printenv\b", re.I | re.M, "Dumps the whole environment, including secrets."),
    (r"\b(?:Get-ChildItem|gci|dir|ls|Get-Item|gi)\s+(?:-Path\s+)?env:[\\/]?\*?(?=$|[\s|;&)\"'])", re.I,
     "Dumps the whole environment, including secrets."),
    # shortcut: catches the whole environment passed to print/log/dumps; loops over os.environ.items() and
    # other languages (Ruby ENV, Perl %ENV) pass, upgrade if those show up in transcripts.
    (r"\b(?:print|pprint|dumps|log|stringify|dir|table)\s*\(\s*(?:dict\s*\(\s*)?(?:os\.environ|process\.env)\s*[,)]",
     0, "Dumps the whole environment, including secrets."),
    (r"\$\{?(env:)?[A-Za-z_]*(KEY|TOKEN|SECRET|PASSWORD)(?![A-Za-z_]*\}?\s*=(?!=))", re.I,
     "Reads a secret-bearing environment variable."),
)]

# Command names ignore case; flags do not (-f and -D are not uploads).
UPLOAD_RE = re.compile(r"\b(?i:curl|wget|Invoke-WebRequest|iwr|Invoke-RestMethod|irm)\b[^\n]*(?<![\w-])"
                       r"(--data[\w-]*|--json|--form[\w-]*|--post-[\w-]*|--body-[\w-]*|-d|-F|--upload-file|-T"
                       r"|(?i:-Body|-InFile))(?![\w-])")
LOCAL_URL_RE = re.compile(r"(?:https?://)?(?:localhost|127\.0\.0\.1|\[::1\]|0\.0\.0\.0)(?::\d{1,5})?"
                          r"(?:/[\w./%~-]*)?(?:\?[\w=&%.-]*)?", re.I)
HTTP_CLIENT_RE = re.compile(r"\s*(?:\S*[\\/])?(?:curl|wget|http|Invoke-WebRequest|iwr|Invoke-RestMethod|irm)"
                            r"(?:\.exe)?\b", re.I)
# A curl/wget header argument; variable references inside it are sent, not printed.
# shortcut: PowerShell -Headers @{...} is not recognised, so $env:API_KEY there still blocks; add it if it nags.
HEADER_ARG_RE = re.compile(r"(?<![\w-])(?:-H|--header)\s*(\"[^\"]*\"|'[^']*'|\S+)")

PATH_KEYS = frozenset({"path", "paths", "file_path", "filepath", "file", "files", "filename", "notebook_path",
                       "dir", "directory", "target", "targetfile", "uri", "include", "glob"})
COMMAND_KEYS = frozenset({"command", "cmd", "script", "commands", "code", "shellcommand"})
# url/query/body/prompt: WebFetch and WebSearch inputs, scanned for live tokens only.
CONTENT_KEYS = frozenset({"content", "new_string", "newstring", "newtext", "text", "patch", "new_source",
                          "file_text", "new_str", "url", "query", "body", "prompt"})


def classify(lowered, path_arg=False):
    """The reason a lowercased path names a secret file, or None. path_arg: the text is a tool's file path, not a word in a command."""
    name = lowered.rsplit("/", 1)[-1]
    for _ in range(6):  # a backup suffix cannot hide a secret name
        name = BACKUP_SUFFIX_RE.sub("", name)
    segments = [s for s in lowered.split("/") if s]
    if name.endswith(".env") or (name.startswith(".env.") and not TEMPLATE_RE.fullmatch(name)):
        return "sensitive .env file"
    # A glob or brace in the name or path (config/credentials{.ts,.json}) is not a plain source file: no exemption.
    code = (name.endswith(CODE_EXT) or name == "readme.md") and not re.search(r"[{}*?\[\]]", lowered)
    if "secrets" in segments and not code:
        return "secrets/ directory"
    if KEY_EXT_RE.search(name):
        return "private key / certificate / keystore file"
    if "credentials" in name and not code:
        return "credentials file"
    if name.startswith(("id_rsa", "id_ed25519")):
        return "SSH private key"
    if ".ssh" in segments or ".aws" in segments or ("certs" in segments and not code):
        return "ssh/aws/certs directory"
    if name in CREDENTIAL_FILES or name in {"secrets.yaml", "secrets.yml", "secrets.json"}:
        return "file with embedded secrets"
    # A bare word ("grep api_key src", "grep config.apiKey") is not a file name: it needs an extension, or be a path.
    if re.search(r"api[-_.]?keys?", name) and not code and (path_arg or re.search(r"api[-_.]?keys?[^/]*\.\w+$", name)):
        return "API key file"
    if any(pattern.search(lowered) for pattern, _ in PATH_RULES):
        return "credential file"
    if (re.search(r"[*?\[]", name) and len(re.findall(r"[a-z0-9_]", name)) >= 2
            and any(fnmatch.fnmatchcase(sample, name) for sample in GLOB_SAMPLES)):
        return "glob pattern can match a secret file"
    return None


def expand_braces(glob):
    """Every name a brace glob can expand to; None when there are over GLOB_BRACE_CAP or the glob is too large to expand."""
    if len(glob) > 512 or glob.count("{") > 32: return None
    names = [glob]
    while any(BRACE_RE.search(n) for n in names):
        nxt = []
        for n in names:
            m = BRACE_RE.search(n)
            nxt += [n] if m is None else [n[:m.start()] + alt + n[m.end():] for alt in m[0][1:-1].split(",")]
        if len(nxt) > GLOB_BRACE_CAP: return None
        names = nxt
    return names


def windows_name(path):
    """The file Windows actually opens: NTFS stream suffixes (a:b, a::$DATA) and trailing dots/spaces dropped."""
    drive, rest = (path[:2], path[2:]) if re.match(r"[A-Za-z]:", path) else ("", path)
    parts = re.split(r"([\\/])", rest)
    for i, part in enumerate(parts):
        if part not in ("\\", "/"):
            part = part.split(":", 1)[0]
            parts[i] = part if part in (".", "..") else part.rstrip(". ")
    return drive + "".join(parts)


def token_reason(token, path_arg=False):
    """Both backslash readings: path separator, or shell no-op; and the name Windows really opens."""
    if not token:
        return None
    for candidate in dict.fromkeys((token, windows_name(token))):
        reason = classify(candidate.replace("\\", "/").lower(), path_arg)
        if reason is None and "\\" in candidate:
            reason = classify(candidate.replace("\\", "").lower(), path_arg)
        if reason:
            return reason
    return None


# The project-guardrail rules (PATH_RULES, CONTENT_RULES, SHELL_RULES) block; the
# golden token scan (classify) asks, as the golden guard did.
def path_reason(raw, cwd):
    for candidate in dict.fromkeys((raw, windows_name(raw))):
        for pattern, why in PATH_RULES:
            if pattern.search(candidate):
                return f"tool target {raw!r} is protected. {why}"
    if raw in ("*.json", "**/*.json"):  # a plain data glob names no secret file; a Grep without a glob searches these files too, so no reach is added
        return None
    resolved = os.path.normpath(os.path.join(cwd, os.path.expanduser(raw)))
    reason = token_reason(raw, True) or token_reason(resolved, True)
    if reason:
        return Ask(f"tool target {raw!r} is protected. {reason}")
    real = os.path.realpath(resolved)
    if real != resolved and token_reason(real, True):
        return Ask(f"tool target {raw!r} is protected. symlink resolving to {real} ({token_reason(real, True)})")
    return None


def content_reason(text):
    for pattern, label in CONTENT_RULES:
        if pattern.search(text):
            return f"payload contains what looks like a live {label}."
    return None


# Per client: (long options with a value, long flags, short options with a value, short flags).
# PowerShell options are lowercase, matched case-insensitively.
CLIENT_OPTS = {
    "curl": ({"--data", "--data-raw", "--data-binary", "--data-urlencode", "--json", "--form", "--upload-file",
              "--header", "--request", "--output", "--write-out"},
             {"--silent", "--show-error", "--include", "--verbose", "--fail", "--location", "--insecure",
              "--compressed"}, "dFTHXow", "sSivfLk"),
    "wget": ({"--post-data", "--post-file", "--body-data", "--body-file", "--method", "--header",
              "--output-document"}, {"--quiet", "--server-response"}, "O", "qS"),
    "ps": ({"-uri", "-method", "-body", "-infile", "-outfile", "-contenttype", "-headers"}, {"-usebasicparsing"},
           "", ""),
}
CLIENT_NAME_RE = re.compile(r"(?<![\w-])(?:curl|wget|http|Invoke-WebRequest|iwr|Invoke-RestMethod|irm)"
                            r"(?:\.exe)?(?![\w-]|://)", re.I)


def local_url(word):
    """A strict shape, not a parser: curl globs {} and [] in URLs, so only plain local URLs pass."""
    return bool(LOCAL_URL_RE.fullmatch(word))


def bash_unquoted(command):
    """The characters bash reads outside quotes, scanning the way bash does ('...' is literal; "..." is
    literal except $ ` \\ !, which make the result None). None also for an unclosed quote."""
    out, quote = [], None
    for ch in command:
        if quote == "'":
            quote = None if ch == "'" else quote
        elif quote == '"':
            if ch in "$`\\!":
                return None
            quote = None if ch == '"' else quote
        elif ch in "'\"":
            quote = ch
        else:
            out.append(ch)
    return None if quote else "".join(out)


def local_only(command):
    """An allowlist, not a blocklist: patching one reroute flag at a time never converged, so anything not
    listed (an option, a word, a second command) is not local."""
    # Reject anything a shell would expand or read differently from shlex: braces, globs, ~, !, #,
    # backslashes, smart quotes. [::1] is the only bracket form allowed (curl also globs [a-b]).
    unquoted = bash_unquoted(command)
    if unquoted is None:
        return False
    if (re.search(r"[;&|\n\r()$`<>{}*?~!#\\\[\]\u2018\u2019\u201c\u201d]|(?i:\w*_proxy=)", unquoted.replace("[::1]", ""))
            or re.search(r"[\n\r]", command) or len(CLIENT_NAME_RE.findall(command)) != 1):
        return False
    try:
        words = shlex.split(command, posix=True)
    except ValueError:
        return False
    name = re.sub(r"(?i)\.exe$", "", re.split(r"[\/]", words[0])[-1]).lower()
    if not CLIENT_NAME_RE.fullmatch(name):
        return False
    kind = "wget" if name == "wget" else "curl" if name == "curl" else "ps" if name in (
        "invoke-webrequest", "iwr", "invoke-restmethod", "irm") else None
    if kind is None or (kind == "ps" and re.search(r"[\"']", command)):  # PowerShell quoting is not shlex's
        return False
    long_vals, long_flags, short_vals, short_flags = CLIENT_OPTS[kind]
    urls, i = 0, 1
    while i < len(words):
        word, i = words[i], i + 1
        value = None
        if kind == "ps" and word.startswith("-"):
            opt, sep, value = word.partition(":")
            opt, value = opt.lower(), (value if sep else None)
            if opt in long_flags and value is None:
                continue
            if opt not in long_vals:
                return False
            if value is None:
                if i >= len(words):
                    return False
                value, i = words[i], i + 1
            if opt == "-uri":
                urls += 1
                if not local_url(value):
                    return False
        elif word.startswith("--"):
            opt, sep, value = word.partition("=")
            if opt in long_flags and not sep:
                continue
            if opt not in long_vals:
                return False
            if not sep:
                if i >= len(words):
                    return False
                value, i = words[i], i + 1
            if opt == "--request" and not value.isalpha():
                return False
        elif word.startswith("-"):
            for pos, char in enumerate(word[1:], 1):
                if char in short_flags:
                    continue
                if char not in short_vals:
                    return False
                value = word[pos + 1:]
                if not value:
                    if i >= len(words):
                        return False
                    value, i = words[i], i + 1
                if char == "X" and not value.isalpha():
                    return False
                break
        else:
            urls += 1
            if not local_url(word):
                return False
    return urls > 0


def unheader(command):
    """Variable references inside -H/--header of an HTTP client are sent, not printed: drop them there only."""
    parts = re.split(r"([;&|\n]+)", command)
    return "".join(HEADER_ARG_RE.sub(lambda m: re.sub(r"\$\{?\w+\}?", "", m.group(0)), p)
                   if HTTP_CLIENT_RE.match(p) else p for p in parts)


def command_reason(command):
    # Secret variables in a request header are sent, not printed: those ask instead of block.
    # $(...) inside the header is left in place, so `-H "X: $(cat .env)"` still blocks.
    unheadered = unheader(command)
    for pattern, why in SHELL_RULES:
        if pattern.search(unheadered):
            return f"command matches an exfiltration pattern. {why}"
    reason = content_reason(command)
    if reason:
        return reason
    for pattern, why in SHELL_RULES:
        if pattern.search(command):
            return Ask(f"command sends a secret-bearing variable in a request header; confirm the host. {why}")
    for fragment in FRAGMENT_SPLIT_RE.split(CALL_KEY_RE.sub(r"\1", command)):
        path_arg = "://" not in fragment and ("/" in fragment or "\\" in fragment)  # a word with a slash is a path
        reason = token_reason(fragment, path_arg)
        if reason:
            return Ask(f"command references sensitive path {fragment!r} ({reason})")
    # Last, so a block from any rule above is not pre-empted by an ask for the upload.
    if UPLOAD_RE.search(command) and not local_only(command):
        return Ask("command sends data or a file to a remote host; confirm the host.")
    return None


def scan(key, value, tool, cwd):
    """Yield a finding for every argument: a str blocks, an Ask asks."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield from scan(str(k).lower(), v, tool, cwd)
    elif isinstance(value, list):
        for v in value:
            yield from scan(key, v, tool, cwd)
    elif isinstance(value, str) and value.strip():
        # "pattern" is a path glob for Glob but a content regex for Grep.
        if key in PATH_KEYS or (key == "pattern" and tool == "Glob"):
            globby = key in ("glob", "include") or (key == "pattern" and tool == "Glob")
            names = expand_braces(value) if globby else [value]
            if globby and BRACKET_RE.search(value):
                yield Ask("glob puts a brace or comma inside square brackets; confirm it is not a secret file.")
            elif names is None:
                yield Ask("glob expands to too many names to check; confirm it is not a secret file.")
            else:  # the expanded names carry no braces, so splitting them cannot cut a name apart
                pieces = []
                for name in names:
                    if key == "pattern": pieces.append(name)  # a Glob pattern may hold a space inside a file name
                    pieces += (GLOB_SPLIT_RE.split(name) if globby else [name])
                for piece in dict.fromkeys(p for p in pieces if p):
                    yield path_reason(piece, cwd)
        elif key in COMMAND_KEYS:  # also an MCP tool's code or script
            yield long_reason(value) if too_complex(value, MAX_COMMAND) else command_reason(value)
        elif key in CONTENT_KEYS:
            yield content_reason(value)


MAX_COMMAND = 15000 # past this the patterns are too slow to run whole
# What one linear search can tell about a longer command (every gap is bounded)
READER = r"\b(?:cat|type|less|more|head|tail|strings|xxd|od|Get-Content)\s[^|;&\n]{0,300}?"
LONG_SECRET_RE = re.compile(
    r"(?<!\w)\.env(?![\w-])(?![\w.-]{0,60}\.(?:example|sample|template))"
    r"|\b(?:id_rsa|id_ed25519|id_ecdsa|id_dsa)\b|\.(?:pem|p12|pfx|p8|keystore|jks)\b"
    + "|" + READER + r"\.env(?!(?:\.[\w-]{1,30}){0,4}\.(?:example|sample|template)(?![\w.-]))"  # prod.env
    + "|" + READER + r"(?<![\w.])\.[env?*\[\]]{0,40}[*?\[]", re.I)
LONG_SECRET_VAR_RE = re.compile(r"\$\{?(?:env:)?[A-Za-z_]{0,60}(?:KEY|TOKEN|SECRET|PASSWORD)"
                                r"(?![A-Za-z_]{0,60}\}?[ \t]{0,9}=(?!=))", re.I)


def long_reason(command):
    """A command too long or nested to read whole: a block that is cheap to find, else an ask that no saved rule answers."""
    if LONG_SECRET_RE.search(command):
        return "command names a .env or key file."
    unheadered = unheader(command)
    dumps = [pattern for pattern, why in SHELL_RULES if why.startswith("Dumps")]  # these are linear
    if any(pattern.search(unheadered) for pattern in [*dumps, LONG_SECRET_VAR_RE]):
        return "command prints the environment or a secret variable."
    return content_reason(command) or AskOnce(TOO_COMPLEX)


def check(tool, args, data):
    if tool in ("Bash", "PowerShell") and not isinstance(args.get("command"), str):
        raise ValueError("shell call without a command string")
    findings = [r for r in scan("", args, tool, str(data.get("cwd") or os.getcwd())) if r]
    # A block anywhere in the call wins over an ask, and an ask that no saved rule answers wins over a plain one.
    return min(findings, key=lambda r: (isinstance(r, Ask), not isinstance(r, AskOnce)), default=None)


run_guard("secret-path-guard", check)
