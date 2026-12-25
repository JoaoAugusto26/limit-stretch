# regras.py - hook SessionStart: poe no comeco da sessao as preferencias de economia (umas 400 palavras, lidas do
# cache a cada pedido). Roda de novo depois de /clear e /compact, porque o contexto antigo some.
# Depois de /clear (ou numa sessao nova), se a pasta tem uma passagem recente (.claude/passagem.md, escrita pela
# skill passar-a-limpo), avisa a sessao para le-la: e o que deixa trocar o /compact (pedido caro) pelo /clear.
# Numa sessao aberta por outra, que so compartilha a pasta, o .claude dela e protegido: a skill grava a passagem na
# pasta de dados do plugin (CLAUDE_PLUGIN_DATA/passagens), com a primeira linha "Pasta: <caminho>". Vale a mais recente.
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # o -I tira esta pasta do sys.path
from idioma import tr  # noqa: E402

VALIDADE_PASSAGEM = 48 * 3600  # segundos. De 28/11 a 05/12, 4 das 14 pausas de mais de 1 h passaram de 12 h, e
# so 2 de 48 h (as duas de mais de 3 dias)

REGRAS = tr("""O usuário instalou o plugin LimitStretch para o limite de uso do Claude render mais. O modelo e o esforço continuam como ele escolheu; o objetivo é cortar o desperdício em volta. Preferências dele:
- Cada ida e volta de ferramenta reenvia a conversa inteira. Chamadas que não dependem uma da outra vão juntas numa mensagem só, e várias consultas ao mesmo sistema vão num script ou comando só.
- Ler só o necessário: Grep e Glob antes de Read; arquivo grande com offset e limit; saída de comando com head, tail ou grep. Arquivo ou JSON inteiro não entra no contexto sem motivo.
- Busca ampla (mais de 3 arquivos), log longo ou documentação vão para o subagente limit-stretch:explorador (Haiku), que devolve só o resumo.
- Tarefa mecânica e bem definida (renomear em lote, arquivos repetitivos, o mesmo ajuste em vários lugares) vai para o limit-stretch:operario (Sonnet; troca simples, com `model: haiku`).
- Tarefa longa com itens independentes (fila, plano de vários passos, trabalhar até um teto de uso): cada item vai para o subagente limit-stretch:etapa (mesmo modelo, começa com o contexto pequeno) e volta só o resumo.
- Fora isso, não passe `model` a esses três: o do pedido vale mais que o do arquivo deles, e o explorador deixa de ser Haiku. O pedido diz o objetivo, os arquivos, o critério de pronto e o que devolver, porque eles não veem esta conversa. Confira o relato antes de dar por pronto.
- Texto em vez de imagem: screenshot só quando o visual é o assunto.
- No meio de uma tarefa, trocar de modelo, ligar fast mode ou ligar e desligar servidor MCP invalida o cache e faz reler tudo. Mudar o esforço no Opus 5.5 não invalida.
- O advisor manda a conversa inteira, sem cache, para um modelo mais caro: cada chamada custa como uns 20 pedidos comuns, e mais quanto maior a conversa. Chame-o quando as instruções pedirem, de preferência cedo, com a conversa ainda pequena; numa conversa grande, evite chamadas repetidas.
- Respostas diretas, sem repetir o que já foi dito e sem colar arquivos inteiros.
- Quando o assunto mudar, sugerir /clear (é de graça). Para seguir na mesma tarefa com o contexto limpo, a skill limit-stretch:passar-a-limpo grava a passagem e o /clear substitui o /compact.
- Testes: primeiro só os do que mudou; a bateria inteira no fim.""",
            """The user installed the LimitStretch plugin so Claude's usage limit goes further. The model and effort stay as they chose; the goal is to cut the waste around them. Their preferences:
- Every tool round trip resends the whole conversation. Calls that don't depend on each other go together in a single message, and several queries to the same system go in a single script or command.
- Read only what is needed: Grep and Glob before Read; large files with offset and limit; command output with head, tail or grep. A whole file or JSON doesn't enter the context without a reason.
- Broad searches (more than 3 files), long logs or documentation go to the limit-stretch:explorador subagent (Haiku), which returns only the summary.
- Mechanical, well-defined tasks (batch renames, repetitive files, the same change in several places) go to limit-stretch:operario (Sonnet; simple swaps, with `model: haiku`).
- Long tasks with independent items (a queue, a multi-step plan, working up to a usage cap): each item goes to the limit-stretch:etapa subagent (same model, starts with a small context) and only the summary comes back.
- Otherwise, don't pass `model` to these three: the one in the call wins over the one in their file, and the explorer stops being Haiku. The request states the goal, the files, the done criterion and what to return, because they don't see this conversation. Check the report before calling it done.
- Text instead of images: screenshots only when the visual is the subject.
- In the middle of a task, switching models, turning fast mode on or turning an MCP server on or off invalidates the cache and forces a full reread. Changing the effort on Opus 5.5 doesn't.
- The advisor sends the whole conversation, without cache, to a more expensive model: each call costs about as much as 20 regular requests, and more the larger the conversation. Call it when the instructions ask for it, preferably early, while the conversation is still small; in a large conversation, avoid repeated calls.
- Direct answers, without repeating what has already been said and without pasting whole files.
- When the subject changes, suggest /clear (it's free). To keep going on the same task with a clean context, the limit-stretch:passar-a-limpo skill saves a handoff and /clear replaces /compact.
- Tests: first only the ones for what changed; the full suite at the end.""")

# JSON so em ASCII (os acentos viram á): sai certo em qualquer codificacao do console do Windows.


def mesma_pasta(a, b):
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def passagens(cwd):
    """As passagens desta pasta: a de .claude/ e as da pasta de dados do plugin que dizem ser dela."""
    achadas = [Path(cwd) / ".claude" / "passagem.md"]
    dados = os.environ.get("CLAUDE_PLUGIN_DATA")
    if not dados:
        return achadas
    try:
        arquivos = list((Path(dados) / "passagens").glob("*.md"))
    except OSError:
        return achadas
    for arq in arquivos:
        try:
            with open(arq, encoding="utf-8", errors="replace") as f:
                primeira = f.readline().strip()
        except OSError:
            continue
        if primeira.startswith("Pasta:") and mesma_pasta(primeira[6:].strip().strip("`'\""), cwd):
            achadas.append(arq)
    return achadas


def aviso_passagem():
    try:
        d = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace") or "{}")
    except ValueError:
        return ""
    if not isinstance(d, dict) or d.get("source") not in ("clear", "startup") or not isinstance(d.get("cwd"), str) or not d["cwd"]:
        return ""
    idades = []
    for arq in passagens(d["cwd"]):
        try:
            idades.append((time.time() - arq.stat().st_mtime, arq))
        except OSError:
            pass
    if not idades or min(idades)[0] > VALIDADE_PASSAGEM:
        return ""
    idade, arq = min(idades)
    quando = f"{int(idade // 60)} min" if idade < 5400 else f"{idade / 3600:.0f} h"
    return tr(f"\n\nPassagem de trabalho: uma sessão anterior gravou o estado em {arq} há {quando}. "
              "Se o pedido for continuar, leia esse arquivo antes de qualquer outra coisa e siga do próximo passo "
              "dele, sem reler o projeto inteiro.",
              f"\n\nWork handoff: an earlier session saved its state in {arq} {quando} ago. "
              "If the request is to continue, read that file before anything else and pick up from its next step, "
              "without rereading the whole project.")


print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                         "additionalContext": REGRAS + aviso_passagem()}}))
sys.exit(0)
