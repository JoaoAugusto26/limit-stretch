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
# Tambem roda no PostToolUse, para o turno longo: de 30/11 a 07/12, 6 turnos com 100 ou mais pedidos (trabalho
# sozinho ate um teto de uso) levaram 57% do custo, e o aviso da mensagem do usuario so falou 1 vez dentro deles. No
# meio do turno, a partir da LONGA-esima chamada de ferramenta, avisa uma vez por faixa (com estado proprio, para nao
# engolir o aviso da proxima mensagem) e sugere mandar o que for independente para subagentes.
import datetime
import hashlib
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # o -I tira esta pasta do sys.path
import compactacao  # noqa: E402
from idioma import tr  # noqa: E402

FAIXAS = [150_000, 300_000, 500_000, 750_000]
PERTO = 0.8          # aviso de compactacao proxima: 80% do ponto. Com o ponto em 367 mil (o padrao), as faixas de 300,
                     # 500 e 750 mil nunca chegam; no lugar delas vem uma so, perto de 293 mil.
CACHE_MIN = 60       # validade do cache da conversa na assinatura (minutos)
CACHE_AVISO = 150_000  # abaixo disso, reler sem cache custa pouco: nao vale o aviso
JANELA_GRANDE = 200_000  # o hook nao sabe a janela: acima disto ela e a de 1 milhao, e o ponto citado vale
ANTES = tr("Medido antes desta mensagem: se a conversa acabou de ser compactada (ela começa com um resumo), o número "
           "já não vale e não precisa ser repetido ao usuário.",
           "Measured before this message: if the conversation was just compacted (it starts with a summary), the number "
           "no longer holds and doesn't need to be repeated to the user.")
LONGA = 20           # chamadas de ferramenta no mesmo turno a partir das quais o aviso fala no meio dele


def ultima_resposta(transcricao, fim=1_500_000):
    """(tokens do ultimo pedido, hora UTC da ultima resposta, modelo, versao do Claude Code) do fim da transcricao
    (os ultimos fim bytes); (0, None, None, None) se nao achar."""
    try:
        with open(transcricao, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - fim))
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


def ler_meio(caminho):
    """(chamadas de ferramenta neste turno, faixa ja avisada no meio de um turno) do estado do PostToolUse."""
    try:
        with open(caminho) as f:
            e = json.loads(f.read())
        return int(e.get("chamadas", 0)), int(e.get("avisada", 0))
    except (OSError, ValueError, AttributeError, TypeError):
        return 0, 0


def gravar_meio(caminho, chamadas, avisada):
    try:
        with open(caminho, "w") as f:
            f.write(json.dumps({"chamadas": chamadas, "avisada": avisada}))
    except OSError:
        pass


def aviso_no_meio(d, estado):
    """PostToolUse: no turno longo, avisa uma vez por faixa e sugere subagentes. Antes da LONGA-esima chamada nem le a
    transcricao. Chamada de dentro de um subagente nao conta: o contexto dele nao e o da conversa."""
    transcricao = str(d.get("transcript_path") or "")
    if d.get("agent_id") or "subagents" in transcricao.replace("\\", "/").split("/"):
        return 0
    chamadas, avisada = ler_meio(estado)
    chamadas += 1
    if chamadas >= LONGA:
        ctx, _, modelo, versao = ultima_resposta(transcricao, 300_000)
        if not ctx:  # resultado de ferramenta grande no fim: procura mais para tras
            ctx, _, modelo, versao = ultima_resposta(transcricao)
        if ctx:
            ponto = ponto_compactacao(modelo, versao, d.get("cwd") if isinstance(d.get("cwd"), str) else None)
            faixa = max([f for f in faixas_do(ponto)[0] if ctx >= f], default=0)
            if faixa < avisada:  # compactou no meio do turno: volta a avisar quando crescer de novo
                avisada = faixa
            elif faixa > avisada:
                mil = ctx // 1000
                onde = (tr(f"o Claude Code compacta sozinho perto de {ponto // 1000} mil",
                           f"Claude Code auto-compacts near {ponto // 1000}k") if JANELA_GRANDE <= ctx < ponto else "")
                print(json.dumps({"systemMessage": tr(
                                      f"Contexto com {mil} mil tokens no meio de uma tarefa longa"
                                      + (f" ({onde})" if onde else "") + ": cada pedido relê tudo isso.",
                                      f"Context at {mil}k tokens in the middle of a long task"
                                      + (f" ({onde})" if onde else "") + ": every request rereads all of it."),
                                  "hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": tr(
                                      f"O contexto desta sessão está em {mil} mil tokens no meio de uma tarefa longa "
                                      f"({chamadas} chamadas de ferramenta neste turno" + (f"; {onde}" if onde else "")
                                      + "), e cada pedido relê tudo isso. "
                                      "Se ainda falta muito, mande cada item independente para o subagente "
                                      "promocao-limite:etapa (mesmo modelo, começa com o contexto pequeno; busca e "
                                      "leitura ampla vão para o promocao-limite:explorador): eles "
                                      "trabalham com o contexto pequeno e devolvem só o resumo. Com o usuário por perto, "
                                      "sugira passar a limpo e /clear entre as etapas.",
                                      f"This session's context is at {mil}k tokens in the middle of a long task "
                                      f"({chamadas} tool calls in this turn" + (f"; {onde}" if onde else "")
                                      + "), and every request rereads all of it. "
                                      "If much is still left, send each independent item to the "
                                      "promocao-limite:etapa subagent (same model, starts with a small context; searches "
                                      "and broad reading go to promocao-limite:explorador): they "
                                      "work with a small context and return only the summary. With the user around, "
                                      "suggest a handoff (passar-a-limpo) and /clear between the steps.")}}))
                avisada = faixa
    gravar_meio(estado, chamadas, avisada)
    return 0


def principal():
    try:
        d = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace") or "{}")
    except ValueError:
        return 0
    if not isinstance(d, dict):
        return 0
    estado = os.path.join(tempfile.gettempdir(), "promocao-limite-contexto-"
                          + hashlib.sha1(str(d.get("session_id")).encode()).hexdigest()[:16])
    if d.get("hook_event_name") == "PostToolUse":
        return aviso_no_meio(d, estado + "-meio")
    gravar_meio(estado + "-meio", 0, ler_meio(estado + "-meio")[1])  # mensagem nova: o turno recomeca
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
        frio = tr(f"Faz {horas} desde a última resposta: o cache desta conversa expirou. Se o Claude Code não compactar "
                  f"sozinho (com o resumo feito enquanto você estava fora), esta mensagem relê {mil} mil tokens sem "
                  "desconto. Assunto novo sai bem mais barato com /clear ou numa sessão nova.",
                  f"It's been {horas} since the last reply: this conversation's cache has expired. Unless Claude Code "
                  f"auto-compacts (with a summary made while you were away), this message rereads {mil}k tokens at "
                  "full price. A new subject is much cheaper with /clear or in a new session.")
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
        contexto_claude.append(tr(f"O cache da conversa expirou (mais de 1 hora parada), com {mil} mil tokens de contexto. "
                                  + ANTES + " Se o pedido for de outro assunto, sugira /clear ou uma sessão nova em uma "
                                  "linha, antes de começar.",
                                  f"The conversation cache expired (idle for more than 1 hour), with {mil}k tokens of "
                                  "context. " + ANTES + " If the request is about another subject, suggest /clear or a "
                                  "new session in one line, before starting."))
    elif faixa > avisada and faixa == perto:
        # Perto da compactacao automatica: passar a limpo agora e dar /clear recomeca pequeno, em vez de seguir crescendo
        # ate o resumo automatico (que perde detalhe).
        avisos.append(tr(f"Contexto com {mil} mil tokens: o Claude Code compacta sozinho perto de {ponto // 1000} mil. "
                         "Se a tarefa continua, a skill passar-a-limpo grava o estado agora e o /clear recomeça com o "
                         "contexto pequeno, sem esperar o resumo automático, que perde detalhe. Assunto novo? /clear (de "
                         "graça). Vai parar por mais de 1 h? Passe a limpo antes: na volta, a conversa reescreveria o "
                         "cache inteiro, a 2x o preço.",
                         f"Context at {mil}k tokens: Claude Code auto-compacts near {ponto // 1000}k. "
                         "If the task goes on, the passar-a-limpo skill saves the state now and /clear starts over with a "
                         "small context, without waiting for the automatic summary, which loses detail. New subject? "
                         "/clear (free). Stepping away for more than 1 h? Save a handoff first: on your return, the "
                         "conversation would rewrite the whole cache, at 2x the price."))
        contexto_claude.append(tr(f"O contexto desta sessão está em {mil} mil tokens, perto da compactação automática "
                                  f"({ponto // 1000} mil). " + ANTES + " Se a tarefa for continuar, sugira ao usuário em "
                                  "uma linha passar a limpo (skill promocao-limite:passar-a-limpo) e dar /clear antes da "
                                  "compactação; se o pedido novo não depender desta conversa, sugira só o /clear.",
                                  f"This session's context is at {mil}k tokens, close to automatic compaction "
                                  f"({ponto // 1000}k). " + ANTES + " If the task will continue, suggest to the user in "
                                  "one line saving a handoff (skill promocao-limite:passar-a-limpo) and running /clear "
                                  "before compaction; if the new request doesn't depend on this conversation, suggest "
                                  "just /clear."))
        avisada = faixa
    elif faixa > avisada:
        avisos.append(tr(f"Contexto com {mil} mil tokens: cada mensagem relê tudo isso e gasta o limite"
                         + (f" (o Claude Code compacta sozinho perto de {ponto // 1000} mil)" if JANELA_GRANDE <= ctx < ponto else "")
                         + ". Assunto novo? /clear (de graça). Mesmo assunto? A skill passar-a-limpo grava o estado e o "
                         "/clear substitui o /compact. Vai parar por mais de 1 h? Passe a limpo antes: na volta, a conversa "
                         "reescreveria o cache inteiro, a 2x o preço.",
                         f"Context at {mil}k tokens: every message rereads all of it and uses up the limit"
                         + (f" (Claude Code auto-compacts near {ponto // 1000}k)" if JANELA_GRANDE <= ctx < ponto else "")
                         + ". New subject? /clear (free). Same subject? The passar-a-limpo skill saves the state and "
                         "/clear replaces /compact. Stepping away for more than 1 h? Save a handoff first: on your return, "
                         "the conversation would rewrite the whole cache, at 2x the price."))
        contexto_claude.append(tr(f"O contexto desta sessão está em {mil} mil tokens. " + ANTES + " Se o pedido novo não "
                                  "depender desta conversa, vale sugerir /clear ao usuário em uma linha.",
                                  f"This session's context is at {mil}k tokens. " + ANTES + " If the new request doesn't "
                                  "depend on this conversation, it's worth suggesting /clear to the user in one line."))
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
