# Changelog

Notable changes to the plugin. Versions follow [Semantic Versioning](https://semver.org/). Claude Code only delivers
an update when `version` in [`plugin.json`](plugins/limit-stretch/.claude-plugin/plugin.json) changes.

## [2.1.0] - 2026-12-25

### Added
- Usage X-ray: what ran without you typing (background task notices, scheduled prompts and loops, messages from other
  sessions) is counted apart from your messages, with the share of the cost by origin. Scheduled prompts and loops that
  reach 5% of the cost become a recommendation.
- Usage X-ray: a table of the subagents by type and model, with how many ran, their requests, their share of the total
  cost, and how much of it went to the advisor they called. It recommends what to change when that advisor weighs, when
  `explorador` ran on a model other than Haiku, and when one session opened 20 or more subagents.
- Usage X-ray: where the fixed part of every request comes from (Claude Code's tools, MCP servers, instructions, skills,
  subagents, CLAUDE.md and memory, hooks), with the heaviest ones in each group. A CLAUDE.md over 200 lines and MCP
  servers with no use in the period become recommendations.
- READMEs: the Claude Code features that pair well with the plugin, and why it is not a model router.

### Changed
- The three subagents no longer call the advisor, which reads their whole conversation without cache. `etapa` and
  `operario` don't change a test to make it pass, say in the first line when the goal wasn't met, and copy the last lines
  of the real output.
- Session rules: don't pass `model` when calling one of the three subagents (it overrides the one in their file), and
  what a request to them needs to say.
- `etapa` writes only what is needed: the smallest code that solves the request, reusing what already exists. In a small
  test with Opus 5.6 (three tasks, four pairs with and without the rule, all eight runs right), it cut the estimated cost
  by 31%, the output tokens by 36% and the lines written by 65%.
- `operario` stays on Sonnet, and its description and the session rules say when to call it with Haiku: a simple swap on
  data already checked. In 24 runs, Haiku 5.5 got those right every time for about 14 times less, but missed one of three
  broken rows in both rounds when it had to check the data.
- Usage X-ray: the characters per token are measured in your own conversations instead of assumed, and the prices cover
  the 5.6 models and Haiku 5.5.
- READMEs: results measured again with the corrected X-ray, and `etapa` starts with about 16k tokens since Claude Code
  2.1.354 (it was 10k). The X-ray's `etapa` simulation starts from those 16k too, so the savings it shows are smaller.

### Fixed
- Usage X-ray: a task notice no longer counts as a message of yours, so the cost per message is right.
- Usage X-ray: a response copied to another conversation counts once.
- Read guard: the token count in its message uses the characters per token measured by the X-ray (2.2) instead of 4, which
  showed about half of the real number.

## [2.0.0] - 2026-12-08

### Changed
- Renamed from promocao-limite to LimitStretch: plugin `limit-stretch@limit-stretch`, repository
  `JoaoAugusto26/limit-stretch` (GitHub redirects the old URL). The new plugin id breaks existing installations; to
  move over:
  - Installed with `instalar.py`: update the clone and run the installer again (`py -3 instalar.py`, or
    `python3 instalar.py` on macOS and Linux). It removes the old installation (marketplace, plugin and status line)
    and turns on the new one; `--remover` removes both.
  - Installed from GitHub: `/plugin uninstall promocao-limite@promocao-limite` and
    `/plugin marketplace remove promocao-limite`, then install the new one with
    `/plugin marketplace add JoaoAugusto26/limit-stretch` and `/plugin install limit-stretch@limit-stretch`. A status
    line set by hand now points at `plugins/limit-stretch/scripts/statusline.py`.
  - Codex: `codex plugin remove promocao-limite@promocao-limite`, then add the new marketplace
    (`codex plugin marketplace add JoaoAugusto26/limit-stretch` and `codex plugin add limit-stretch@limit-stretch`).
- Installer: the copy of the previous settings is now `settings.json.antes-limit-stretch-<date>`.

The `PROMOCAO_*` environment variables, the skill and subagent names (`passar-a-limpo`, `render-mais`, `explorador`,
`operario`, `etapa`) stay the same. The usage X-ray still recognizes what the plugin did in conversations from before
the rename.

## [1.3.0] - 2026-12-08

### Added
- OpenAI Codex CLI support, from the same plugin folder (`.codex-plugin/plugin.json`, `hooks/codex.json`,
  `scripts/codex.py`, and `.agents/plugins/marketplace.json` at the repository root): session rules written for
  Codex, the context warning at 40%, 60% and 80% of the model's window (also mid-turn), shorter test output on macOS
  and Linux, and a Codex version of the passar-a-limpo skill that saves to `.codex/passagem.md`. Claude Code is
  unchanged.

## [1.2.0] - 2026-12-08

### Added
- The plugin speaks English: session rules, warnings, the read guard, the status line, the usage X-ray and the
  installer follow the system language (`LC_ALL`, `LC_MESSAGES`, `LANG`, or the Windows display language) and can be
  forced with `PROMOCAO_IDIOMA=en` or `pt`. Agent and skill descriptions are bilingual, so they trigger in both
  languages.

### Changed
- Installer: when `settings.json` is tracked by a git repository (for example, `~/.claude` kept in git), it
  commits the state before and after its change instead of writing a `settings.json.antes-promocao-<date>` copy. Without
  git, or if the commit fails, it falls back to the copy.

## [1.1.0] - 2026-12-07

### Added
- `etapa` subagent (same model, 6 tools, no MCP): runs one independent item of a long task starting from about 10k
  tokens of context (measured at 9.1k on its first request) and returns only a summary.
- Context warning in the middle of a long turn (from the 20th tool call on), once per band.
- X-ray: the user messages that cost the most (with their average context), enabled plugins that went unused, and a
  simulation of running the items of long turns in `etapa` subagents, with recommendations for long turns.
- `render-mais` skill: fixed per-request floor and background spending, as shown on the Manage costs page.
- Install straight from GitHub (`/plugin marketplace add JoaoAugusto26/promocao-limite`), update and uninstall
  instructions, this changelog, and repository links in the manifests.

### Changed
- License changed to MIT.

## [1.0.0] - 2026-12-05

First version: session rules (`SessionStart` hook), `explorador` (Haiku) and `operario` (Sonnet) subagents, read
guard, shorter test output, half-scale screenshots, context and cold-cache warnings, compaction point, `passar-a-limpo`
hand-off skill, status line, `render-mais` skill with the usage X-ray (`raio_x.py`), and installer.
