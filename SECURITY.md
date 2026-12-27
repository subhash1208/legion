# Security

Legion Solis's safety checks guard your settings and secrets, so a way around them is a security bug.

## Reporting a problem

Please do not open a public issue. Report it privately through GitHub: on the repository page, open the Security tab and choose "Report a vulnerability". Include the command or steps that get past a check, and what it reached.

You will get a reply within 7 days. A fix ships in the next release, and the release notes credit you unless you ask otherwise.

## Supported versions

Only the latest release gets fixes. Run `solis update` to get it. Plugin-only installs have no `solis` command: run `claude plugin marketplace update legion`, then `claude plugin update solis@legion`.
