# Credits

Most files under `lifecycle/` are adapted from AWS AI-DLC (https://github.com/awslabs/aidlc-workflows), commit
`b79f4317188f597e4f43def9483647dcaa8e0a0f`, released under the MIT-0 license. The files that do not carry that
adaptation comment are Legion's own, for example the go-live stages, the setup and deploy work types and `hosts.md`.

`tools/import_aidlc.py` makes the mechanical changes (names, paths, modes, dropped engine keys). Each generated file
starts with a comment saying so. Legion's own edits are made by hand in the same files and are kept on re-import.
