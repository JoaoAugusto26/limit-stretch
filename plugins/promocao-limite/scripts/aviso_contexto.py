# aviso_contexto.py - hook UserPromptSubmit: quando o contexto da sessao passa de 150, 300, 500 ou 750 mil tokens,
# avisa uma vez em cada faixa; a ultima vira o aviso de compactacao proxima, em 80% do ponto onde o Claude Code
# compacta sozinho (293 mil no padrao, que compacta perto de 367 mil; o ponto vem do compactacao.py). Cada pedido rele o contexto inteiro, entao uma sessao longa gasta o limite mesmo com
# perguntas curtas; /clear e de graca e /compact encolhe. O tamanho sai do "usage" da ultima resposta na transcricao.
# Tambem avisa do cache frio: o cache da conversa dura 1 hora na assinatura; voltar depois disso a uma conversa grande
# faz a proxima mensagem reler tudo sem o desconto do cache (PROMOCAO_CACHE_MIN muda os 60 minutos).
# O hook roda antes de o Claude Code compactar. Na volta de uma pausa, ele pode compactar com um resumo feito enquanto o
# usuario estava fora ("idleCompaction"): medido em 28/11, foram 17 de 49 voltas a conversas grandes, da versao
# 2.1.321 em diante. Por isso o aviso de cache frio diz "se nao compactar", e o da faixa espera a proxima mensagem,
# quando o tamanho ja e o de depois.
# Numa resposta com o advisor, o topo do "usage" soma duas leituras (28/11: 219 mil para um contexto de 112 mil); o
# tamanho vem da ultima iteracao do modelo principal.
import datetime
import hashlib
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # o -I tira esta pasta do sys.path
import compactacao  # noqa: E402

FAIXAS = [150_000, 300_000, 500_000, 750_000]
PERTO = 0.8          # aviso de compactacao proxima: 80% do ponto. Com o ponto em 367 mil (o padrao), as faixas de 300,
                     # 500 e 750 mil nunca chegam; no lugar delas vem uma so, perto de 293 mil.
CACHE_MIN = 60       # validade do cache da conversa na assinatura (minutos)
CACHE_AVISO = 150_000  # abaixo disso, reler sem cache custa pouco: nao vale o aviso
JANELA_GRANDE = 200_000  # o hook nao sabe a janela: acima disto ela e a de 1 milhao, e o ponto citado vale
ANTES = ("Medido antes desta mensagem: se a conversa acabou de ser compactada (ela começa com um resumo), o número "
         "já não vale e não precisa ser repetido ao usuário.")


def ultima_resposta(transcricao):
    """(tokens do ultimo pedido, hora UTC da ultima resposta, modelo, versao do Claude Code) do fim da transcricao;
    (0, None, None, None) se nao achar."""
    try:
        with open(transcricao, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 1_500_000))
            linhas = f.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return 0, None, None, None
    for linha in reversed(linhas):
        if '"usage"' not in linha:
            continue
        try:
            d = json.loads(linha)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        u = (d.get("message") or {}).get("usage") or {}
        try:
            # Resposta que chamou o advisor (ou outra ferramenta do servidor) tem varias iteracoes, e o topo do "usage"
            # soma as leituras de todas. O tamanho do contexto e o da ultima iteracao do modelo principal.
            its = u.get("iterations")
            its = [i for i in its if isinstance(i, dict) and i.get("type") == "message"] if isinstance(its, list) else []
            u = its[-1] if its else u
            total = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        except (AttributeError, TypeError, ValueError):
            continue
        if total:
            try:
                quando = datetime.datetime.fromisoformat(str(d.get("timestamp")).replace("Z", "+00:00"))
            except ValueError:
                quando = None
            if quando and quando.tzinfo is None:
                quando = quando.replace(tzinfo=datetime.timezone.utc)
            modelo = (d.get("message") or {}).get("model")
            return total, quando, modelo if isinstance(modelo, str) else None, d.get("version")
    return 0, None, None, None


def contexto_atual(transcricao):
    """Tokens do ultimo pedido (entrada + cache lido + cache escrito), lendo so o fim do arquivo."""
    return ultima_resposta(transcricao)[0]


def ponto_compactacao(modelo=None, versao=None, cwd=None):
    """Onde o Claude Code compacta sozinho (o hook nao sabe a janela do modelo: conta a de 1 milhao)."""
    return compactacao.ponto(modelo, versao, cwd=cwd)


def faixas_do(ponto):
    """(faixas de aviso, faixa da compactacao proxima ou None). As faixas fixas que ficam a menos de 50 mil do aviso de
    compactacao proxima saem. Com o ponto perto de 200 mil ou menos, o hook nao sabe se a janela e de 200 mil (onde o
    ponto seria outro): ficam as faixas fixas, sem o aviso de compactacao."""
    perto = int(ponto * PERTO)
    if perto < JANELA_GRANDE:
        return FAIXAS, None
    return sorted([f for f in FAIXAS if f <= perto - 50_000] + [perto]), perto


def principal():
    try:
        d = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace") or "{}")
    except ValueError:
        return 0
    if not isinstance(d, dict):
        return 0
    ctx, quando, modelo, versao = ultima_resposta(str(d.get("transcript_path") or ""))
    if not ctx:
        return 0
    try:
        validade = int(os.environ.get("PROMOCAO_CACHE_MIN", CACHE_MIN))
    except ValueError:
        validade = CACHE_MIN
    parado = ((datetime.datetime.now(datetime.timezone.utc) - quando).total_seconds() / 60) if quando else 0
    mil = ctx // 1000
    frio = None
    if quando and parado > validade and ctx >= CACHE_AVISO:
        horas = f"{parado / 60:.0f} h" if parado >= 90 else f"{parado:.0f} min"
        frio = (f"Faz {horas} desde a última resposta: o cache desta conversa expirou. Se o Claude Code não compactar "
                f"sozinho (com o resumo feito enquanto você estava fora), esta mensagem relê {mil} mil tokens sem "
                "desconto. Assunto novo sai bem mais barato com /clear ou numa sessão nova.")
    estado = os.path.join(tempfile.gettempdir(), "promocao-limite-contexto-"
                          + hashlib.sha1(str(d.get("session_id")).encode()).hexdigest()[:16])
    try:
        avisada = int(open(estado).read() or 0)
    except (OSError, ValueError):
        avisada = 0
    ponto = ponto_compactacao(modelo, versao, d.get("cwd") if isinstance(d.get("cwd"), str) else None)
    faixas, perto = faixas_do(ponto)
    faixa = max([f for f in faixas if ctx >= f], default=0)
    if faixa < avisada:  # o contexto encolheu (compactou): volta a avisar a partir daqui
        avisada = faixa
    avisos, contexto_claude = [], []
    if frio:
        # Na volta da pausa, so o aviso do cache. O da faixa fica para a proxima mensagem: se o Claude Code compactar
        # agora, o tamanho medido aqui ja nao vale.
        avisos.append(frio)
        contexto_claude.append(f"O cache da conversa expirou (mais de 1 hora parada), com {mil} mil tokens de contexto. "
                               + ANTES + " Se o pedido for de outro assunto, sugira /clear ou uma sessão nova em uma "
                               "linha, antes de começar.")
    elif faixa > avisada and faixa == perto:
        # Perto da compactacao automatica: passar a limpo agora e dar /clear recomeca pequeno, em vez de seguir crescendo
        # ate o resumo automatico (que perde detalhe).
        avisos.append(f"Contexto com {mil} mil tokens: o Claude Code compacta sozinho perto de {ponto // 1000} mil. "
                      "Se a tarefa continua, a skill passar-a-limpo grava o estado agora e o /clear recomeça com o "
                      "contexto pequeno, sem esperar o resumo automático, que perde detalhe. Assunto novo? /clear (de "
                      "graça). Vai parar por mais de 1 h? Passe a limpo antes: na volta, a conversa reescreveria o "
                      "cache inteiro, a 2x o preço.")
        contexto_claude.append(f"O contexto desta sessão está em {mil} mil tokens, perto da compactação automática "
                               f"({ponto // 1000} mil). " + ANTES + " Se a tarefa for continuar, sugira ao usuário em "
                               "uma linha passar a limpo (skill promocao-limite:passar-a-limpo) e dar /clear antes da "
                               "compactação; se o pedido novo não depender desta conversa, sugira só o /clear.")
        avisada = faixa
    elif faixa > avisada:
        avisos.append(f"Contexto com {mil} mil tokens: cada mensagem relê tudo isso e gasta o limite"
                      + (f" (o Claude Code compacta sozinho perto de {ponto // 1000} mil)" if JANELA_GRANDE <= ctx < ponto else "")
                      + ". Assunto novo? /clear (de graça). Mesmo assunto? A skill passar-a-limpo grava o estado e o "
                      "/clear substitui o /compact. Vai parar por mais de 1 h? Passe a limpo antes: na volta, a conversa "
                      "reescreveria o cache inteiro, a 2x o preço.")
        contexto_claude.append(f"O contexto desta sessão está em {mil} mil tokens. " + ANTES + " Se o pedido novo não "
                               "depender desta conversa, vale sugerir /clear ao usuário em uma linha.")
        avisada = faixa
    if avisos:
        print(json.dumps({"systemMessage": " ".join(avisos), "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit", "additionalContext": " ".join(contexto_claude)}}))
    try:
        with open(estado, "w") as f:
            f.write(str(avisada))
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(principal())
