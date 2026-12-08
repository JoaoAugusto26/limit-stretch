# Security

LimitStretch runs on your machine as Claude Code and Codex hooks: short Python scripts that read the hook input,
your local transcripts and your `settings.json`. They make no network requests. The installer only edits the
`settings.json` you point it to, after a backup copy or a git commit.

## Reporting a vulnerability

Please report it privately through
[GitHub's private vulnerability reporting](https://github.com/JoaoAugusto26/limit-stretch/security/advisories/new),
not in a public issue. Include the version, what an attacker could do, and how to reproduce it. I'll answer
as soon as possible.

## Supported versions

Only the latest release gets fixes.
