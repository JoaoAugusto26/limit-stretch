# screenshot_menor.py - hook PreToolUse do navegador do app (mcp__Claude_Browser__computer e browser_batch): quando
# o Claude pede um screenshot sem dizer a escala, pede em meia escala. A imagem fica com 1/4 dos pixels e custa perto
# de 1/4 dos tokens, e cada imagem fica no contexto e e relida em todos os pedidos seguintes da conversa.
# Quem precisa de detalhe continua podendo: "zoom" numa regiao, ou "scale": 1 explicito (o hook so preenche o que
# veio vazio). As coordenadas dos cliques nao mudam: a ferramenta sempre usa a escala cheia.
# Escala: PROMOCAO_SCREENSHOT_ESCALA (padrao 0.5; 1 desliga).
import json
import os
import sys


def escala():
    try:
        e = float(os.environ.get("PROMOCAO_SCREENSHOT_ESCALA", "0.5"))
    except ValueError:
        return 0.5
    return min(max(e, 0.1), 1.0)


def ajustar(entrada, e):
    """Devolve a entrada com a escala posta, ou None se nao houver o que mudar."""
    if entrada.get("action") == "screenshot" and "scale" not in entrada:
        return dict(entrada, scale=e)
    return None


def principal():
    try:
        d = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace") or "{}")
    except ValueError:
        return 0
    if not isinstance(d, dict):
        return 0
    e = escala()
    ti = d.get("tool_input")
    if e >= 1 or not isinstance(ti, dict):
        return 0
    nome = str(d.get("tool_name") or "")
    novo = None
    if nome.endswith("browser_batch") and isinstance(ti.get("actions"), list):
        acoes, mudou = [], False
        for a in ti["actions"]:
            if isinstance(a, dict) and a.get("name") == "computer" and isinstance(a.get("input"), dict):
                n = ajustar(a["input"], e)
                if n is not None:
                    a, mudou = dict(a, input=n), True
            acoes.append(a)
        novo = dict(ti, actions=acoes) if mudou else None
    elif nome.endswith("__computer"):
        novo = ajustar(ti, e)
    if novo is not None:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": novo}}))
    return 0


if __name__ == "__main__":
    sys.exit(principal())
