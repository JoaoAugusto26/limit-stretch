# LimitStretch

[![testes](https://github.com/JoaoAugusto26/limit-stretch/actions/workflows/testes.yml/badge.svg)](https://github.com/JoaoAugusto26/limit-stretch/actions/workflows/testes.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)

**English** | [Português](README.pt-BR.md)

Formerly promocao-limite.

A Claude Code plugin that makes your usage limit go further **without lowering the model or the effort level**.
It cuts what burns the limit without improving the answer: bloated context, huge tool outputs, needless round
trips, and expensive reading done by the expensive model.

![The context warning, the read guard and the status line of LimitStretch in Claude Code](docs/demo.svg)

> Full measurements and details (in Portuguese): [LEIAME.md](LEIAME.md).
> The plugin speaks English and Portuguese: it follows your system language (or `PROMOCAO_IDIOMA`, below). The
> instructions inside its skills and agents, and its code comments, are in Portuguese.
> It also works in the OpenAI Codex CLI, with fewer features: see [Codex](#codex).
> Independent project. Not affiliated with or endorsed by Anthropic or OpenAI.

## What it does and what it doesn't

- **It does not raise your plan's limit.** Nothing can, and getting around the limit (with several accounts, for
  example) breaks the terms of use.
- **It lowers the cost of each task.** In Claude Code, every request resends the whole conversation (read from cache,
  cheaper, but still counted). What weighs most is rarely the effort level: it is a large context reread many times.
- **It is not a model router.** It does not send your request to another provider when the limit runs out: the
  conversation stays in your Claude account, and the plugin makes no network calls.

## Results (author's own usage)

Measured with the plugin's own `raio_x.py` on the transcripts Claude Code saves locally. Costs are estimated at API
prices, the best available proxy, since the plan's limit accounting is not public.

| | Nov 21–27, 2026 | Nov 28 – Dec 4, 2026 |
|---|---|---|
| Average context per request | 547k tokens | 268k tokens (−51%) |
| Requests per typed message | 49 | 24 |
| Estimated cost per typed message | | −74% |

Between the two weeks, compaction moved earlier: from the Claude Code default before 2.1.334, near 967k tokens, to near
392k, set by the plugin's installer. Since 2.1.334, Claude Code itself compacts near 367k by default on 1M models.

After 2.1.334, the average context stayed between 199k and 241k tokens per request (Dec 5–24, 2026). That does not show
how much the plugin saves today: most of the drop in the table came from the earlier compaction, which is now the Claude
Code default, and the plugin's rules were already on in both weeks.

## What's inside

| Part | What it does |
|---|---|
| Session rules (`SessionStart` hook) | About 400 words of saving preferences: batch independent tool calls, read only what's needed, delegate wide searches, don't invalidate the cache, suggest `/clear` when the topic changes. Re-added after `/clear` and `/compact`. |
| `explorador` subagent (Haiku) | Does heavy searching and reading and returns only a summary, so the reading never enters the main model's context. |
| `operario` subagent (Sonnet) | Runs mechanical, already-decided tasks (batch renames, repetitive files). For a simple swap on data already checked, `model: haiku` in the call did the same for about 14 times less. |
| `etapa` subagent (same model) | Runs one independent item of a long task with a small context (in the author's usage, about 16k tokens at the start, versus about 49k for general-purpose) and returns only a summary. It writes only the code the item needs, which cut its cost by 31% in a small test. |
| Read guard (`PreToolUse` on `Read`) | Holds a whole-file read of a file over 1,200 lines or 120 KB once and suggests Grep with offset/limit. Repeating the same Read lets it through. |
| Shorter test output (`PreToolUse` on `Bash`) | A test run (pytest, npm test, mvn test, gradle, go, cargo, dotnet) returns only the last 150 lines; the exit code stays the tests'. Only touches simple commands. |
| Half-scale screenshots (in-app browser) | A screenshot requested without a scale comes out at 0.5: about a quarter of the tokens, and every later request rereads it. Zoom and explicit scales are left alone. |
| Context warnings (`UserPromptSubmit` and `PostToolUse`) | Also warns in the middle of a long turn (from the 20th tool call on), once per band, suggesting that independent work go to subagents. Warns once per band (150k tokens, plus 300k and 500k on a 1M compaction window) and, near automatic compaction (80% of the point where Claude Code compacts on its own: about 293k by default), suggests saving the state and running `/clear` instead of waiting for the lossy automatic summary. Also warns about a **cold cache**: coming back to a big conversation after more than an hour rewrites the whole cache at 2× the input price. |
| Compaction point (`compactacao.py`) | Since version 2.1.334, Claude Code compacts on its own near 400k tokens on 1M models (at about 367k). The plugin works out where your session compacts (`CLAUDE_CODE_AUTO_COMPACT_WINDOW`, `/autocompact` and `autoCompactWindow`, `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE`, the Claude Code version) for the warnings, the status line and the X-ray. Earlier versions of the installer set `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=40`, which compacted near 392k when the default was near 967k; from 2.1.334 on it delays compaction, so the installer now offers to remove it. |
| Hand-off (`passar-a-limpo` skill + session hook) | Writes the task state to `.claude/passagem.md` (up to 40 lines); after `/clear`, the new session is told to read it. Replaces the expensive `/compact` with the free `/clear`. In a session that only shares the folder, the note goes to the plugin's data folder (`CLAUDE_PLUGIN_DATA`). |
| Status line | Model and effort, 5-hour and weekly usage (with reset time), context size next to the auto-compaction point ("context 120k/367k"), and whether the cache is warm. |
| `render-mais` skill and `raio_x.py` | A usage X-ray of your own transcripts: cost by token type, where the part that goes into every request comes from (tools, MCP servers, skills, CLAUDE.md), full cache rewrites and why, compactions, what each tool weighed while it stayed in context, images, the cost of the advisor and of each subagent by model, what ran without you typing, long searches in the main conversation, a simulation of compacting earlier, what the plugin itself did, the messages of yours that cost the most, enabled plugins that went unused, and, with `--comparar`, a side-by-side with the previous period. Ends with recommendations computed from those numbers. |

## Requirements

- Claude Code.
- Python 3.9 or newer (tested on 3.12 and 3.14). The scripts use only the standard library.
- Windows: the `py` launcher (installed with Python from python.org) and Git Bash (comes with Git for Windows),
  which is where Claude Code runs hooks.
- macOS and Linux: `python3` on the `PATH`. The hooks use `py` when it exists and `python3` otherwise.

## Install

### From GitHub

In Claude Code:

```
/plugin marketplace add JoaoAugusto26/limit-stretch
/plugin install limit-stretch@limit-stretch
```

Or in a terminal:

```
claude plugin marketplace add JoaoAugusto26/limit-stretch
claude plugin install limit-stretch@limit-stretch
```

It takes effect in the next session (or after `/reload-plugins`). This route does not set the status line: see
[Status line](#status-line) below.

To update (automatic updates are off by default for third-party marketplaces):

```
claude plugin marketplace update limit-stretch
claude plugin update limit-stretch@limit-stretch
```

To uninstall:

```
claude plugin uninstall limit-stretch@limit-stretch
claude plugin marketplace remove limit-stretch
```

### From a clone, with the installer

Clone the repository and, inside its folder (on macOS and Linux, use `python3` instead of `py -3`, here and in the
commands below):

```
py -3 instalar.py
```

The installer registers the folder as a plugin marketplace in `~/.claude/settings.json`, enables the
plugin, offers the status line (and to remove the old `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=40`, if an earlier version
set it), and keeps the previous `settings.json`: with a commit before and after, if your `~/.claude` folder is a git
repository that tracks it, or else in a dated copy next to it. It takes effect in the next
session (or after `/reload-plugins`). The plugin runs from the clone itself, so `git pull` updates it. To undo:
`py -3 instalar.py --remover`.

Use one route or the other: both register a marketplace named `limit-stretch`.

### Status line

The installer offers it. With the GitHub route, add it to `~/.claude/settings.json` yourself, pointing at
`statusline.py` in a clone of this repository (on Windows, `py -3` instead of `python3`):

```json
"statusLine": {
  "type": "command",
  "command": "python3 -I -S \"/path/to/limit-stretch/plugins/limit-stretch/scripts/statusline.py\""
}
```

## Claude Code features that pair well with it

- **Weak answer?** Check the request and the context, then raise the effort (`/effort`), and only then switch models. In a
  large conversation, run `/compact` or `/clear` before `/model`: each model has its own cache, and the new one rereads
  the whole conversation without it.
- **`/model opusplan`** plans on Opus and executes on Sonnet. Entering and leaving plan mode are both model switches: plan
  once, at the start, instead of going back and forth.
- **`/btw`** answers a quick question without adding it to the conversation.
- **The Explore subagent on Haiku:** it runs on the conversation's model. Your own `~/.claude/agents/Explore.md`, with
  `model: haiku` in the header, takes its place.
- **`CLAUDE_CODE_SUBAGENT_MODEL`** gives a model to the subagents that don't set one. The ones in this plugin do.
- **`/usage`** shows how much of the limit is left. The X-ray shows where it went.

## Usage X-ray

```
py -3 plugins/limit-stretch/scripts/raio_x.py --dias 7 --comparar
```

Or ask Claude "why does my limit run out so fast?" and the `render-mais` skill runs it and summarizes.

## Codex

The same plugin also installs in the OpenAI Codex CLI (tested with Codex 0.160.1 on Windows). There it does less,
because Codex doesn't offer everything Claude Code does:

- **Session rules** written for Codex: batch independent commands, read large files in chunks, `/clear` for a new
  subject.
- **Context warning** at 40%, 60% and 80% of the model's window, also in the middle of a long turn, from the token
  counts Codex records.
- **Shorter test output** on macOS and Linux. On Windows, Codex runs commands in PowerShell, so it stays off.
- **The passar-a-limpo skill**, which saves the handoff to `.codex/passagem.md`; after `/clear`, the new session is
  pointed to it.

Not in Codex: the status line, the read guard (Codex has no file-reading tool), the browser screenshot hook, the usage
X-ray and the subagents.

```bash
codex plugin marketplace add JoaoAugusto26/limit-stretch
codex plugin add limit-stretch@limit-stretch
```

Then open `codex`, type `/hooks` and trust the plugin's hooks: Codex doesn't run plugin hooks until you do. It needs
Python 3.9+ (`py` on Windows, `python3` on macOS and Linux).

## Settings

| Environment variable | Default | What it changes |
|---|---|---|
| `PROMOCAO_LEITURA_MAX_LINHAS` | 1200 | Lines above which a whole-file Read is held |
| `PROMOCAO_LEITURA_MAX_KB` | 120 | The same, in KB |
| `PROMOCAO_TESTES_LINHAS` | 150 | Lines kept from test output |
| `PROMOCAO_SCREENSHOT_ESCALA` | 0.5 | In-app browser screenshot scale (1 turns it off) |
| `PROMOCAO_CACHE_MIN` | 60 | Minutes after which the cold-cache warning applies |
| `PROMOCAO_IDIOMA` | system language | Language of the plugin's messages: `en` or `pt` (Portuguese) |

## Tests

```
py -3 tests/teste_plugin.py
```

More than 300 checks: the manifests, every hook with sample and malformed input (no hook may ever surface an error), every
hook run through the shell with `py` and with only `python3` (as on macOS and Linux), the status line, the X-ray on real and synthetic transcripts, the installer on a test `settings.json`, and the English and Portuguese texts.

The suite also runs on GitHub Actions, on Linux, macOS, and Windows (plus Python 3.9 on Linux), on every push
and pull request: [`.github/workflows/testes.yml`](.github/workflows/testes.yml).

## Contributing

Issues and pull requests are welcome. Run the test suite before opening a pull request: it must end with
`FALHAS: nenhuma` ("failures: none"). Bump `version` in `plugin.json` and add an entry to
[CHANGELOG.md](CHANGELOG.md) for every release, since Claude Code only delivers an update when the version changes.

## License

MIT: use, copy, modify, and distribute it freely, as long as the copyright notice goes with it. See
[LICENSE](LICENSE).

## Author

João Augusto.
