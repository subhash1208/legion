# Legion

An agentic crew setup that takes one prompt to production.

*One prompt. A legion of agents.* · *No team? No problem.*

## Install
From Claude Code, add the marketplace and install the plugin:

```
claude plugin marketplace add subhash1208/legion
claude plugin install legion@legion
```

For the full setup (Node 26, Python 3.14, helper plugins, safety rules, security mode) run the one-command installer from a
downloaded copy of this folder:

- Windows: `powershell -ExecutionPolicy Bypass -File install.ps1`
- macOS, Linux, WSL2: `sh install.sh`

Then open Claude Code and say hi: Legion offers `/legion:start`, a short first-time setup. See
[docs/install.md](docs/install.md#first-session).

It is safe to run twice. See `docs/install.md` for what each step does.

Not released yet.
