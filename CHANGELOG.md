# Changelog

Notable changes to the plugin. Versions follow [Semantic Versioning](https://semver.org/). Claude Code only delivers
an update when `version` in [`plugin.json`](plugins/promocao-limite/.claude-plugin/plugin.json) changes.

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
