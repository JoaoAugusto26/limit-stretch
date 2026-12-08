# statusline.py - a linha de status do promocao-limite: modelo e esforco, uso de 5 h e da semana (com a hora que
# zera), tamanho do contexto e se o cache esta quente. Le o JSON que o Claude Code manda (rate_limits, context_window,
# prompt_cache, effort). O instalar.py liga esta linha no settings.json.
# Campo que falta, vem nulo ou em outro formato some da linha; o resto continua (a linha nunca vira erro).
import datetime
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # o -I tira esta pasta do sys.path
import compactacao  # noqa: E402
from idioma import tr  # noqa: E402

VERDE, AMARELO, VERMELHO, CINZA, FIM = "\033[32m", "\033[33m", "\033[31m", "\033[90m", "\033[0m"


def cor(pct):
    return VERDE if pct < 50 else AMARELO if pct < 80 else VERMELHO


def ponto_compactacao(janela, modelo=None, versao=None, cwd=None):
    """Onde o Claude Code compacta sozinho (regras no compactacao.py): 367 mil no padrao de um modelo de 1 milhao."""
    return compactacao.ponto(modelo, versao, janela, cwd)


def obj(x):
    return x if isinstance(x, dict) else {}


def num(x):
    """float do valor, ou None se nao for numero."""
    if isinstance(x, bool):
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def hora_local(x):
    """'HH:MM' local de um instante em segundos desde 1970 ou em texto ISO ('...Z'); None se nao der."""
    try:
        if num(x) is not None:
            return time.strftime("%H:%M", time.localtime(num(x)))
        t = datetime.datetime.fromisoformat(str(x).replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=datetime.timezone.utc)
        return t.astimezone().strftime("%H:%M")
    except (OverflowError, OSError, ValueError):
        return None


def principal():
    reconf = getattr(sys.stdout, "reconfigure", None)  # so o TextIOWrapper tem; sem ele, segue como esta
    if reconf:
        reconf(encoding="utf-8")
    try:
        d = obj(json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace") or "{}"))
    except ValueError:
        d = {}
    partes = []
    m = d.get("model")
    modelo = (obj(m).get("display_name") or obj(m).get("id")) if isinstance(m, dict) else m
    esforco = obj(d.get("effort")).get("level")
    partes.append(str(modelo or "?") + (f" · {esforco}" if isinstance(esforco, str) and esforco else ""))
    rl = obj(d.get("rate_limits"))
    cinco, semana = obj(rl.get("five_hour")), obj(rl.get("seven_day"))
    p = num(cinco.get("used_percentage"))
    if p is not None:
        zera = hora_local(cinco.get("resets_at")) if cinco.get("resets_at") else None
        partes.append(f"{cor(p)}5h {p:.0f}%{FIM}" + (f"{CINZA} {tr('zera', 'resets')} {zera}{FIM}" if zera else ""))
    p = num(semana.get("used_percentage"))
    if p is not None:
        partes.append(f"{cor(p)}{tr('semana', 'week')} {p:.0f}%{FIM}")
    cw = obj(d.get("context_window"))
    p = num(cw.get("used_percentage"))
    if p is not None:
        janela = num(cw.get("context_window_size")) or 0
        tokens = p * janela / 100
        ws = obj(d.get("workspace")).get("current_dir") or d.get("cwd")
        ponto = ponto_compactacao(janela, obj(m).get("id") if isinstance(m, dict) else m, d.get("version"),
                                  ws if isinstance(ws, str) else None) if janela >= 100_000 else None
        if tokens and ponto:  # "contexto 120/367 mil": a cor sobe conforme chega perto da compactacao automatica
            partes.append(cor(tokens * 100 / ponto)
                          + tr(f"contexto {tokens / 1000:.0f}/{ponto / 1000:.0f} mil",
                               f"context {tokens / 1000:.0f}k/{ponto / 1000:.0f}k") + FIM)
        else:
            partes.append(f"{cor(p * 2)}{tr(f'contexto {tokens / 1000:.0f} mil', f'context {tokens / 1000:.0f}k')}{FIM}"
                          if tokens else tr(f"contexto {p:.0f}%", f"context {p:.0f}%"))
    pc = obj(d.get("prompt_cache"))
    if pc:
        acerto = num(pc.get("hit_ratio"))
        quente = pc.get("warm")
        partes.append(f"{CINZA}cache {tr('quente' if quente else 'frio', 'warm' if quente else 'cold')}"
                      + (f" {acerto * 100:.0f}%" if acerto is not None else "") + FIM)
    print(" │ ".join(partes))
    return 0


if __name__ == "__main__":
    sys.exit(principal())
