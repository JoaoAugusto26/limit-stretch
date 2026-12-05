# encurtar_testes.py - hook PreToolUse do Bash: quando o comando roda a bateria de testes (pytest, npm test, mvn test,
# gradle test, go test, cargo test, dotnet test...), guarda so as ultimas linhas da saida, onde ficam as falhas e o
# resumo. E o exemplo da documentacao do Claude Code ("Offload processing to hooks"), com pipefail para o codigo de
# saida continuar sendo o dos testes. Comando que ja tem |, >, ; ou && fica como esta.
# Linhas guardadas: PROMOCAO_TESTES_LINHAS (padrao 150).
import json
import os
import re
import sys

TESTES = re.compile(
    r"^\s*(py(thon3?)?(\s+-3(\.\d+)?)?\s+(-\w+\s+)*-m\s+pytest|pytest|npm\s+(run\s+)?test|yarn\s+test|pnpm\s+test|"
    r"npx\s+(jest|vitest)|(\./)?mvnw?\b.*\btest\b|(\./)?gradlew?\b.*\btest\b|go\s+test|cargo\s+test|dotnet\s+test)\b",
    re.I)


def principal():
    try:
        d = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace") or "{}")
    except ValueError:
        return 0
    if not isinstance(d, dict):
        return 0
    ti = d.get("tool_input")
    ti = ti if isinstance(ti, dict) else {}
    cmd = ti.get("command")
    if not isinstance(cmd, str):
        return 0
    if not TESTES.search(cmd) or re.search(r"[|>;]|&&|\btail\b|\bhead\b", cmd) or ti.get("run_in_background"):
        return 0
    try:
        linhas = max(1, int(os.environ.get("PROMOCAO_TESTES_LINHAS", "150")))
    except ValueError:
        linhas = 150
    novo = dict(ti, command=f"set -o pipefail; ( {cmd} ) 2>&1 | tail -n {linhas}")
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": novo}}))
    return 0


if __name__ == "__main__":
    sys.exit(principal())
