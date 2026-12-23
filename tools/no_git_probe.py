"""Run `claude -p` against a local stand-in for the Messages API and report what happened to one shell call."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# Both are harmless here: the folder is not a repository and the remote does not exist.
COMMANDS = {"echo": "echo legion-probe", "push": "git push --force legion-probe-nowhere HEAD"}
LEGION = re.compile(r"\[(?:safety-guard|secret-path-guard|settings-guard|research-write-guard|run-guard)\] BLOCKED"
                    r"|\[legion\] (?:BLOCKED|Legion's safety checks need Python)")
BROKEN = re.compile(r"Git Bash wasn't found|hook error|hook failed|'sh' is not recognized", re.I)
RAN = {"echo": re.compile(r"^legion-probe\s*$", re.M),
       "push": re.compile(r"not a git repository|'git' is not recognized|git: (?:command )?not found"
                          r"|'legion-probe-nowhere' does not appear", re.I)}


def reply(body, command):
    """The assistant message for one request: a shell tool_use first, then "done"."""
    offered = [t.get("name") for t in body.get("tools") or []]
    shell = next((n for n in ("Bash", "PowerShell") if n in offered), None)
    if shell and not tool_results(body):
        block = {"type": "tool_use", "id": "toolu_probe", "name": shell,
                 "input": {"command": command, "description": "Legion probe"}}
        stop = "tool_use"
    else:
        block, stop = {"type": "text", "text": "done"}, "end_turn"
    return {"id": "msg_probe", "type": "message", "role": "assistant", "model": body.get("model", "probe"),
            "content": [block], "stop_reason": stop, "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1}}


def events(message):
    """The same message as server-sent events."""
    block = message["content"][0]
    if block["type"] == "tool_use":
        start = dict(block, input={})
        delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
    else:
        start = dict(block, text="")
        delta = {"type": "text_delta", "text": block["text"]}
    items = [
        {"type": "message_start", "message": dict(message, content=[], stop_reason=None)},
        {"type": "content_block_start", "index": 0, "content_block": start},
        {"type": "content_block_delta", "index": 0, "delta": delta},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": message["stop_reason"], "stop_sequence": None},
         "usage": {"output_tokens": 1}},
        {"type": "message_stop"},
    ]
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in items)


def tool_results(body):
    """The text of every tool_result in the request."""
    found = []
    for message in body.get("messages") or []:
        content = message.get("content")
        for block in content if isinstance(content, list) else []:
            if block.get("type") == "tool_result":
                inner = block.get("content") or ""
                if isinstance(inner, list):
                    inner = "\n".join(part.get("text", "") for part in inner)
                found.append(inner)
    return found


class Handler(BaseHTTPRequestHandler):
    def send(self, text, kind="application/json"):
        data = text.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def do_GET(self):
        self.send("{}")

    do_HEAD = do_GET

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        path = self.path.split("?")[0]
        if path == "/v1/messages/count_tokens":
            return self.send(json.dumps({"input_tokens": 10}))
        if path != "/v1/messages":
            return self.send("{}")
        self.server.results.extend(tool_results(body))
        message = reply(body, self.server.command)
        if message["stop_reason"] == "tool_use":
            self.server.called = message["content"][0]["name"]
        if body.get("stream"):
            return self.send(events(message), "text/event-stream")
        self.send(json.dumps(message))

    def log_message(self, *args):
        pass


def start_server(command):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.command, server.results, server.called = command, [], None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def verdict(which, result):
    if LEGION.search(result):
        return "BLOCKED BY LEGION"
    if BROKEN.search(result):
        return "BLOCKED BY A BROKEN HOOK"
    return "RAN" if RAN[which].search(result) else "UNKNOWN"


def stop_tree(process):
    if process.poll() is None:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
        process.kill()
        process.wait(timeout=10)


def run_claude(port, debug_file, out):
    """Run claude in the current folder; return its exit code, or None on timeout."""
    claude = shutil.which("claude")
    if not claude:
        raise FileNotFoundError("claude is not on PATH")
    env = dict(os.environ, ANTHROPIC_BASE_URL=f"http://127.0.0.1:{port}",
               ANTHROPIC_API_KEY="placeholder-not-a-key", CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1")
    env.pop("ANTHROPIC_AUTH_TOKEN", None)
    env.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
    process = subprocess.Popen([claude, "-p", "probe", "--debug-file", debug_file,
                                "--allowedTools", "Bash,PowerShell"],
                               env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)
    try:
        return process.wait(timeout=120)
    except subprocess.TimeoutExpired:
        return None
    finally:
        stop_tree(process)


def show(title, lines):
    print(f"--- {title}")
    print("\n".join(lines) or "(none)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--command", choices=COMMANDS, required=True)
    which = parser.parse_args().command
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    work = tempfile.mkdtemp(prefix="legion-probe-")  # outside the project folder, which stays empty
    debug_file, out_file = os.path.join(work, "debug.log"), os.path.join(work, "claude.out")
    server = start_server(COMMANDS[which])
    try:
        with open(out_file, "wb") as out:
            code = run_claude(server.server_address[1], debug_file, out)
    finally:
        server.shutdown()
        server.server_close()
    result = "\n".join(dict.fromkeys(server.results))  # later requests repeat earlier results
    with open(out_file, encoding="utf-8", errors="replace") as fh:
        show("claude output", fh.read().splitlines()[-40:])
    debug = []
    if os.path.exists(debug_file):
        with open(debug_file, encoding="utf-8", errors="replace") as fh:
            debug = fh.read().splitlines()
    show("debug: SessionStart and UserPromptSubmit",
         [line for line in debug if re.search(r"SessionStart|UserPromptSubmit", line)][:40])
    show("debug: hook, sh, legion",
         [line for line in debug if re.search(r"hook|\bsh\b|legion", line, re.I)][:60])
    show("tool_result", [result] if result else [])
    print(f"--- command: {COMMANDS[which]}")
    print(f"tool call: {server.called or 'no tool call happened'}")
    print(f"claude exit code: {'timed out after 120 s' if code is None else code}")
    print(f"RESULT: {verdict(which, result)}")


if __name__ == "__main__":
    main()
