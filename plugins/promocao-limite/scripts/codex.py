# codex.py - os hooks da versao do promocao-limite para o OpenAI Codex CLI, num script so:
#   codex.py regras  (SessionStart): as regras de economia no comeco da sessao e, se houver, a passagem recente
#                    (.codex/passagem.md, escrita pela skill passar-a-limpo da versao do Codex)
#   codex.py aviso   (UserPromptSubmit e PostToolUse): aviso de contexto grande, pelo ultimo token_count do rollout
#   codex.py testes  (PreToolUse do Bash, so fora do Windows): a bateria de testes guarda so o fim da saida
# O Claude Code nao passa por aqui: ele usa hooks/hooks.json e os outros scripts. O Codex le hooks/codex.json, porque o
# campo "hooks" do .codex-plugin/plugin.json substitui o hooks/hooks.json padrao (conferido no Codex 0.160.1, 08/12/2026).
# O que o teste real mostrou e este script usa:
# - a entrada traz session_id, turn_id (UserPromptSubmit e PreToolUse), transcript_path (o rollout, em
#   ~/.codex/sessions/AAAA/MM/DD/rollout-*.jsonl), cwd, hook_event_name e, no SessionStart, source;
# - o rollout tem, depois de cada resposta, uma linha event_msg token_count com info.last_token_usage.input_tokens (o
#   pedido inteiro, cache incluido: e o tamanho do contexto) e info.model_context_window (258400 no gpt-6-luna);
# - no Windows o Codex roda o commandWindows no PowerShell, e o modelo tambem usa o PowerShell: a reescrita do comando
#   de teste em sintaxe bash quebraria la, entao ela so vale no Mac e no Linux.
# Entrada estranha nunca vira erro: sem traceback, sem nada no stderr, codigo 0.
import hashlib
import json
import os
import re
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # o -I tira esta pasta do sys.path
from idioma import tr  # noqa: E402

VALIDADE_PASSAGEM = 48 * 3600  # segundos: a mesma validade da passagem do Claude Code (regras.py)
JANELA_PADRAO = 258_400        # janela do gpt-6-luna no teste real; vale quando o token_count nao traz a janela
FRACOES = (0.4, 0.6, 0.8)      # faixas de aviso, em fracao da janela; a ultima e a da compactacao automatica proxima
LONGA = 20                     # chamadas de ferramenta no mesmo turno a partir das quais o aviso fala no meio dele

REGRAS_CODEX = tr("""O usuário instalou o plugin promocao-limite para o limite de uso do Codex render mais. O modelo e o esforço continuam como ele escolheu; o objetivo é cortar o desperdício em volta. Preferências dele:
- Cada pedido ao modelo reenvia a conversa inteira. Comandos que não dependem um do outro vão juntos num comando só, e várias consultas ao mesmo sistema vão num script só.
- Ler só o necessário: rg (ou Select-String no PowerShell) antes de abrir um arquivo; arquivo grande em trechos (sed -n '120,180p'; Get-Content com -TotalCount ou -Tail); saída longa de comando com head, tail ou Select-Object -First/-Last. Arquivo ou JSON inteiro não entra no contexto sem motivo.
- Testes: primeiro só os do que mudou; a bateria inteira no fim, e da saída longa só o fim.
- Texto em vez de imagem: screenshot só quando o visual é o assunto.
- Trocar de modelo no meio de uma tarefa faz reler a conversa inteira sem o desconto do cache.
- Respostas diretas, sem repetir o que já foi dito e sem colar arquivos inteiros.
- Quando o assunto mudar, sugerir /clear. Para seguir na mesma tarefa com o contexto limpo, a skill passar-a-limpo grava a passagem em .codex/passagem.md e o /clear recomeça pequeno, em vez de esperar a compactação automática.""",
                  """The user installed the promocao-limite plugin so the Codex usage limit goes further. The model and effort stay as they chose; the goal is to cut the waste around them. Their preferences:
- Every request to the model resends the whole conversation. Commands that don't depend on each other go together in a single command, and several queries to the same system go in a single script.
- Read only what is needed: rg (or Select-String in PowerShell) before opening a file; large files in chunks (sed -n '120,180p'; Get-Content with -TotalCount or -Tail); long command output with head, tail or Select-Object -First/-Last. A whole file or JSON doesn't enter the context without a reason.
- Tests: first only the ones for what changed; the full suite at the end, and only the end of long output.
- Text instead of images: screenshots only when the visual is the subject.
- Switching models in the middle of a task rereads the whole conversation without the cache discount.
- Direct answers, without repeating what has already been said and without pasting whole files.
- When the subject changes, suggest /clear. To keep going on the same task with a clean context, the passar-a-limpo skill saves a handoff in .codex/passagem.md and /clear starts over small, instead of waiting for automatic compaction.""")

ANTES = tr("Medido na última resposta, antes desta mensagem: se a conversa acabou de ser compactada (ela começa com um "
           "resumo), o número já não vale e não precisa ser repetido ao usuário.",
           "Measured at the last reply, before this message: if the conversation was just compacted (it starts with a "
           "summary), the number no longer holds and doesn't need to be repeated to the user.")

# JSON so em ASCII (os acentos viram á): sai certo em qualquer codificacao do console do Windows.


def ler_entrada():
    """O JSON do stdin (UTF-8), ou None se nao for um objeto."""
    try:
        d = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace") or "{}")
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def texto(v):
    """v se for um texto nao vazio; senao None (caminho 5 abriria o descritor 5)."""
    return v if isinstance(v, str) and v else None


def inteiro(v):
    try:
        return int(v)
    except (TypeError, ValueError, OverflowError):
        return 0


# --- regras (SessionStart) ---

def aviso_passagem(d):
    """Aponta a passagem da pasta (.codex/passagem.md) se ela tiver menos de 48 h. Depois de uma compactacao nao: o
    resumo ja tem o estado (como no Claude Code)."""
    cwd = texto(d.get("cwd"))
    if not cwd or d.get("source") == "compact":
        return ""
    arq = os.path.join(cwd, ".codex", "passagem.md")
    try:
        if not os.path.isfile(arq):
            return ""
        idade = max(0.0, time.time() - os.stat(arq).st_mtime)
    except (OSError, ValueError):
        return ""
    if idade > VALIDADE_PASSAGEM:
        return ""
    quando = f"{int(idade // 60)} min" if idade < 5400 else f"{idade / 3600:.0f} h"
    return tr(f"\n\nPassagem de trabalho: uma sessão anterior gravou o estado em {arq} há {quando}. "
              "Se o pedido for continuar, leia esse arquivo antes de qualquer outra coisa e siga do próximo passo "
              "dele, sem reler o projeto inteiro.",
              f"\n\nWork handoff: an earlier session saved its state in {arq} {quando} ago. "
              "If the request is to continue, read that file before anything else and pick up from its next step, "
              "without rereading the whole project.")


def regras(d):
    """As regras sempre saem; a passagem, so com um cwd que preste."""
    return {"hookSpecificOutput": {"hookEventName": "SessionStart",
                                   "additionalContext": REGRAS_CODEX + (aviso_passagem(d) if d else "")}}


# --- aviso (UserPromptSubmit e PostToolUse) ---

def ultimo_token_count(rollout, fim=1_500_000):
    """(tokens do contexto, janela) do ultimo token_count do rollout que traz o uso, lendo so os ultimos fim bytes;
    (0, 0) se nao achar. O primeiro token_count de uma sessao pode vir com info null: esse e pulado."""
    try:
        with open(rollout, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - fim))
            linhas = f.read().decode("utf-8", errors="replace").splitlines()
    except (OSError, ValueError, TypeError):
        return 0, 0
    for linha in reversed(linhas):
        if "token_count" not in linha:
            continue
        try:
            d = json.loads(linha)
        except ValueError:
            continue
        p = d.get("payload") if isinstance(d, dict) and d.get("type") == "event_msg" else None
        info = p.get("info") if isinstance(p, dict) and p.get("type") == "token_count" else None
        uso = info.get("last_token_usage") if isinstance(info, dict) else None
        ctx = uso.get("input_tokens") if isinstance(uso, dict) else None
        if isinstance(ctx, bool) or not isinstance(ctx, (int, float)) or ctx <= 0:
            continue
        janela = info.get("model_context_window")
        if isinstance(janela, bool) or not isinstance(janela, (int, float)) or janela <= 0:
            janela = JANELA_PADRAO
        return int(ctx), int(janela)
    return 0, 0


def faixas_da(janela):
    """As faixas de aviso (40%, 60% e 80% da janela, arredondadas para mil)."""
    return [round(janela * f / 1000) * 1000 for f in FRACOES]


def tamanho(ctx, janela):
    """'X mil tokens (Y% da janela de Z mil)' na lingua escolhida."""
    mil, pct, jan = ctx // 1000, round(ctx * 100 / janela), janela // 1000
    return tr(f"{mil} mil tokens ({pct}% da janela de {jan} mil)", f"{mil}k tokens ({pct}% of the {jan}k window)")


def ler_estado(caminho):
    try:
        with open(caminho) as f:
            e = json.loads(f.read())
    except (OSError, ValueError):
        return {}
    return e if isinstance(e, dict) else {}


def gravar_estado(caminho, estado):
    try:
        with open(caminho, "w") as f:
            f.write(json.dumps(estado))
    except OSError:
        pass


def aviso_no_meio(d, caminho):
    """PostToolUse: no turno longo, a partir da LONGA-esima chamada de ferramenta, avisa uma vez por faixa (estado
    proprio, para nao engolir o aviso da proxima mensagem). O turno recomeca quando o turn_id muda e a cada mensagem do
    usuario (o teste real so viu o turn_id no UserPromptSubmit, no PreToolUse e no Stop)."""
    e = ler_estado(caminho)
    turno = texto(d.get("turn_id"))
    chamadas, avisada = inteiro(e.get("chamadas")), inteiro(e.get("avisada"))
    if turno and turno != e.get("turno"):
        chamadas = 0
    chamadas += 1
    rollout = texto(d.get("transcript_path"))
    saida = None
    if chamadas >= LONGA and rollout:
        ctx, janela = ultimo_token_count(rollout, 300_000)
        if not ctx:  # resultado de ferramenta grande no fim: procura mais para tras
            ctx, janela = ultimo_token_count(rollout)
        if ctx:
            faixas = faixas_da(janela)
            faixa = max([f for f in faixas if ctx >= f], default=0)
            if faixa < avisada:  # compactou no meio do turno: volta a avisar quando crescer de novo
                avisada = faixa
            elif faixa > avisada:
                tam, perto = tamanho(ctx, janela), faixa == faixas[-1]
                saida = {"systemMessage": tr(
                             f"Contexto com {tam} no meio de uma tarefa longa"
                             + (", perto da compactação automática" if perto else "") + ": cada pedido relê tudo isso.",
                             f"Context at {tam} in the middle of a long task"
                             + (", close to automatic compaction" if perto else "") + ": every request rereads all of it."),
                         "hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": tr(
                             f"O contexto desta sessão está em {tam} no meio de uma tarefa longa ({chamadas} chamadas de "
                             "ferramenta neste turno" + ("; perto da compactação automática" if perto else "")
                             + "), e cada pedido relê tudo isso. Se ainda falta muito, divida a tarefa em etapas menores: "
                             "termine a etapa atual e, com o usuário por perto, sugira passar a limpo (skill "
                             "passar-a-limpo) e /clear antes da próxima, para ela começar com o contexto pequeno.",
                             f"This session's context is at {tam} in the middle of a long task ({chamadas} tool calls in "
                             "this turn" + ("; close to automatic compaction" if perto else "")
                             + "), and every request rereads all of it. If much is still left, split the task into "
                             "smaller steps: finish the current step and, with the user around, suggest a handoff "
                             "(passar-a-limpo skill) and /clear before the next one, so it starts with a small context.")}}
                avisada = faixa
    gravar_estado(caminho, {"turno": turno or e.get("turno"), "chamadas": chamadas, "avisada": avisada})
    return saida


def aviso(d):
    """UserPromptSubmit: avisa uma vez por faixa por sessao; se o contexto encolher (compactou), volta a avisar."""
    if d is None:
        return None
    estado = os.path.join(tempfile.gettempdir(), "promocao-limite-codex-"
                          + hashlib.sha1(str(d.get("session_id")).encode()).hexdigest()[:16])
    if d.get("hook_event_name") == "PostToolUse":
        return aviso_no_meio(d, estado + "-meio")
    meio = ler_estado(estado + "-meio")  # mensagem nova: o turno recomeca
    gravar_estado(estado + "-meio", {"turno": texto(d.get("turn_id")), "chamadas": 0, "avisada": inteiro(meio.get("avisada"))})
    rollout = texto(d.get("transcript_path"))
    ctx, janela = ultimo_token_count(rollout) if rollout else (0, 0)
    if not ctx:
        return None
    faixas = faixas_da(janela)
    faixa = max([f for f in faixas if ctx >= f], default=0)
    avisada = inteiro(ler_estado(estado).get("avisada"))
    if faixa < avisada:  # o contexto encolheu (compactou): volta a avisar a partir daqui
        avisada = faixa
    saida = None
    if faixa > avisada:
        tam = tamanho(ctx, janela)
        if faixa == faixas[-1]:
            # Perto da compactacao automatica: passar a limpo agora e dar /clear recomeca pequeno, em vez de seguir
            # crescendo ate o resumo automatico (que perde detalhe).
            usuario = tr(f"Contexto com {tam}: perto da compactação automática. Se a tarefa continua, a skill "
                         "passar-a-limpo grava o estado agora e o /clear recomeça com o contexto pequeno, sem esperar o "
                         "resumo automático, que perde detalhe. Assunto novo? /clear.",
                         f"Context at {tam}: close to automatic compaction. If the task goes on, the passar-a-limpo "
                         "skill saves the state now and /clear starts over with a small context, without waiting for "
                         "the automatic summary, which loses detail. New subject? /clear.")
            modelo = tr(f"O contexto desta sessão está em {tam}, perto da compactação automática. " + ANTES
                        + " Se a tarefa for continuar, sugira ao usuário em uma linha passar a limpo (skill passar-a-limpo) "
                        "e dar /clear antes da compactação; se o pedido novo não depender desta conversa, sugira só o "
                        "/clear.",
                        f"This session's context is at {tam}, close to automatic compaction. " + ANTES
                        + " If the task will continue, suggest to the user in one line saving a handoff (passar-a-limpo "
                        "skill) and running /clear before compaction; if the new request doesn't depend on this "
                        "conversation, suggest just /clear.")
        else:
            usuario = tr(f"Contexto com {tam}: cada mensagem relê tudo isso e gasta o limite. Assunto novo? /clear. "
                         "Mesmo assunto? A skill passar-a-limpo grava o estado e o /clear recomeça com o contexto pequeno.",
                         f"Context at {tam}: every message rereads all of it and uses up the limit. New subject? /clear. "
                         "Same subject? The passar-a-limpo skill saves the state and /clear starts over with a small "
                         "context.")
            modelo = tr(f"O contexto desta sessão está em {tam}. " + ANTES + " Se o pedido novo não depender desta "
                        "conversa, vale sugerir /clear ao usuário em uma linha.",
                        f"This session's context is at {tam}. " + ANTES + " If the new request doesn't depend on this "
                        "conversation, it's worth suggesting /clear to the user in one line.")
        saida = {"systemMessage": usuario,
                 "hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": modelo}}
        avisada = faixa
    gravar_estado(estado, {"avisada": avisada})
    return saida


# --- testes (PreToolUse do Bash) ---

def reescrever(ti):
    """O tool_input com o comando de teste reescrito para guardar so o fim da saida, como o encurtar_testes.py do Claude
    Code (mesmo regex, mesmas excecoes, mesmo comando); None se o comando nao for de teste."""
    from encurtar_testes import TESTES  # so define o regex e a funcao: importar nao roda nada
    if not isinstance(ti, dict) or not isinstance(ti.get("command"), str):
        return None
    cmd = ti["command"]
    if not TESTES.search(cmd) or re.search(r"[|>;]|&&|\btail\b|\bhead\b", cmd) or ti.get("run_in_background"):
        return None
    try:
        linhas = max(1, int(os.environ.get("PROMOCAO_TESTES_LINHAS", "150")))
    except ValueError:
        linhas = 150
    return dict(ti, command=f"set -o pipefail; ( {cmd} ) 2>&1 | tail -n {linhas}")


def testes(d, windows=os.name == "nt"):
    """No Windows o shell do Codex e o PowerShell, onde a reescrita em bash quebraria: la nao mexe."""
    if windows or d is None:
        return None
    novo = reescrever(d.get("tool_input"))
    if novo is None:
        return None
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow", "updatedInput": novo}}


def principal(argv):
    acao = {"regras": regras, "aviso": aviso, "testes": testes}.get(argv[1] if len(argv) > 1 else "")
    d = ler_entrada()
    saida = acao(d) if acao else None
    if saida:
        print(json.dumps(saida))
    return 0


if __name__ == "__main__":
    try:
        principal(sys.argv)
    except Exception:  # ultima defesa: erro de hook nunca chega a tela do usuario
        pass
    sys.exit(0)
