# compactacao.py - onde o Claude Code compacta a conversa sozinho (o "ponto"), para o aviso de contexto, a linha de
# status e o raio-x. Segue a documentacao (code.claude.com/docs/en/model-config, "Default auto-compact thresholds" e
# "Set the auto-compact window"):
# - a janela da compactacao vem do CLAUDE_CODE_AUTO_COMPACT_WINDOW (100 mil a 1 milhao); senao, do modelSettings do
#   modelo ou do autoCompactWindow nos settings.json (local, projeto e usuario, nessa ordem); senao, do padrao "auto";
# - o "auto" e de 400 mil nos modelos de 1 milhao nativo (Fable, Sonnet 5 em diante, Haiku 5.5, Opus 4.7 em diante),
#   da versao 2.1.334 em diante; antes, 1 milhao. O CLAUDE_AUTOCOMPACT_PCT_OVERRIDE volta a janela padrao para 1 milhao;
# - o ponto e a janela util (janela - 20 mil de reserva de saida) menos 13 mil, ou a porcentagem do ajuste sobre a janela
#   util, o que for menor: 367 mil no "auto", 967 mil em 1 milhao, 392 mil com o ajuste de 40% (medido nas compactacoes).
# Nao ve o --autocompact nem os casos em que o Claude Code aumenta a janela da conversa (retomar uma conversa que ja
# passou de 400 mil, mais de 180 mil de prompt de sistema e ferramentas): ai o ponto real fica depois.
import json
import os
import re
from pathlib import Path

MILHAO = 1_000_000
AUTO_1M = 400_000    # janela "auto" nos modelos de 1 milhao nativo
RESERVA = 20_000     # reserva de saida
FOLGA = 13_000
PONTO_AUTO = AUTO_1M - RESERVA - FOLGA   # 367 mil
VERSAO_AUTO = (2, 1, 334)
NATIVO_1M = re.compile(r"fable|opus-(4-[7-9]|[5-9])|sonnet-[5-9]|haiku-(5-[5-9]|[6-9])")


def porcentagem(env):
    """CLAUDE_AUTOCOMPACT_PCT_OVERRIDE (de 1 a 100) ou None."""
    try:
        v = float(str(env.get("CLAUDE_AUTOCOMPACT_PCT_OVERRIDE") or "").strip())
    except ValueError:
        return None
    return v if 0 < v <= 100 else None


def tokens(valor):
    """Tamanho escrito como 200000, "200k" ou "1M"; None se nao for um tamanho."""
    if isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float)):
        return int(valor)
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([kKmM]?)\s*", str(valor or ""))
    if not m:
        return None
    return int(float(m.group(1)) * {"": 1, "k": 1_000, "m": MILHAO}[m.group(2).lower()])


def versao_com_auto(versao):
    """True se a versao do Claude Code ja tem o "auto" de 400 mil, ou se nao da para saber a versao."""
    nums = re.findall(r"\d+", str(versao or ""))[:3]
    return len(nums) < 3 or tuple(int(n) for n in nums) >= VERSAO_AUTO


def mesmo_modelo(nome, modelo):
    """O Claude Code casa o nome salvo com o mesmo modelo com data no fim ou com [1m]."""
    limpa = lambda s: re.sub(r"-\d{8}$", "", re.sub(r"\[1m\]$", "", str(s).strip().lower()))
    return limpa(nome) == limpa(modelo)


def settings(cwd=None, usuario=None, env=None):
    """Os settings.json que valem, do mais forte para o mais fraco: o local e o do projeto (na pasta cwd) e o do usuario."""
    env = os.environ if env is None else env
    caminhos = [Path(cwd) / ".claude" / "settings.local.json", Path(cwd) / ".claude" / "settings.json"] if cwd else []
    caminhos.append(Path(usuario) if usuario else
                    Path(env.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "settings.json")
    lidos = []
    for c in caminhos:
        try:
            d = json.loads(c.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if isinstance(d, dict):
            lidos.append(d)
    return lidos


def janela_salva(modelo, lidos):
    """A janela que os settings.json pedem (tokens ou "auto"), ou None. No mesmo arquivo, a do modelo vale mais."""
    for d in lidos:
        por_modelo = d.get("modelSettings")
        if modelo and isinstance(por_modelo, dict):
            for nome, cfg in por_modelo.items():
                if isinstance(cfg, dict) and "autoCompactWindow" in cfg and mesmo_modelo(nome, modelo):
                    return cfg["autoCompactWindow"]
        if "autoCompactWindow" in d:
            return d["autoCompactWindow"]
    return None


def ponto(modelo=None, versao=None, janela_modelo=MILHAO, cwd=None, env=None, usuario=None):
    """Tokens de contexto em que o Claude Code compacta sozinho. Modelo e versao desconhecidos contam como os atuais."""
    env = os.environ if env is None else env
    pct = porcentagem(env)
    janela = None
    n = tokens(env.get("CLAUDE_CODE_AUTO_COMPACT_WINDOW"))
    if n is not None:
        janela = min(max(n, 100_000), MILHAO)
    if janela is None:
        salva = janela_salva(modelo, settings(cwd, usuario, env))
        n = None if salva == "auto" else tokens(salva)
        if n is not None and n >= 100_000:
            janela = n
    if janela is None:  # o "auto"
        nativo = not modelo or bool(NATIVO_1M.search(str(modelo).lower()))
        janela = AUTO_1M if nativo and versao_com_auto(versao) and pct is None else MILHAO
    util = min(janela, janela_modelo) - RESERVA
    return int(min(util * pct / 100, util - FOLGA)) if pct else util - FOLGA
