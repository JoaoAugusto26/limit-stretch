## What this changes

<!-- What changes and why: which waste it cuts, or which bug it fixes. -->

## Checklist

- [ ] `py -3 tests/teste_plugin.py` (or `python3 tests/teste_plugin.py`) ends with `FALHAS: nenhuma`
- [ ] New behavior has a check in `tests/teste_plugin.py`
- [ ] Messages the user or the model sees exist in English and Portuguese (`tr(pt, en)`)
- [ ] No hook can show an error to the user: odd input exits 0 without output
- [ ] `CHANGELOG.md` updated; `version` bumped in both `plugin.json` files if users should get the update
