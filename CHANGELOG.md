# Changelog

Notable changes to the plugin. Versions follow [Semantic Versioning](https://semver.org/). Claude Code only delivers
an update when `version` in [`plugin.json`](plugins/limit-stretch/.claude-plugin/plugin.json) changes.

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
