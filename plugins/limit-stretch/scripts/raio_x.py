# raio_x.py - para onde foi o uso: le as conversas salvas do Claude Code e mostra os tokens relidos, as sessoes mais
# caras, os maiores resultados de ferramenta, as imagens e os pedidos por modelo, com recomendacoes.
# Tambem estima o peso de cada tipo de token pelo preco da API (cache lido, cache escrito, saida), conta as vezes que
# o cache foi reescrito inteiro (e por que) e simula quanto compactar mais cedo teria economizado.
# Uso: py -3 raio_x.py [--dias 7] [--projeto TRECHO_DO_NOME]      So le; nao muda nada.
# (No Mac e no Linux, python3 no lugar de py -3.)
import argparse
import datetime
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compactacao  # noqa: E402  (fica nesta pasta)
from idioma import tr  # noqa: E402  (fica nesta pasta)

PROJETOS = Path(os.environ["PROMOCAO_PROJETOS"]) if os.environ.get("PROMOCAO_PROJETOS") else Path.home() / ".claude" / "projects"  # a variavel e para os testes

# Preco da API em US$ por milhao de tokens: (entrada, saida, cache lido). Escrever no cache custa 1,25x a entrada
# (validade de 5 min) ou 2x (1 h). O plano nao publica a conta do limite; o preco e a melhor aproximacao que ha.
# Fonte: tabela de precos da documentacao da API (platform.claude.com/docs/en/about-claude/pricing), lida em 23/12/2026.
# A chave e um trecho do nome do modelo (regex), os mais longos primeiro (opus-5-5 antes de opus-5). O segundo preco do
# Haiku 5.5 e o do pedido com mais de FAIXA tokens de entrada, contando o cache lido e o escrito.
PRECOS = [("fable-5-2", (8.0, 40.0, 0.20)), ("fable-5-1", (10.0, 50.0, 0.25)), ("fable-5", (10.0, 50.0, 1.00)),
          ("opus-5-[56]", (4.0, 20.0, 0.20)), ("opus-5", (5.0, 25.0, 0.50)), ("opus-4-[5-8]", (5.0, 25.0, 0.50)),
          ("opus-4", (15.0, 75.0, 1.50)), ("sonnet-5-[56]", (2.0, 10.0, 0.10)), ("sonnet-5", (2.0, 10.0, 0.20)),
          ("sonnet", (3.0, 15.0, 0.30)), ("haiku-5-5", (0.10, 0.50, 0.01), (0.50, 2.50, 0.05)), ("haiku", (1.0, 5.0, 0.10))]
FAIXA = 100_000
REESCRITA = 40_000   # escrita de cache acima disto num pedido so: o cache foi reescrito inteiro, nao so a parte nova
RESUMO = 30_000      # o que a compactacao deixa alem do piso (postTokens: mediana de 29 mil em 15, medido em 05/12)
TETOS = (400_000, 300_000, 200_000)
# Caracteres por token: analisar() mede nas proprias conversas. Com menos de AMOSTRA medidas (com 20, o erro fica em
# uns 8%, medido em 23/12), vale o CHARS_TOKEN: os 4 de antes com os 30% a mais que o mesmo texto gasta nos modelos 4.7
# em diante, pela documentacao.
CHARS_TOKEN = 3
AMOSTRA = 20
LINHAS_CLAUDE_MD = 200  # a documentacao (pagina memory) recomenda menos que isso por arquivo
PEQUENO = 2_000      # resultado de ferramenta abaixo disto (tokens, em media) ja e curto: encurtar nao compensa
# O que os hooks do plugin deixam na transcricao: uma linha "attachment" do tipo hook_... com o texto que puseram
# no contexto (SessionStart e UserPromptSubmit). O trecho sem acento vale tambem no stdout em JSON ASCII. Cada marca
# tem o trecho em portugues e o em ingles (os hooks falam a lingua do usuario; conversa antiga fica na lingua de entao).
# Sem aspas nem apostrofo: no hook_additional_context o texto vem como repr de lista, que pode escapar o apostrofo.
# As regras tem o nome do plugin: o novo e o antigo (ate a versao 1.3.0, promocao-limite; conversa antiga fica com ele).
MARCAS_PLUGIN = (("regras", ("LimitStretch para o limite", "installed the LimitStretch plugin",
                             "promocao-limite para o limite", "installed the promocao-limite plugin")),
                 ("passagem", ("Passagem de trabalho: uma sess", "Work handoff: an earlier session")),
                 ("faixa", ("O contexto desta sess", "s context is at ")),  # "This session's context is at"
                 ("cache frio", ("O cache da conversa expirou", "The conversation cache expired")),
                 ("testes", ("set -o pipefail; ( ",)),  # o encurtar_testes: o updatedInput fica no stdout do PreToolUse
                 ("perto", ("perto da compacta", "close to automatic compaction")),  # compactacao proxima (tambem faixa)
                 ("meio", ("no meio de uma tarefa longa", "in the middle of a long task")))  # turno longo (PostToolUse; tambem faixa)
# Busca na conversa principal: pedido em que todas as chamadas de ferramenta so leem. Sequencia de CORRIDA ou mais
# deles seguidos e o que o subagente explorador faria com o contexto pequeno.
LEITURA = {"Read", "Grep", "Glob", "WebFetch", "WebSearch"}
MCP_LEITURA = re.compile(r"^mcp__.+__(get_|list_|.*(read|grep|search|find|query|fetch))", re.I)
BASH_LEITURA = re.compile(r"^\s*(cat|head|tail|sed -n|grep|rg|ls|wc|git (log|show|diff|status))\b")
CORRIDA = 4
# Resposta que comecou sem a pessoa digitar, pela marca que o Claude Code grava (turnOrigin, ou origin.kind antes dele). As
# outras marcas que nao sao "human" (host_synthetic, sdk) sao "app". Medido em 24/12: de 394 "mensagens", 56 foram digitadas.
SOZINHAS = {"task_notification": "tarefa", "task-notification": "tarefa", "peer": "agente", "scheduled": "rotina"}
MUITOS_SUBAGENTES = 20  # numa sessao so: o relatorio avisa se eles tambem pesaram (medido em 24/12: 381 numa, com 36% do custo)
TURNO_LONGO = 100  # pedidos numa resposta so: de 1 a 7/12, os 6 turnos assim levaram 49% do custo
# Subagente no comeco (1o pedido, medido em 07/12): explorador (6 ferramentas) 10 mil de mediana em 21; general-purpose
# (todas as ferramentas) 49 mil em 6. A etapa, desde o Claude Code 2.1.354, comeca com 16,2 mil de mediana em 14 (25/12;
# antes, 9 a 15 mil em 7).
PISO_ETAPA = 16_000
ITEM_ETAPA = 40       # pedidos por item na simulacao (com 20: 17-18% em vez de 19-20% do custo, em 7 e 14 dias, com o piso em 10 mil)
PASSAGEM_ETAPA = 5_000  # o que a conversa principal manda para a etapa e o resumo que volta
SEGURADA = ("Lido inteiro, ele fica no contexto", "Read whole, it stays in context")  # o guarda_leitura negou o Read: vira um tool_result com is_error
# Uso de um plugin: ferramenta do servidor MCP dele (mcp__plugin_<plugin>_<servidor>__...), skill ou subagente
# "<plugin>:<nome>" (Skill, Agent) ou comando digitado (<command-name>/<plugin>:<nome></command-name>).
PLUGIN_MCP = re.compile(r"^mcp__plugin_([^_]+)_")
COMANDO = re.compile(r"<command-name>/?([\w.-]+):")


def preco(modelo, entrada=0):
    """Preco do modelo num pedido com esses tokens de entrada (com o cache lido e o escrito)."""
    for chave, *precos in PRECOS:
        if re.search(chave + r"(?!\d)", modelo):  # sem digito depois: a data de fable-5-20260801 nao e a versao 5.2
            return precos[-1] if entrada > FAIXA else precos[0]
    return preco("opus-5-5")  # modelo desconhecido


def custo(p):
    """Custo estimado de um pedido (dicionario de analisar) em US$, separado por tipo."""
    ent, sai, lido = preco(p["modelo"], p.get("fim") or p["inp"] + p["cr"] + p["cw"])  # fim: com o advisor, uma leitura so
    resto = max(0, p["cw"] - p["w1h"] - p["w5m"])
    return {"cache lido": p["cr"] * lido / 1e6,
            "cache escrito": (p["w1h"] * 2 + (p["w5m"] + resto) * 1.25) * ent / 1e6,
            "entrada sem cache": p["inp"] * ent / 1e6,
            "saída": p["saida"] * sai / 1e6,
            "advisor": sum(custo_outro(*o) for o in p.get("outros") or [])}


def custo_outro(modelo, inp, cr, saida):
    """Custo de uma iteracao de outro modelo dentro da resposta (o advisor), que o topo do "usage" nao soma."""
    ent, sai, lido = preco(modelo, inp + cr)
    return (inp * ent + cr * lido + saida * sai) / 1e6


def custo_leitura(modelo, ctx):
    """Custo de ler do cache um contexto desse tamanho."""
    return ctx * preco(modelo, ctx)[2] / 1e6


def iteracoes(u):
    """(contexto da ultima leitura do modelo principal, quantas leituras ele fez, iteracoes de outros modelos). Numa
    resposta que chama o advisor, o topo do "usage" soma as leituras do principal (28/11: 219 mil para um contexto de
    112 mil) e deixa de fora a do advisor, que le a conversa inteira sem cache, no modelo dele."""
    its = u.get("iterations")
    its = [i for i in its if isinstance(i, dict)] if isinstance(its, list) else []
    principal = [i for i in its if i.get("type") == "message"]
    n = lambda i, c: int(i.get(c) or 0)
    try:
        fim = (sum(n(principal[-1], c) for c in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
               if principal else None)
        outros = [(str(i.get("model") or "?"), n(i, "input_tokens"), n(i, "cache_read_input_tokens"), n(i, "output_tokens"))
                  for i in its if i.get("type") != "message"]
    except (TypeError, ValueError):
        return None, 1, []
    return fim, max(1, len(principal)), outros


def tamanho_resultado(conteudo):
    """Caracteres de texto e numero de imagens num resultado de ferramenta."""
    if isinstance(conteudo, str):
        return len(conteudo), 0
    chars = imgs = 0
    for c in conteudo or []:
        if isinstance(c, dict):
            if c.get("type") == "image":
                imgs += 1
            else:
                chars += len(c.get("text") or "")
    return chars, imgs


def hora(d):
    """Hora da linha (sempre com fuso; sem fuso conta como UTC) ou None."""
    try:
        t = datetime.datetime.fromisoformat(str(d.get("timestamp")).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=datetime.timezone.utc)


def quem_comecou(d, conteudo):
    """Quem comecou uma resposta nesta linha: "voce" (mensagem digitada) ou, se ela comecou sozinha, "tarefa", "agente",
    "rotina" ou "app". None se a linha nao comeca nenhuma: resultado de ferramenta, texto que o Claude Code poe no meio da
    resposta (isMeta sem marca) ou resumo da compactacao, que continua com quem ja era o dono."""
    if isinstance(conteudo, str):
        tem_texto = bool(conteudo.strip())
    else:
        tipos = {c.get("type") for c in conteudo if isinstance(c, dict)} if isinstance(conteudo, list) else set()
        tem_texto = "text" in tipos and "tool_result" not in tipos
    if not tem_texto or d.get("isCompactSummary"):
        return None
    origem = d.get("origin")
    marca = d.get("turnOrigin") or (origem.get("kind") if isinstance(origem, dict) else None)
    if marca:
        return "voce" if marca == "human" else SOZINHAS.get(str(marca), "app")
    texto = texto_mensagem(conteudo).lstrip()
    if d.get("isMeta") or texto.startswith(("[Request interrupted", "<local-command-stdout>")):  # interrupcao, saida de um /comando
        return None
    return "tarefa" if texto.startswith("<task-notification>") else "voce"


def so_leitura(nome, entrada):
    """A chamada so le (busca, leitura de arquivo, consulta)?"""
    nome = str(nome or "")
    if nome in LEITURA or MCP_LEITURA.match(nome):
        return True
    return nome == "Bash" and isinstance(entrada, dict) and bool(BASH_LEITURA.match(str(entrada.get("command") or "")))


def plugin_usado(nome, entrada):
    """Plugin de quem a chamada usou algo (ferramenta MCP, skill, subagente), ou None."""
    nome = str(nome or "")
    m = PLUGIN_MCP.match(nome)
    if m:
        return m.group(1)
    if isinstance(entrada, dict):
        alvo = entrada.get("skill") if nome == "Skill" else entrada.get("subagent_type") if nome in ("Agent", "Task") else None
        if isinstance(alvo, str) and ":" in alvo:
            return alvo.split(":", 1)[0].lstrip("/")
    return None


def texto_mensagem(conteudo):
    if isinstance(conteudo, list):
        conteudo = " ".join(str(c.get("text") or "") for c in conteudo if isinstance(c, dict) and c.get("type") == "text")
    return str(conteudo or "")


def resumo_mensagem(texto, n=70):
    """A mensagem numa linha curta: o comando digitado, ou o texto sem os blocos que o Claude Code acrescenta."""
    cmd = re.search(r"<command-name>(.*?)</command-name>", texto, re.S)
    if cmd:
        args = re.search(r"<command-args>(.*?)</command-args>", texto, re.S)
        t = cmd.group(1) + (" " + args.group(1) if args else "")
    else:
        t = re.sub(r"<([\w-]+)[^>]*>.*?</\1>", " ", texto, flags=re.S)
    t = " ".join(t.split()).replace("|", "/")
    if not t:
        return tr("(aviso automático, sem texto seu)", "(automatic notice, no text from you)")
    return t if len(t) <= n else t[:n - 1] + "…"


def descricao(arquivo):
    """Nome e descricao do cabecalho de um SKILL.md, subagente ou comando: o que vai para a lista em todo pedido."""
    try:
        t = arquivo.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return ""
    fim = t.find("\n---", 3)
    if not t.startswith("---") or fim < 0:
        return ""
    m = re.search(r"^description:[ \t]*(.*(?:\n[ \t]+.*)*)", t[3:fim], re.M)
    return (arquivo.parent.name if arquivo.name == "SKILL.md" else arquivo.stem) + " " + (m.group(1) if m else "")


def servidor_mcp(nome):
    """Servidor de uma ferramenta "mcp__<servidor>__<ferramenta>", ou "" se ela nao e de MCP."""
    m = re.match(r"mcp__(.+?)__", nome)
    return m.group(1) if m else ""


def letras(conteudo):
    """Caracteres de texto de um conteudo da API: um texto ou uma lista de blocos."""
    if isinstance(conteudo, str):
        return len(conteudo)
    return sum(letras(b.get("text") or b.get("content")) for b in conteudo if isinstance(b, dict)) if isinstance(conteudo, list) else 0


def comeco(arquivo):
    """O que entrou no primeiro pedido da conversa, pelas linhas que o Claude Code grava antes dele: "partes", os caracteres
    por (grupo, item); "linhas", as de cada CLAUDE.md; "nomes", os dos conectores (o servidor deles e um codigo); "razao", os
    caracteres por token desse pedido. As listas, as instrucoes dos servidores MCP, os CLAUDE.md e o texto dos hooks vem das
    linhas "attachment". A definicao de cada ferramenta vem da "api-request-shape", que nem toda conversa tem: sem ela,
    "razao" fica None e as ferramentas ficam no resto."""
    r = {"partes": Counter(), "linhas": {}, "nomes": {}, "razao": None}
    partes, blocos, forma, sistema, ctx = r["partes"], {}, None, 0, 0
    pares = lambda a, nomes, textos: [(str(n), str(t)) for n, t in zip(a.get(nomes) or [], a.get(textos) or [])]
    for linha in arquivo.open(encoding="utf-8", errors="replace"):
        if not any(m in linha for m in ('"attachment"', '"api-request-', '"usage"')):
            continue
        try:
            d = json.loads(linha)
            a = d.get("attachment") or {}
            tipo = a.get("type") if d.get("type") == "attachment" else d.get("type")
            if tipo == "assistant":
                u = d["message"]["usage"]
                ctx = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
                if ctx:
                    break
            elif tipo == "api-request-shape":
                forma = d["shape"]
            elif tipo == "api-request-blob":
                blocos[d.get("hash")] = letras(d["message"].get("content"))
            elif tipo == "prompt_snapshot":
                sistema = sum(map(len, a["systemPrompt"]))
            elif tipo == "skill_listing":  # um item por linha "- nome: descricao"; o do plugin e "- plugin:nome: descricao"
                t = a["content"]
                pos = sorted((m.start(), n) for n in map(str, a.get("names") or [])
                             for m in [re.search(rf"^- {re.escape(n)}\b", t, re.M)] if m) or [(0, "")]
                for (i, n), (fim, _) in zip(pos, pos[1:] + [(len(t), "")]):
                    partes[("skills", n.split(":")[0] if ":" in n else "")] += fim - i
            elif tipo == "agent_listing_delta":
                for n, t in pares(a, "addedTypes", "addedLines"):
                    partes[("subagentes", n.split(":")[0])] += len(t)
            elif tipo == "mcp_instructions_delta":
                for n, t in pares(a, "addedNames", "addedBlocks"):
                    n, m = re.sub(r"[^\w-]", "_", n), re.search(r'This connector is named "([^"]+)"', t)
                    partes[("mcp", n)] += len(t)
                    if m:
                        r["nomes"][n] = m.group(1)
            elif tipo == "deferred_tools_delta":
                for n, t in pares(a, "addedNames", "addedLines"):
                    partes[("mcp", servidor_mcp(n)) if servidor_mcp(n) else ("ferramentas", "")] += len(t)
            elif tipo == "instructions":
                for f in a["files"]:
                    partes[("instrucoes", f["path"])] += len(f["content"])
                    if f.get("type") != "AutoMem":  # a memoria tem limite proprio: so as primeiras 200 linhas entram
                        r["linhas"][f["path"]] = len(f["content"].splitlines())
            elif tipo == "hook_additional_context":
                for t in a["content"] if isinstance(a["content"], list) else [str(a["content"])]:
                    partes[("hooks", "LimitStretch" if any(m in t for m in MARCAS_PLUGIN[0][1]) else "")] += len(t)
        except (ValueError, TypeError, KeyError, AttributeError):  # formato que este script nao conhece: fica no resto
            continue
    if isinstance(forma, dict) and ctx:
        total = sistema = letras(forma.get("system"))
        for f in forma.get("tools") or []:
            nome, n = str(f.get("name")), sum(len(json.dumps(f.get(k) or "", ensure_ascii=False)) for k in ("name", "description", "input_schema"))
            partes[("mcp", servidor_mcp(nome)) if servidor_mcp(nome) else ("ferramentas", nome)] += n
            total += n
        r["razao"] = (total + sum(blocos.values())) / ctx
    if sistema:
        partes[("sistema", "")] = sistema
    return r


def tipo_subagente(arquivo):
    """Tipo do subagente ("limit-stretch:etapa", "general-purpose"), do .meta.json ao lado da transcricao, ou "?" sem ele."""
    try:
        meta = json.loads(arquivo.with_suffix(".meta.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        meta = None
    return str(meta.get("agentType") or "?").replace("|", "/") if isinstance(meta, dict) else "?"


def plugins_parados(usos, base=None, razao=CHARS_TOKEN):
    """Plugins ligados no settings.json do usuario que nao foram usados no periodo e nao tem hooks (um plugin com
    hooks age sem ser chamado): [(nome, tokens estimados por pedido, tem servidor MCP)]. As skills, os subagentes e os
    comandos dele entram na lista do contexto em todo pedido; o servidor MCP, se tiver, poe as ferramentas tambem."""
    base = base or PROJETOS.parent
    try:
        cfg = json.loads((base / "settings.json").read_text(encoding="utf-8-sig"))
        inst = json.loads((base / "plugins" / "installed_plugins.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    ligados = cfg.get("enabledPlugins") if isinstance(cfg, dict) else None
    instalados = inst.get("plugins") if isinstance(inst, dict) else None
    if not isinstance(ligados, dict) or not isinstance(instalados, dict):
        return []
    parados = []
    for chave, ligado in ligados.items():
        nome = str(chave).split("@")[0]
        if ligado is not True or usos.get(nome):
            continue
        entradas = instalados.get(chave)
        entradas = [entradas] if isinstance(entradas, dict) else entradas if isinstance(entradas, list) else []
        caminho = entradas[-1].get("installPath") if entradas and isinstance(entradas[-1], dict) else None
        pasta = Path(caminho) if isinstance(caminho, str) else None
        if not pasta or not pasta.is_dir():
            continue
        try:
            manifesto = json.loads((pasta / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            manifesto = {}
        manifesto = manifesto if isinstance(manifesto, dict) else {}
        if (pasta / "hooks" / "hooks.json").is_file() or manifesto.get("hooks"):
            continue
        partes = [descricao(f) for f in [*pasta.glob("skills/*/SKILL.md"), *pasta.glob("agents/*.md"), *pasta.glob("commands/*.md")]]
        tokens = sum(int(len(p) / razao) + 10 for p in partes if p)  # +10: o prefixo do plugin e a marcacao de cada item
        mcp = (pasta / ".mcp.json").is_file() or bool(manifesto.get("mcpServers"))
        if tokens or mcp:
            parados.append((nome, tokens, mcp))
    return sorted(parados, key=lambda x: -x[1])


def analisar(arquivo, validade_cache=60, desde=None, ate=None, contados=None):
    """Le uma transcricao. Devolve (pedidos, resultados, imagens, extra): pedidos e message.id -> dicionario com
    ctx, saida, modelo, cr, cw, w1h, w5m, inp (na ordem da conversa); extra tem as mensagens do usuario e as
    reescritas do cache, cada uma com (tokens, causa). Com desde (hora com fuso), so conta as linhas a partir dela:
    uma conversa aberta ha meses tem o arquivo alterado hoje, mas os pedidos antigos nao sao do periodo. Linha sem
    hora fica com a hora da anterior.
    Conversa retomada ou ramificada copia as linhas da anterior para outro arquivo, com os mesmos ids. O que ja esta em
    contados (os ids dos arquivos lidos antes; os deste entram no fim) nao conta de novo, so segue no contexto."""
    contados = set() if contados is None else contados
    ids = set()             # uuid das linhas e tool_use_id dos resultados deste arquivo
    t_linha = None
    pedidos = {}
    nomes = {}              # tool_use_id -> nome da ferramenta
    resultados = []         # (caracteres, imagens, ferramenta)
    imagens = 0
    extra = {"mensagens": 0, "reescritas": [], "compactacoes": [], "imagens_por": Counter(),
             "permanencia": [],   # (caracteres, imagens, ferramenta), ja vezes os pedidos em que ficou no contexto
             "medida": Counter(),  # caracteres de resultados, tokens que eles somaram ao contexto e quantas medidas
             "inteira": True, "plugin": Counter(), "busca": [],
             "por_mensagem": [],  # [resumo da mensagem, ids dos pedidos ate a proxima, quem comecou], na ordem
             "usos": Counter()}   # plugin -> vezes que algo dele foi usado
    ultimo_t = ultimo_modelo = None
    limite_desde = compactou_desde = False
    # Permanencia: cada resultado e relido em todos os pedidos seguintes, ate a compactacao ou o fim da conversa.
    vistos = ultimo_ctx = 0  # pedidos contados ate aqui; contexto do pedido anterior
    abertos = []             # (caracteres, imagens, ferramenta, pedidos vistos quando o resultado chegou)
    # Medida: do pedido anterior a este, o contexto cresce a saida dele mais o que entrou no meio. Se so entrou resultado
    # de ferramenta (limpo), a diferenca e quanto os caracteres dele pesam. Menos de 1000 caracteres nao serve: a marcacao
    # em volta do resultado conta quase tanto quanto ele.
    anterior, chars_meio, limpo = None, 0, False
    hooks = Counter()        # (marca do plugin, tipo da linha attachment) -> vezes
    ordem, so_le = [], {}    # pedidos (ids) e mensagens do usuario (None) na ordem; id -> cada chamada so le?

    def fechar():
        for chars, imgs, nome, inicio in abertos:
            if vistos > inicio:
                extra["permanencia"].append((chars * (vistos - inicio), imgs * (vistos - inicio), nome))
        abertos.clear()
    for linha in arquivo.open(encoding="utf-8", errors="replace"):
        if limpo and '"attachment"' in linha and '"hook_success"' not in linha:  # hook_success nao entra no contexto
            limpo = False
        if not any(m in linha for m in ('"usage"', '"tool_result"', '"tool_use"', '"user"', "compact_boundary", "rate_limit", '"hook_')):
            continue
        try:
            d = json.loads(linha)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        t_linha = hora(d) or t_linha
        if desde and t_linha and t_linha < desde:
            extra["inteira"] = False  # a conversa comecou antes do periodo
            continue
        if ate and t_linha and t_linha >= ate:  # as linhas vem em ordem: daqui em diante e depois do periodo
            break
        copiada = d.get("uuid") in contados
        ids.add(d.get("uuid"))
        if d.get("type") == "attachment":  # o que um hook pos no contexto
            a = d.get("attachment")
            if isinstance(a, dict) and str(a.get("type")).startswith("hook") and not copiada:
                texto = str(a.get("content")) + str(a.get("stdout"))
                hooks.update((nome, a.get("type")) for nome, marcas in MARCAS_PLUGIN if any(m in texto for m in marcas))
                if "PreToolUse:mcp__" in str(a.get("hookName")) and "updatedInput" in texto and '"scale"' in texto:
                    hooks[("screenshot", a.get("type"))] += 1  # o screenshot_menor pos a escala no screenshot
            continue
        if d.get("subtype") == "compact_boundary":
            compactou_desde = True
            fechar()
            m = d.get("compactMetadata")
            if isinstance(m, dict) and not copiada:  # "precomputed": resumo feito enquanto o usuario estava fora (idleCompaction)
                try:
                    antes = int(m.get("preTokens") or 0)
                except (TypeError, ValueError):
                    antes = 0
                tipo = "ociosa" if m.get("precomputed") else "pedida" if m.get("trigger") == "manual" else "por tamanho"
                extra["compactacoes"].append((tipo, antes, hora(d)))
            continue
        if d.get("error") == "rate_limit":
            limite_desde = True
        msg = d.get("message") or {}
        conteudo = msg.get("content")
        if d.get("type") == "assistant":
            u = msg.get("usage") or {}
            modelo = msg.get("model") or "?"
            if u and msg.get("id") and not modelo.startswith("<"):  # "<synthetic>": mensagem montada pelo Claude Code
                cc = u.get("cache_creation") or {}
                p: dict = {k: int(u.get(c) or 0) for k, c in (("inp", "input_tokens"), ("cr", "cache_read_input_tokens"),
                                                         ("cw", "cache_creation_input_tokens"), ("saida", "output_tokens"))}
                p.update(w1h=int(cc.get("ephemeral_1h_input_tokens") or 0), w5m=int(cc.get("ephemeral_5m_input_tokens") or 0),
                         modelo=modelo, t=t_linha)
                p["ctx"] = p["inp"] + p["cr"] + p["cw"]
                fim, leituras, p["outros"] = iteracoes(u)
                p["fim"] = fim if fim else p["ctx"]  # tamanho do contexto no fim da resposta
                novo, repetido = msg["id"] not in pedidos, msg["id"] in contados
                pedidos[msg["id"]] = p
                if novo:
                    ordem.append(msg["id"])
                    if extra["por_mensagem"]:  # pedido antes da primeira mensagem do periodo fica sem dono
                        extra["por_mensagem"][-1][1].append(msg["id"])
                if novo and p["ctx"]:
                    if p["fim"] < ultimo_ctx * 0.6:  # o contexto caiu sem a marca de compactacao: os resultados sairam
                        fechar()
                    if repetido:
                        extra["inteira"] = False  # a conversa comecou em outro arquivo
                    else:
                        vistos += leituras  # com o advisor no meio, o principal releu tudo duas vezes
                        cresceu = p["ctx"] - anterior["ctx"] - anterior["saida"] if anterior else 0
                        # Menos de 1/4 de caractere por token (um byte por token) ou mais de 10 nao e texto: entrou ou
                        # saiu outra coisa.
                        if limpo and leituras == 1 and chars_meio >= 1000 and chars_meio / 10 <= cresceu <= chars_meio * 4:
                            extra["medida"].update(chars=chars_meio, tokens=cresceu, n=1)
                    chars_meio, limpo = 0, True
                    ultimo_ctx = p["fim"]
                    t = hora(d)
                    if ultimo_t is not None and p["cw"] >= REESCRITA and not repetido:
                        parado = (t - ultimo_t).total_seconds() / 60 if t else 0
                        causa = ("volta do limite de uso" if limite_desde else
                                 "pausa longa" if parado > validade_cache else
                                 "compactação" if compactou_desde else
                                 "troca de modelo" if modelo != ultimo_modelo else "outra")
                        extra["reescritas"].append((p["cw"], causa, p))
                    ultimo_t, ultimo_modelo = t or ultimo_t, modelo
                    limite_desde = compactou_desde = False
                # A ultima linha da resposta e a que tem a saida inteira. Com o advisor (duas leituras), nao da para medir.
                anterior = p if p["ctx"] and leituras == 1 else None
            for c in conteudo if isinstance(conteudo, list) else []:
                if isinstance(c, dict) and c.get("type") == "tool_use":
                    nomes[c.get("id")] = c.get("name") or "?"
                    usado = plugin_usado(c.get("name"), c.get("input"))
                    if usado:
                        extra["usos"][usado] += 1
                    if servidor_mcp(str(c.get("name"))):
                        extra["usos"]["mcp__" + servidor_mcp(c["name"])] += 1
                    if msg.get("id"):
                        so_le.setdefault(msg["id"], []).append(so_leitura(c.get("name"), c.get("input")))
        elif d.get("type") == "user":
            if '"tool_result"' not in linha:
                limpo = False
            quem = quem_comecou(d, conteudo)
            if quem:
                extra["mensagens"] += 0 if copiada or quem != "voce" else 1
                ordem.append(None)
                texto = texto_mensagem(conteudo)
                extra["por_mensagem"].append([resumo_mensagem(texto), [], quem])
                extra["usos"].update(m.group(1) for m in COMANDO.finditer(texto))
            for c in conteudo if isinstance(conteudo, list) else []:
                if isinstance(c, dict) and c.get("type") == "tool_result":
                    chars, imgs = tamanho_resultado(c.get("content"))
                    nome = nomes.get(c.get("tool_use_id"), "?")
                    abertos.append((chars, imgs, nome, vistos))
                    chars_meio += chars
                    limpo = limpo and not imgs
                    ids.add(c.get("tool_use_id"))
                    if c.get("tool_use_id") in contados:
                        continue
                    imagens += imgs
                    if imgs:
                        extra["imagens_por"][nome] += imgs
                    if nome == "Read" and c.get("is_error") and any(m in str(c.get("content")) for m in SEGURADA):
                        extra["plugin"]["segurada"] += 1
                    resultados.append((chars, imgs, nome))
    fechar()
    # Resposta sem uso e a copia de uma que ainda estava saindo: a completa esta na outra conversa.
    pedidos = {mid: p for mid, p in pedidos.items() if mid not in contados and p["ctx"]}
    contados.update(ids - {None}, pedidos)
    corrida = []  # pedidos so de leitura seguidos; mensagem do usuario, resposta sem ferramenta ou escrita cortam
    for mid in ordem + [None]:
        if mid is not None and so_le.get(mid) and all(so_le[mid]) and mid in pedidos:
            corrida.append(mid)
            continue
        if len(corrida) >= CORRIDA:
            extra["busca"].append((len(corrida), sum(pedidos[m]["ctx"] for m in corrida)))
        corrida = []
    # O SessionStart grava o mesmo texto em duas linhas (hook_success e hook_additional_context, medido em 05/12):
    # cada marca vale o maior numero entre os tipos, que continua certo numa versao que grave uma linha so.
    for nome in {m for m, _ in hooks}:
        extra["plugin"][nome] += max(n for (m, _), n in hooks.items() if m == nome)
    return pedidos, resultados, imagens, extra


def simular(pedidos, teto, piso=None):
    """Refaz a sessao como se compactasse ao passar do teto: o contexto cresce igual, mas ao passar do teto volta ao
    piso + resumo. Devolve (custo real, custo simulado) em US$, contando o cache lido e o custo de cada compactacao
    (le o contexto, escreve o resumo e reescreve o cache). Otimista: nao conta as releituras depois de compactar."""
    seq = [p.get("fim") or p["ctx"] for p in pedidos.values() if p["ctx"]]  # tamanho, sem a leitura dobrada do advisor
    if not seq:
        return 0.0, 0.0
    modelo = Counter(p["modelo"] for p in pedidos.values() if p["ctx"]).most_common(1)[0][0]
    piso = piso or min(seq)
    real = sum(custo_leitura(modelo, c) for c in seq)
    s, anterior, sim = seq[0], seq[0], 0.0
    for ctx in seq:
        passo = ctx - anterior
        anterior = ctx
        s = min(s, ctx) if passo < 0 else s + passo  # compactou ou limpou de verdade: a simulacao acompanha
        if s > teto:
            sim += custo_leitura(modelo, s) + RESUMO * preco(modelo, s)[1] / 1e6
            s = piso + RESUMO
            sim += s * 2 * preco(modelo, s)[0] / 1e6
        sim += custo_leitura(modelo, s)
    return real, sim


def simular_etapas(qs, piso=PISO_ETAPA, item=ITEM_ETAPA):
    """Refaz um turno longo (pedidos na ordem) como se cada bloco de item pedidos rodasse num subagente que comeca do
    piso dele mais a passagem, e a conversa principal so mandasse o item e lesse o resumo. Devolve (cache lido real,
    custo simulado) em US$. Otimista: nao conta o que o subagente precisaria reler para comecar cada item."""
    qs = [q for q in qs if q["ctx"]]
    if not qs:
        return 0.0, 0.0
    modelo = qs[0]["modelo"]
    ent, sai, _ = preco(modelo)
    seq = [q.get("fim") or q["ctx"] for q in qs]
    real, sim, principal = sum(custo_leitura(modelo, c) for c in seq), 0.0, seq[0]
    for j in range(0, len(seq), item):
        base = seq[j]
        for ctx in seq[j:j + item]:
            base = min(base, ctx)  # compactou no meio do bloco: recomeca dali
            sim += custo_leitura(modelo, piso + PASSAGEM_ETAPA + ctx - base)
        principal += PASSAGEM_ETAPA // 2
        sim += ((piso + PASSAGEM_ETAPA) * 2 * ent + PASSAGEM_ETAPA // 2 * sai) / 1e6 + 2 * custo_leitura(modelo, principal)
    return real, sim


def ajuste_compactacao():
    """CLAUDE_AUTOCOMPACT_PCT_OVERRIDE do ambiente ou do "env" do settings.json do usuario (1 a 100); None se nao tiver."""
    valor = os.environ.get("CLAUDE_AUTOCOMPACT_PCT_OVERRIDE")
    if not valor:
        try:
            valor = (json.loads((PROJETOS.parent / "settings.json").read_text(encoding="utf-8-sig")).get("env") or {}).get(
                "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE")
        except (OSError, ValueError, AttributeError):
            valor = None
    try:
        v = int(str(valor).strip())
    except (TypeError, ValueError):
        return None
    return v if 1 <= v <= 100 else None


def mil(n):
    """Quantidade de tokens por extenso: "10,6 bilhões de tokens", "497 mil tokens" (em ingles: "10.6B tokens",
    "497k tokens")."""
    if n >= 1_000_000_000:
        return tr(f"{n / 1_000_000_000:.1f} bilhões de tokens".replace(".", ","), f"{n / 1_000_000_000:.1f}B tokens")
    if n >= 1_000_000:
        return tr(f"{n / 1_000_000:.1f} milhões de tokens".replace(".", ","), f"{n / 1_000_000:.1f}M tokens")
    return tr(f"{n / 1000:.0f} mil tokens", f"{n / 1000:.0f}k tokens")


def milhar(n):
    """Tokens em milhares com uma casa, para tabelas: "8,7 mil" (em ingles: "8.7k")."""
    return tr(f"{n / 1000:.1f} mil".replace(".", ","), f"{n / 1000:.1f}k")


def pct(parte, todo):
    return f"{parte * 100 / todo:.0f}%" if todo else "0%"


def pct1(parte, todo):
    """Porcentagem com uma casa: "20,8%" (em ingles: "20.8%")."""
    t = f"{parte * 100 / todo:.1f}%" if todo else "0%"
    return tr(t.replace(".", ","), t)


def dia_hora(t):
    """Dia e hora de uma compactacao, na hora local: "05/12 14:30" (em ingles: "Dec 05 14:30")."""
    t = t.astimezone()
    meses = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")  # sem depender do locale
    return tr(f"{t:%d/%m %H:%M}", f"{meses[t.month - 1]} {t:%d %H:%M}")


# Os nomes que vao para o relatorio. As chaves ficam em portugues (o codigo e os testes usam elas).
def nome_tipo(tipo):
    """Tipo de token do custo(), como aparece no relatorio."""
    return tr(tipo, {"cache lido": "cache reads", "cache escrito": "cache writes", "entrada sem cache": "uncached input",
                     "saída": "output"}.get(tipo, tipo))


def causa_txt(causa, q):
    """Quantas reescritas do cache por uma causa: "13 por pausa longa" (em ingles: "13 after a long pause")."""
    pt = f"{q} na {causa}" if causa.startswith("volta") else f"{q} por {causa}" if causa != "outra" else f"{q} outras"
    en = {"volta do limite de uso": "after the usage limit reset", "pausa longa": "after a long pause",
          "compactação": "from compaction", "troca de modelo": "from a model switch"}.get(causa, "other")
    return tr(pt, f"{q} {en}")


def fontes(imagens_por):
    """As tres ferramentas que mais trouxeram imagens: "21 de arquivo lido com Read, 1 de mcp__...__computer"."""
    return ", ".join(tr(f"{n} de {'arquivo lido com Read' if nome == 'Read' else nome}",
                        f"{n} from {'files read with Read' if nome == 'Read' else nome}") for nome, n in imagens_por.most_common(3))


def conselho_imagens(imagens_por):
    """Um conselho para cada origem das imagens, da que mais trouxe para a que menos trouxe."""
    grupos = Counter()
    for nome, n in imagens_por.items():
        grupos["disco" if nome == "Read" else
               "navegador" if nome.startswith(("mcp__Claude_Browser__", "mcp__claude-in-chrome__")) else
               "computador" if nome.startswith("mcp__computer-use__") else
               "mcp" if nome.startswith("mcp__") else "outra"] += n
    textos = {
        "disco": tr("Imagem do disco: leia só as que importam e, se o detalhe não for o assunto, reduza antes (quadro de "
                    "vídeo com uns 768 px de largura basta).",
                    "Images from disk: read only the ones that matter and, if the detail is not the point, shrink them "
                    "first (a video frame about 768 px wide is enough)."),
        "navegador": tr("Navegador: prefira o texto da página a screenshots.",
                        "Browser: prefer the page text over screenshots."),
        "computador": tr("Computer use: a tela só para o que não tem outro caminho; app com MCP próprio ou página web "
                         "sai mais barato por texto.",
                         "Computer use: the screen only when there is no other way; an app with its own MCP or a web "
                         "page is cheaper as text."),
        "mcp": tr("Captura de tela de outro MCP: só quando o visual é o assunto; posição, tamanho e texto costumam dar "
                  "para conferir por código ou pelo texto que a ferramenta devolve.",
                  "Screen captures from other MCPs: only when the visuals are the point; position, size and text can "
                  "usually be checked in code or in the text the tool returns."),
    }
    total = sum(grupos.values())
    # No maximo duas origens: a que mais trouxe e a segunda se tiver 10% das imagens. Conselho para quem quase nao
    # trouxe nada so alonga a recomendacao.
    com_conselho = [(g, n) for g, n in grupos.most_common() if g in textos]
    escolhidos = com_conselho[:1] + [(g, n) for g, n in com_conselho[1:2] if n * 10 >= total]
    return " ".join(textos[g] for g, _ in escolhidos)


def resumo_periodo(arquivos, desde, ate):
    """Os numeros principais das conversas principais entre desde e ate, para comparar com outro periodo."""
    r, contados = Counter(), set()
    for f in arquivos:
        pedidos, _, _, extra = analisar(f, desde=desde, ate=ate, contados=contados)
        r["mensagens"] += extra["mensagens"]
        r["reescrito"] += sum(custo(q)["cache escrito"] for _, _, q in extra["reescritas"])
        for q in pedidos.values():
            c = custo(q)
            r["pedidos"] += 1
            r["ctx"] += q["ctx"]
            r["custo"] += sum(c.values())
            r["advisor"] += c["advisor"]
    return r


def variacao(antes, agora):
    return "—" if not antes else f"{(agora - antes) * 100 / antes:+.0f}%".replace("-", "−")


def principal():
    reconf = getattr(sys.stdout, "reconfigure", None)  # so o TextIOWrapper tem; sem ele, segue como esta
    if reconf:
        reconf(encoding="utf-8")
    p = argparse.ArgumentParser(description=tr("Raio-x do consumo do Claude Code.", "Claude Code usage X-ray."))
    p.add_argument("--dias", type=int, default=7, metavar=tr("DIAS", "DAYS"),
                   help=tr(None, "how many days back to read (default: 7)"))  # em portugues, o --help fica como era
    p.add_argument("--projeto", metavar=tr("PROJETO", "TEXT"),
                   help=tr("só as pastas de conversa cujo nome contém este trecho",
                           "only the conversation folders whose name contains this text"))
    p.add_argument("--comparar", action="store_true", help=tr("compara com o período de mesmo tamanho logo antes",
                                                              "compare with the same-length period just before"))
    a = p.parse_args()
    limite = datetime.datetime.now().timestamp() - a.dias * 86400
    desde = datetime.datetime.fromtimestamp(limite, tz=datetime.timezone.utc)  # pedidos antigos de arquivo novo ficam fora
    arquivos = [f for f in PROJETOS.glob("*/*.jsonl") if f.stat().st_mtime >= limite
                and (not a.projeto or a.projeto.lower() in f.parent.name.lower())]
    arquivos.sort(key=lambda f: f.stat().st_mtime)  # a conversa original antes da copia: o que e das duas conta na original
    if not arquivos:
        print(tr(f"Nenhuma conversa nos últimos {a.dias} dias.", f"No conversations in the last {a.dias} days."))
        return 0
    sessoes, maiores, por_ferramenta, por_modelo = [], [], Counter(), Counter()
    total_ctx = total_saida = total_pedidos = total_imgs = mensagens = piso_total = 0
    gasto, reescritas, causas = Counter(), [], Counter()
    compactacoes = {"por tamanho": [], "ociosa": [], "pedida": []}
    imagens_por, permanencia, chamadas, plugin = Counter(), Counter(), Counter(), Counter()
    contados, medida = set(), Counter()  # ids ja contados (veja analisar); caracteres por token medidos
    trazidos, ficaram = [], []  # resultados e o que ficou no contexto, em caracteres e imagens ate ter a medida
    caras, usos = [], Counter()  # (custo, pedidos, contexto medio) de cada resposta; plugin -> usos
    suas = []  # [custo, pedidos, mensagem, pasta, contexto somado] de cada mensagem digitada, com o que rodou sozinho depois dela
    # Respostas que comecaram sem a pessoa digitar, por origem: quantas, o custo, os pedidos e o contexto relido
    sozinhas, custo_sozinhas, pedidos_sozinhas, ctx_sozinhas = Counter(), Counter(), Counter(), Counter()
    etapas = 0.0  # US$ que os turnos longos teriam poupado com cada item no subagente etapa (simulado)
    busca = [0, 0, 0]  # sequencias de pedidos so de leitura nas conversas principais, pedidos, contexto relido
    adv = {"n": 0, "entrada": 0, "sessoes": set(), "modelo": Counter()}  # advisor e outros modelos no meio da resposta

    def conta_outros(pedidos, sessao):
        for q in pedidos.values():
            for modelo, inp, cr, _ in q["outros"]:
                adv["n"] += 1
                adv["entrada"] += inp + cr
                adv["sessoes"].add(sessao)
                adv["modelo"][modelo.replace("claude-", "")] += 1
    sim_real, sim_teto = 0.0, {t: 0.0 for t in TETOS}
    pisos = []  # (menor contexto, pedidos, a sessao comecou dentro do periodo)
    comecos = []  # (menor contexto, pedidos, comeco()) das conversas que comecaram no periodo
    tempos = []  # (hora, tamanho do contexto) de cada pedido das conversas principais
    for f in arquivos:
        pedidos, resultados, imgs, extra = analisar(f, desde=desde, contados=contados)
        if not pedidos:
            continue
        ctxs = [q["ctx"] for q in pedidos.values()]
        maior = max(q["fim"] for q in pedidos.values())
        conta_outros(pedidos, f.stem)
        saida = sum(q["saida"] for q in pedidos.values())
        for q in pedidos.values():
            por_modelo[q["modelo"].replace("claude-", "")] += 1
            gasto.update(custo(q))
            if q["t"] and q["ctx"]:
                tempos.append((q["t"], q["fim"]))
        for tokens, causa, q in extra["reescritas"]:
            reescritas.append((tokens, causa))
            causas[causa] += custo(q)["cache escrito"]
        mensagens += extra["mensagens"]
        for tipo, antes, quando in extra["compactacoes"]:
            compactacoes[tipo].append((antes, quando))
        imagens_por.update(extra["imagens_por"])
        ficaram += extra["permanencia"]
        medida.update(extra["medida"])
        plugin.update(extra["plugin"])
        usos.update(extra["usos"])
        sua = None
        for texto, ids, quem in extra["por_mensagem"]:
            if quem == "voce":
                sua = [0.0, 0, texto, f.parent.name, 0]
                suas.append(sua)
            qs = [pedidos[i] for i in ids if i in pedidos]
            if qs:
                valor, relido = sum(sum(custo(q).values()) for q in qs), sum(q["ctx"] for q in qs)
                caras.append((valor, len(qs), relido // len(qs)))
                if quem != "voce":
                    sozinhas[quem] += 1
                    custo_sozinhas[quem] += valor
                    pedidos_sozinhas[quem] += len(qs)
                    ctx_sozinhas[quem] += relido
                if sua:
                    sua[0], sua[1], sua[4] = sua[0] + valor, sua[1] + len(qs), sua[4] + relido
                if len(qs) >= TURNO_LONGO:
                    real, sim = simular_etapas(qs)
                    etapas += real - sim
        for n, c in extra["busca"]:
            busca[0], busca[1], busca[2] = busca[0] + 1, busca[1] + n, busca[2] + c
        pisos.append((min([c for c in ctxs if c] or [0]), len(ctxs), extra["inteira"], pedidos))
        if extra["inteira"] and pisos[-1][0]:
            comecos.append((*pisos[-1][:2], comeco(f)))
        total_ctx += sum(ctxs)
        total_saida += saida
        total_pedidos += len(pedidos)
        total_imgs += imgs
        sessoes.append((sum(ctxs), len(pedidos), sum(ctxs) // len(pedidos), maior, f.parent.name, f.stem[:8]))
        trazidos += resultados
    # Piso: o menor contexto de uma sessao que comecou no periodo. Numa que comecou antes, o menor contexto do periodo
    # pode ser bem maior que o piso (o comeco ficou de fora): ela usa no maximo a mediana das que comecaram no periodo.
    inteiras = sorted(m for m, _, inteira, _ in pisos if inteira and m)
    ref = inteiras[len(inteiras) // 2] if inteiras else None
    piso_total = 0
    for m, n, inteira, pedidos in pisos:
        piso = m if inteira or ref is None else min(m, ref)
        piso_total += piso * n
        for teto in TETOS:  # a simulacao volta ao piso corrigido (e nao ao menor contexto do periodo)
            sim_teto[teto] += simular(pedidos, teto, piso)[1]
        sim_real += simular(pedidos, TETOS[0], piso)[0]
    # De onde vem o piso, em tokens vezes pedidos, por (grupo, item): nas conversas que gravaram as ferramentas, se houver.
    # A soma de cada conversa e o piso dela: o que as partes nao explicam e o resto.
    com_ferramentas = [x for x in comecos if x[2]["razao"]]
    abertos, vem_de, nomes_mcp = com_ferramentas or [x for x in comecos if x[2]["partes"]], Counter(), {}
    for m, n, c in abertos:
        em_tokens_c = {k: v / (c["razao"] or CHARS_TOKEN) for k, v in c["partes"].items()}
        encolhe = min(1, m / (sum(em_tokens_c.values()) or 1))  # estimativa acima do piso: diminui todas por igual
        for k, v in em_tokens_c.items():
            vem_de[k] += v * encolhe * n
        vem_de[("resto", "")] += (m - sum(em_tokens_c.values()) * encolhe) * n
        nomes_mcp.update(c["nomes"])
    peso_aberto = sum(vem_de.values())
    por_pedido = lambda v: v * piso_total / peso_aberto / total_pedidos  # a parte dele no piso medio do relatorio
    # O servidor de um conector e um codigo: sem o nome gravado, vai so o comeco dele
    nome_mcp = lambda i: nomes_mcp.get(i) or (tr("conector ", "connector ") + i[:8] if re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", i) else i)
    # Subagentes: cada um tem a sua transcricao em <projeto>/<sessao>/subagents/*.jsonl (fora do glob acima)
    sub = {"arquivos": 0, "pedidos": 0, "ctx": 0, "saida": 0, "sessoes": set(), "modelo": Counter(), "gasto": 0.0,
           "imagens": 0, "imagens_por": Counter(),
           "tipos": {},        # (tipo, modelo) -> quantos subagentes, pedidos, custo, custo do advisor e chamadas a ele
           "por_sessao": {}}   # sessao -> [subagentes, custo, tipos]
    for f in PROJETOS.glob("*/*/subagents/*.jsonl"):
        if f.stat().st_mtime < limite or (a.projeto and a.projeto.lower() not in f.parent.parent.parent.name.lower()):
            continue
        pedidos, _, imgs, extra = analisar(f, validade_cache=5, desde=desde, contados=contados)
        if not pedidos:
            continue
        medida.update(extra["medida"])
        sub["imagens"] += imgs
        sub["imagens_por"].update(extra["imagens_por"])
        plugin.update(extra["plugin"])
        usos.update(extra["usos"])
        sub["arquivos"] += 1
        sub["sessoes"].add(f.parent.parent.name)
        sub["pedidos"] += len(pedidos)
        sub["ctx"] += sum(q["ctx"] for q in pedidos.values())
        sub["saida"] += sum(q["saida"] for q in pedidos.values())
        tipo = tipo_subagente(f)
        dela = sub["por_sessao"].setdefault(f.parent.parent.name, [0, 0.0, Counter()])
        dela[0] += 1
        dela[2][tipo] += 1
        for q in pedidos.values():
            c, modelo = custo(q), q["modelo"].replace("claude-", "")
            sub["modelo"][modelo] += 1
            sub["gasto"] += sum(c.values())
            dela[1] += sum(c.values())
            sub["tipos"].setdefault((tipo, modelo), Counter()).update(
                pedidos=1, custo=sum(c.values()), advisor=c["advisor"], chamadas=len(q["outros"]))
        for modelo in {q["modelo"].replace("claude-", "") for q in pedidos.values()}:
            sub["tipos"][(tipo, modelo)]["n"] += 1
    razao = medida["chars"] / medida["tokens"] if medida["n"] >= AMOSTRA else CHARS_TOKEN
    em_tokens = lambda chars, imgs: int(chars / razao) + imgs * 1500
    for chars, imgs, nome in trazidos:
        por_ferramenta[nome] += em_tokens(chars, imgs)
        chamadas[nome] += 1
        maiores.append((em_tokens(chars, imgs), nome))
    for chars, imgs, nome in ficaram:
        permanencia[nome] += em_tokens(chars, imgs)
    if not total_pedidos:
        print(tr("As conversas do período não têm pedidos com contagem de tokens.",
                 "The conversations in this period have no requests with token counts."))
        return 0
    media = total_ctx // total_pedidos
    print(tr(f"# Raio-x do consumo: últimos {a.dias} dias\n", f"# Usage X-ray: last {a.dias} days\n"))
    print(tr(f"{len(sessoes)} sessões, {total_pedidos} pedidos ao modelo.",
             f"{len(sessoes)} sessions, {total_pedidos} requests to the model."))
    print(tr(f"- **Contexto relido:** {mil(total_ctx)} no total, média de {mil(media)} por pedido. É o que mais pesa.",
             f"- **Context reread:** {mil(total_ctx)} in total, average of {mil(media)} per request. This weighs the most."))
    print(tr(f"- **Saída gerada** (texto, chamadas e pensamento): {mil(total_saida)}.",
             f"- **Output generated** (text, calls and thinking): {mil(total_saida)}."))
    print(tr(f"- **Imagens** nos resultados de ferramenta: {total_imgs}", f"- **Images** in tool results: {total_imgs}")
          + ((tr(f" (mais {sub['imagens']} nos subagentes).", f" (plus {sub['imagens']} in subagents).")) if sub["imagens"] else "."))
    com_modelo = max(1, sum(por_modelo.values()))
    print(tr("- **Pedidos por modelo:** ", "- **Requests by model:** ")
          + ", ".join(f"{m} {n * 100 // com_modelo}%" for m, n in por_modelo.most_common(4)))
    if mensagens:
        print(tr(f"- **Pedidos por mensagem sua:** {total_pedidos / mensagens:.0f} ({mensagens} mensagens). Cada ida e "
                 "volta de ferramenta é um pedido que relê o contexto.",
                 f"- **Requests per message you sent:** {total_pedidos / mensagens:.0f} ({mensagens} messages). Each tool "
                 "round trip is a request that rereads the context."))
    if sozinhas:
        origem = {"tarefa": tr("aviso de tarefa em segundo plano", "a background task notice"),
                  "agente": tr("mensagem de outra sessão ou agente", "a message from another session or agent"),
                  "rotina": tr("rotina agendada", "a scheduled routine"),
                  "app": tr("aviso do app ou script", "an app notice or script")}
        parte = pct(sum(custo_sozinhas.values()), sum(gasto.values()))
        print(tr(f"- **Sem você digitar:** {sum(sozinhas.values())} respostas começaram sozinhas, {parte} do custo das conversas "
                 "principais: ", f"- **Without you typing:** {sum(sozinhas.values())} replies started on their own, {parte} of the "
                 "main conversations' cost: ")
              + ", ".join(tr(f"{n} de {origem[q]}", f"{n} from {origem[q]}") + f" ({pct(custo_sozinhas[q], sum(gasto.values()))})"
                          for q, n in sozinhas.most_common()) + tr(". Não contam como mensagem sua.", ". They do not count as your messages."))
    if busca[0]:
        print(tr(f"- **Busca na conversa principal:** {busca[0]} sequência(s) de {CORRIDA} ou mais pedidos só de leitura "
                 f"(Read, Grep, comandos e consultas que só leem), {busca[1]} pedidos, {pct(busca[2], total_ctx)} do "
                 "contexto relido.",
                 f"- **Search in the main conversation:** {busca[0]} run(s) of {CORRIDA} or more read-only requests "
                 f"(Read, Grep, commands and queries that only read), {busca[1]} requests, {pct(busca[2], total_ctx)} of "
                 "the context reread."))
    total_gasto = sum(gasto.values())
    if total_gasto:
        print(tr("\n## Peso de cada tipo de token (estimativa pelo preço da API)\n",
                 "\n## Weight of each token type (estimated from API prices)\n"))
        print("- " + " · ".join(f"{nome_tipo(tipo)}: {pct(v, total_gasto)}" for tipo, v in gasto.most_common() if v))
        if piso_total:
            print(tr(f"- **Piso fixo** (sistema, ferramentas, skills, CLAUDE.md): uns {mil(piso_total // total_pedidos)} "
                     f"por pedido, {pct(piso_total, total_ctx)} do contexto relido.",
                     f"- **Fixed floor** (system, tools, skills, CLAUDE.md): about {mil(piso_total // total_pedidos)} "
                     f"per request, {pct(piso_total, total_ctx)} of the context reread."))
        if reescritas:
            n = Counter(c for _, c in reescritas)
            print(tr(f"- **Cache reescrito inteiro** {len(reescritas)} vezes ({mil(sum(t for t, _ in reescritas))}, "
                     f"{pct(sum(causas.values()), total_gasto)} do custo): ",
                     f"- **Cache fully rewritten** {len(reescritas)} times ({mil(sum(t for t, _ in reescritas))}, "
                     f"{pct(sum(causas.values()), total_gasto)} of the cost): ")
                  + ", ".join(causa_txt(c, q) for c, q in n.most_common()) + ".")
        if adv["n"]:
            print(tr(f"- **Advisor** (outro modelo chamado no meio da resposta): {adv['n']} chamadas em {len(adv['sessoes'])} "
                     f"sessão(ões), {pct(gasto['advisor'], total_gasto)} do custo das conversas principais. Cada chamada lê a "
                     f"conversa inteira sem cache (média de {mil(adv['entrada'] // adv['n'])}), no modelo dele (",
                     f"- **Advisor** (another model called in the middle of a response): {adv['n']} calls in "
                     f"{len(adv['sessoes'])} session(s), {pct(gasto['advisor'], total_gasto)} of the main conversations' "
                     f"cost. Each call reads the whole conversation without cache (average of "
                     f"{mil(adv['entrada'] // adv['n'])}), on its own model (")
                  + ", ".join(tr(f"{q} no {m}", f"{q} on {m}") for m, q in adv["modelo"].most_common(2)) + ").")
    if peso_aberto and total_gasto:
        titulos = {"ferramentas": tr("Ferramentas do Claude Code", "Claude Code tools"),
                   "mcp": tr("Servidores MCP: ferramentas e instruções", "MCP servers: tools and instructions") if com_ferramentas else
                   tr("Servidores MCP: só instruções e nomes", "MCP servers: instructions and names only"),
                   "sistema": tr("Instruções do Claude Code", "Claude Code instructions"),
                   "skills": tr("Lista de skills", "Skill list"), "subagentes": tr("Lista de subagentes", "Subagent list"),
                   "hooks": tr("Texto dos hooks", "Hook text"), "instrucoes": tr("CLAUDE.md e memória", "CLAUDE.md and memory"),
                   "resto": tr("Avisos do Claude Code e a primeira mensagem", "Claude Code notices and the first message") if com_ferramentas
                   else tr("Ferramentas e o resto (estas conversas não gravaram quais)", "Tools and the rest (these conversations did not record which)")}
        print(tr("\n## De onde vem o piso fixo\n", "\n## Where the fixed floor comes from\n"))
        print(tr(f"O que entra em todo pedido, medido pelo número de caracteres em {len(abertos)} conversa(s) que começaram no período.\n",
                 f"What goes into every request, measured by the number of characters in {len(abertos)} conversation(s) that started in the "
                 "period.\n"))
        print(tr("| Origem | Tokens por pedido | Parte do piso | Os que mais pesam |", "| Source | Tokens per request | Share of the floor | Heaviest |"))
        print("|---|---|---|---|")
        grupos = Counter()
        for (g, _), v in vem_de.items():
            grupos[g] += v
        for g, v in grupos.most_common():
            itens = [(nome_mcp(i) if g == "mcp" else i.replace(str(Path.home()), "~")
                      or tr("suas e do Claude Code", "yours and Claude Code's"), x) for (de, i), x in vem_de.most_common()
                     if de == g and (i or g == "skills") and por_pedido(x) >= 50][:3]
            print(f"| {titulos[g]} | {milhar(por_pedido(v))} | {pct(v, peso_aberto)} | "
                  f"{', '.join(f'{i} {milhar(por_pedido(x))}' for i, x in itens)} |")
    ajuste = ajuste_compactacao()
    # Onde compacta hoje, pelas regras do compactacao.py (com o ajuste do settings.json, se o ambiente nao tiver)
    ponto_hoje = compactacao.ponto(env=dict(os.environ, **({"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": str(ajuste)} if ajuste else {})),
                                   usuario=PROJETOS.parent / "settings.json")
    if any(compactacoes.values()) or ajuste:
        print(tr("\n## Compactações\n", "\n## Compactions\n"))
        nomes = {"por tamanho": tr("Automáticas, por tamanho", "Automatic, by size"),
                 "ociosa": tr("Na volta de uma pausa (resumo feito enquanto você estava fora)",
                              "On return from a break (summary made while you were away)"),
                 "pedida": tr("Pedidas (/compact)", "Requested (/compact)")}
        for tipo, lista in compactacoes.items():
            validos = sorted(t for t, _ in lista if t)  # sem o tamanho no metadado, conta mas fica fora da mediana
            if lista:
                print(f"- **{nomes[tipo]}:** {len(lista)}"
                      + (tr(f", com o contexto em {mil(validos[len(validos) // 2])} (mediana)",
                            f", with the context at {mil(validos[len(validos) // 2])} (median)") if validos else "") + ".")
        if ajuste:
            # Com o ajuste, as compactacoes por tamanho ficaram em util x pct (392 a 396 mil com 40%)
            ponto = ponto_hoje
            tam = compactacoes["por tamanho"]
            acima = [t for t, _ in tam if t > ponto * 1.15]
            datadas = [(q, t) for t, q in tam if t and q]
            # O ajuste comeca a valer na primeira compactacao no ponto: separa o antes e o depois dela
            no_ponto = [q for q, t in datadas if t <= ponto * 1.15]
            inicio = min(no_ponto) if no_ponto else None
            txt = tr(f"- **Ajuste:** CLAUDE_AUTOCOMPACT_PCT_OVERRIDE={ajuste}, para compactar perto de {mil(ponto)} numa janela de 1 milhão.",
                     f"- **Override:** CLAUDE_AUTOCOMPACT_PCT_OVERRIDE={ajuste}, to compact around {mil(ponto)} in a 1M window.")
            if ponto > compactacao.PONTO_AUTO:
                txt += tr(f" Da versão 2.1.334 em diante, o Claude Code já compacta perto de {mil(compactacao.PONTO_AUTO)} sem "
                          "ajuste; com ele, a janela volta a 1 milhão e a compactação vem depois.",
                          f" From version 2.1.334 on, Claude Code already compacts around {mil(compactacao.PONTO_AUTO)} without "
                          "an override; with it, the window goes back to 1M and compaction comes later.")
            if inicio:
                depois = [t for q, t in datadas if q >= inicio]
                antes = sorted(t for q, t in datadas if q < inicio)
                fora = [t for t in depois if t > ponto * 1.15]
                txt += (tr(f" Desde a primeira no ponto ({dia_hora(inicio)}): {len(depois)} por tamanho, ",
                           f" Since the first one at the threshold ({dia_hora(inicio)}): {len(depois)} by size, ")
                        + (tr(f"{len(fora)} passaram dele (sessão aberta antes do ajuste?).",
                              f"{len(fora)} went past it (session opened before the override?).") if fora
                           else tr("todas no ponto.", "all at the threshold.")))
                if antes:
                    txt += tr(f" Antes disso: {len(antes)}, com mediana de {mil(antes[len(antes) // 2])}.",
                              f" Before that: {len(antes)}, with a median of {mil(antes[len(antes) // 2])}.")
                ctx_antes = [c for q, c in tempos if q < inicio]
                ctx_depois = [c for q, c in tempos if q >= inicio]
                if len(ctx_antes) >= 10 and len(ctx_depois) >= 10:
                    txt += tr(f" Contexto médio por pedido: {mil(sum(ctx_antes) // len(ctx_antes))} antes, "
                              f"{mil(sum(ctx_depois) // len(ctx_depois))} depois.",
                              f" Average context per request: {mil(sum(ctx_antes) // len(ctx_antes))} before, "
                              f"{mil(sum(ctx_depois) // len(ctx_depois))} after.")
            elif acima:
                txt += tr(f" {len(acima)} das {len(tam)} por tamanho passaram bem disso.",
                          f" {len(acima)} of the {len(tam)} by size went well past it.")
            if datadas:  # a mais recente diz se pegou: o ajuste so vale nas sessoes abertas depois dele
                q, t = max(datadas)
                txt += (tr(f" A mais recente por tamanho: {dia_hora(q)}, com {mil(t)}",
                           f" The latest by size: {dia_hora(q)}, with {mil(t)}")
                        + (tr(" (passou do ponto: se a sessão foi aberta depois do ajuste, ele não pegou).",
                              " (past the threshold: if the session was opened after the override, it did not take effect).")
                           if t > ponto * 1.15 else tr(", dentro do ponto.", ", at the threshold.")))
            print(txt)
        else:
            print(tr(f"- **Sem ajuste:** o Claude Code compacta perto de {mil(ponto_hoje)}",
                     f"- **No override:** Claude Code compacts around {mil(ponto_hoje)}")
                  + (tr(" (a janela \"auto\" de 400 mil, da versão 2.1.334 em diante; antes, perto de 967 mil).",
                        " (the 400k \"auto\" window, from version 2.1.334 on; before that, around 967k).")
                     if ponto_hoje == compactacao.PONTO_AUTO else
                     tr(", pela janela que você escolheu (autoCompactWindow, /autocompact ou CLAUDE_CODE_AUTO_COMPACT_WINDOW).",
                        ", from the window you chose (autoCompactWindow, /autocompact or CLAUDE_CODE_AUTO_COMPACT_WINDOW).")))
    if sim_real:
        print(tr("\n## Compactar mais cedo (simulação)\n", "\n## Compacting earlier (simulation)\n"))
        print(tr("| Compactar ao passar de | Economia estimada no custo do período |",
                 "| Compact past | Estimated savings on the period's cost |"))
        print("|---|---|")
        for teto in TETOS:
            ganho = (sim_real - sim_teto[teto]) * 100 / total_gasto
            print(tr(f"| {teto // 1000} mil tokens ({teto * 100 // 1_000_000}% de 1 milhão) | {max(0.0, ganho):.0f}% |",
                     f"| {teto // 1000}k tokens ({teto * 100 // 1_000_000}% of 1M) | {max(0.0, ganho):.0f}% |"))
        print(tr("\nConta otimista: o contexto cresce igual e, ao passar do teto, volta ao piso mais um resumo de "
                 f"{RESUMO // 1000} mil tokens; cada compactação lê tudo, escreve o resumo e reescreve o cache. Não conta "
                 "os arquivos que o Claude relê depois de compactar.",
                 "\nOptimistic estimate: the context grows the same way and, past the ceiling, drops back to the floor "
                 f"plus a {RESUMO // 1000}k-token summary; each compaction reads everything, writes the summary and "
                 "rewrites the cache. It does not count the files Claude rereads after compacting."))
    if sub["pedidos"]:
        com_m = sum(sub["modelo"].values()) or 1
        caros = sum(n for m, n in sub["modelo"].items() if "opus" in m or "fable" in m)
        print(tr("\n## Subagentes\n", "\n## Subagents\n"))
        print(tr(f"{sub['arquivos']} subagentes em {len(sub['sessoes'])} sessão(ões), {sub['pedidos']} pedidos.",
                 f"{sub['arquivos']} subagents in {len(sub['sessoes'])} session(s), {sub['pedidos']} requests."))
        print(tr(f"- **Contexto relido:** {mil(sub['ctx'])} ({sub['ctx'] * 100 / (sub['ctx'] + total_ctx):.1f}% de tudo, "
                 f"somando as conversas principais); média de {mil(sub['ctx'] // sub['pedidos'])} por pedido.",
                 f"- **Context reread:** {mil(sub['ctx'])} ({sub['ctx'] * 100 / (sub['ctx'] + total_ctx):.1f}% of the total, "
                 f"counting the main conversations); average of {mil(sub['ctx'] // sub['pedidos'])} per request."))
        print(tr(f"- **Saída gerada:** {mil(sub['saida'])}.", f"- **Output generated:** {mil(sub['saida'])}."))
        if sub["imagens"]:
            print(tr(f"- **Imagens:** {sub['imagens']} ({fontes(sub['imagens_por'])}).",
                     f"- **Images:** {sub['imagens']} ({fontes(sub['imagens_por'])})."))
        if total_gasto:
            parte = sub["gasto"] * 100 / (sub["gasto"] + total_gasto)
            print(tr(f"- **Custo estimado:** {'menos de 0,1' if parte < 0.1 else f'{parte:.1f}'.replace('.', ',')}% de tudo.",
                     f"- **Estimated cost:** {'less than 0.1' if parte < 0.1 else f'{parte:.1f}'}% of the total."))
        print(tr("- **Pedidos por modelo:** ", "- **Requests by model:** ")
              + ", ".join(f"{m} {n * 100 // com_m}%" for m, n in sub["modelo"].most_common(4)))
        tudo = sub["gasto"] + total_gasto
        adv_sub, adv_ch = (sum(x[k] for x in sub["tipos"].values()) for k in ("advisor", "chamadas"))
        if adv_ch:
            print(tr(f"- **Advisor nos subagentes:** {adv_ch} chamada(s), {pct1(adv_sub, tudo)} do custo de tudo. O subagente herda o "
                     "advisor da conversa principal, e cada chamada manda a conversa inteira dele, sem cache.",
                     f"- **Advisor in subagents:** {adv_ch} call(s), {pct1(adv_sub, tudo)} of the total cost. Subagents inherit the "
                     "advisor from the main conversation, and each call sends their whole conversation, without cache."))
        if caros * 2 > com_m:
            print(tr("- Mais da metade dos pedidos dos subagentes foi num modelo caro: para buscar e ler, use o "
                     "limit-stretch:explorador (Haiku), e para tarefa mecânica, o operario (Sonnet).",
                     "- More than half of the subagents' requests ran on an expensive model: for searching and reading, "
                     "use limit-stretch:explorador (Haiku), and for mechanical tasks, operario (Sonnet)."))
        print(tr("\n| Subagente | Modelo | Quantos | Pedidos | Parte do custo de tudo | Só do advisor |",
                 "\n| Subagent | Model | How many | Requests | Share of the total cost | Advisor alone |"))
        print("|---|---|---|---|---|---|")
        ordenados = sorted(sub["tipos"].items(), key=lambda x: -x[1]["custo"])
        linhas = [(t, m, x) for (t, m), x in ordenados[:10]]
        if len(ordenados) > 10:
            linhas.append((tr("outros", "others"), "", sum((x for _, x in ordenados[10:]), Counter())))
        for t, m, x in linhas:
            print(f"| {t} | {m} | {x['n']} | {x['pedidos']} | {pct1(x['custo'], tudo)} | {pct1(x['advisor'], tudo)} |")
    print(tr("\n## Sessões que mais gastaram\n", "\n## Sessions that spent the most\n"))
    print(tr("| Pasta | Sessão | Pedidos | Contexto médio | Maior contexto | Total relido |",
             "| Folder | Session | Requests | Average context | Largest context | Total reread |"))
    print("|---|---|---|---|---|---|")
    for tot, n, med, mx, pasta, sid in sorted(sessoes, reverse=True)[:5]:
        print(f"| {pasta[:40]} | {sid} | {n} | {mil(med)} | {mil(mx)} | {mil(tot)} |")
    suas = [x for x in suas if x[1]]
    if suas and total_gasto:
        print(tr("\n## Mensagens suas que mais custaram\n", "\n## Your messages that cost the most\n"))
        print(tr("Cada mensagem soma os pedidos até a sua próxima: as idas e voltas de ferramenta da resposta a ela e o que "
                 "rodou sozinho depois (avisos de tarefa, rotinas). Muitos pedidos pedem menos idas e voltas; contexto médio "
                 "alto pede passar a limpo e /clear entre as etapas.\n",
                 "Each message adds up the requests until your next one: the tool round trips of the reply to it and what ran "
                 "on its own after it (task notices, routines). Many requests call for fewer round trips; a high average "
                 "context calls for passar-a-limpo and /clear between steps.\n"))
        print(tr("| Mensagem | Pasta | Pedidos | Contexto médio | Parte do custo |",
                 "| Message | Folder | Requests | Average context | Share of cost |"))
        print("|---|---|---|---|---|")
        for c, n, texto, pasta, relido in sorted(suas, key=lambda x: -x[0])[:5]:
            pasta = pasta if len(pasta) <= 30 else "…" + pasta[-29:]  # o fim do nome e o que distingue a pasta
            print(f"| {texto} | {pasta} | {n} | {mil(relido // n)} | {pct(c, total_gasto)} |")
    # Plugins parados: so sem --projeto, que deixaria de fora o uso nas outras pastas
    parados = [] if a.projeto else plugins_parados(usos, razao=razao)
    if parados:
        print(tr(f"\n## Plugins ligados sem uso nos {a.dias} dias\n", f"\n## Plugins enabled but unused in {a.dias} days\n"))
        print(tr("Nenhuma skill, subagente, comando ou ferramenta deles foi usado, e eles não têm hooks. Os nomes e as "
                 "descrições entram no contexto de todo pedido.\n",
                 "None of their skills, subagents, commands or tools were used, and they have no hooks. Their names and "
                 "descriptions go into the context of every request.\n"))
        for nome, tokens, mcp in parados[:8]:
            print(tr(f"- {nome}: uns {tokens} tokens por pedido", f"- {nome}: about {tokens} tokens per request")
                  + (tr(" (mais as ferramentas do servidor MCP dele)", " (plus the tools of its MCP server)") if mcp else ""))
    print(tr("\n## Ferramentas que mais trouxeram texto para o contexto\n", "\n## Tools that brought the most text into the context\n"))
    num = f"{razao:.2f}"
    print(tr(f"Conta com {num.replace('.', ',')} caracteres por token, ", f"Counted at {num} characters per token, ")
          + (tr("medidos nestas conversas.\n", "measured in these conversations.\n") if medida["n"] >= AMOSTRA else
             tr("o padrão: poucos resultados para medir.\n", "the default: too few results to measure.\n")))
    for nome, tokens in por_ferramenta.most_common(5):
        print(f"- {nome}: {mil(tokens)}")
    if permanencia:
        print(tr("\n## Ferramentas que mais pesaram ao ficar no contexto\n",
                 "\n## Tools that weighed the most by staying in the context\n"))
        print(tr("Cada resultado é relido em todos os pedidos seguintes, até a compactação ou o fim da conversa. Aqui vai o "
                 "que isso somou, em parte do contexto relido. Resultado que chegou antes do período fica de fora, mesmo "
                 "relido dentro dele.\n",
                 "Each result is reread in every following request, until compaction or the end of the conversation. Here "
                 "is what that added up to, as a share of the context reread. Results that arrived before the period are "
                 "left out, even if reread within it.\n"))
        for nome, tokens in permanencia.most_common(5):
            print(tr(f"- {nome}: {mil(tokens)} relidos ({pct(tokens, total_ctx)}), de {mil(por_ferramenta[nome])} trazidos",
                     f"- {nome}: {mil(tokens)} reread ({pct(tokens, total_ctx)}), from {mil(por_ferramenta[nome])} brought in"))
    print(tr("\n## O que o plugin fez no período\n", "\n## What the plugin did in the period\n"))
    feitos = [(plugin["regras"], tr("começo(s) de sessão com as regras de economia (início, /clear ou compactação)",
                                    "session start(s) with the saving rules (startup, /clear or compaction)")),
              (plugin["passagem"], tr("aviso(s) para ler a passagem gravada", "notice(s) to read the saved handoff")),
              (plugin["faixa"], tr("aviso(s) de contexto grande", "large-context notice(s)") + (" (" + ", ".join(
                  t for n, t in ((plugin["perto"], tr(f"{plugin['perto']} perto da compactação automática",
                                                      f"{plugin['perto']} close to automatic compaction")),
                                 (plugin["meio"], tr(f"{plugin['meio']} no meio de um turno longo",
                                                     f"{plugin['meio']} in the middle of a long turn"))) if n) + ")"
                  if plugin["perto"] or plugin["meio"] else "")),
              (plugin["cache frio"], tr("aviso(s) de cache frio na volta de uma pausa", "cold-cache notice(s) on return from a break")),
              (plugin["segurada"], tr("leitura(s) inteira(s) de arquivo grande segurada(s)", "full read(s) of a large file held back")),
              (plugin["testes"], tr("bateria(s) de testes com a saída encurtada às últimas linhas",
                                    "test run(s) with the output cut down to the last lines")),
              (plugin["screenshot"], tr("chamada(s) de screenshot do navegador em escala menor",
                                        "browser screenshot call(s) at a smaller scale"))]
    print("\n".join(f"- {n} {txt}" for n, txt in feitos if n)
          or tr("- Nada registrado (o plugin não estava instalado?).", "- Nothing recorded (was the plugin not installed?)."))
    if a.comparar:
        inicio = limite - a.dias * 86400
        antes_arqs = [f for f in PROJETOS.glob("*/*.jsonl") if f.stat().st_mtime >= inicio
                      and (not a.projeto or a.projeto.lower() in f.parent.name.lower())]
        r = resumo_periodo(antes_arqs, datetime.datetime.fromtimestamp(inicio, tz=datetime.timezone.utc), desde)
        print(tr(f"\n## Comparado com os {a.dias} dias antes\n", f"\n## Compared with the {a.dias} days before\n"))
        if not r["pedidos"] or not mensagens or not r["mensagens"]:
            print(tr(f"Sem conversas (ou sem mensagens suas) para comparar nos {a.dias} dias antes.",
                     f"No conversations (or no messages from you) to compare in the {a.dias} days before."))
        else:
            agora = {"mensagens": mensagens, "pedidos": total_pedidos, "ctx": total_ctx, "custo": total_gasto,
                     "advisor": gasto["advisor"], "reescrito": sum(causas.values())}
            print(tr("Conversas principais. O custo é a estimativa pelo preço da API, por mensagem sua (tira o efeito de "
                     "ter trabalhado mais ou menos).\n",
                     "Main conversations. The cost is the estimate from API prices, per message you sent (removes the "
                     "effect of having worked more or less).\n"))
            print(tr(f"| | {a.dias} dias antes | Últimos {a.dias} dias | Mudança |",
                     f"| | {a.dias} days before | Last {a.dias} days | Change |"))
            print("|---|---|---|---|")
            for nome, x, y, txt in [
                    (tr("Mensagens suas", "Your messages"), r["mensagens"], agora["mensagens"], str),
                    (tr("Pedidos ao modelo", "Requests to the model"), r["pedidos"], agora["pedidos"], str),
                    (tr("Pedidos por mensagem sua", "Requests per message you sent"), r["pedidos"] / r["mensagens"],
                     agora["pedidos"] / mensagens, lambda v: f"{v:.0f}"),
                    (tr("Contexto médio por pedido", "Average context per request"), r["ctx"] // r["pedidos"],
                     agora["ctx"] // max(1, total_pedidos), mil),
                    (tr("Custo por mensagem sua", "Cost per message you sent"), r["custo"] / r["mensagens"],
                     agora["custo"] / mensagens, None)]:
                print(f"| {nome} | {txt(x) if txt else '—'} | {txt(y) if txt else '—'} | {variacao(x, y)} |")
            for nome, k in ((tr("Cache reescrito (parte do custo)", "Cache rewritten (share of cost)"), "reescrito"),
                            (tr("Advisor (parte do custo)", "Advisor (share of cost)"), "advisor")):
                print(f"| {nome} | {pct(r[k], r['custo'])} | {pct(agora[k], agora['custo'])} | |")
    grandes = [m for m in maiores if m[0] >= 20_000]
    print(tr("\n## O que mudar\n", "\n## What to change\n"))
    recs = []
    longas = [s for s in sessoes if s[2] >= 150_000]
    if longas:
        recs.append(tr(f"{len(longas)} sessão(ões) trabalharam com mais de 150 mil tokens de contexto em média. Dividir "
                       "por assunto com /clear (ou sessão nova) é a maior economia.",
                       f"{len(longas)} session(s) worked with more than 150k tokens of context on average. Splitting by "
                       "topic with /clear (or a new session) is the biggest saving."))
    if (sim_real and total_gasto and (sim_real - sim_teto[400_000]) * 100 / total_gasto >= 10
            and ponto_hoje > 450_000):  # compactando perto de 400 mil, o que falta e so a sessao aberta antes
        recs.append(tr(f"Compactar ao passar de 400 mil tokens teria cortado uns "
                       f"{(sim_real - sim_teto[400_000]) * 100 / total_gasto:.0f}% do custo do período (conta otimista). "
                       f"Hoje o seu Claude Code compacta perto de {mil(ponto_hoje)}: da versão 2.1.334 em diante, "
                       "/autocompact auto volta ao padrão de 400 mil (tire também o autoCompactWindow e o "
                       "CLAUDE_CODE_AUTO_COMPACT_WINDOW, se tiver).",
                       f"Compacting past 400k tokens would have cut about "
                       f"{(sim_real - sim_teto[400_000]) * 100 / total_gasto:.0f}% of the period's cost (optimistic "
                       f"estimate). Your Claude Code currently compacts around {mil(ponto_hoje)}: from version 2.1.334 "
                       "on, /autocompact auto goes back to the 400k default (also remove autoCompactWindow and "
                       "CLAUDE_CODE_AUTO_COMPACT_WINDOW, if set)."))
    if ajuste and ponto_hoje > compactacao.PONTO_AUTO:
        recs.append(tr(f"O CLAUDE_AUTOCOMPACT_PCT_OVERRIDE={ajuste} agora atrasa a compactação: da versão 2.1.334 em diante, "
                       f"o Claude Code compacta perto de {mil(compactacao.PONTO_AUTO)} sozinho, e o ajuste volta a janela para "
                       f"1 milhão ({mil(ponto_hoje)}). Tire-o do env do settings.json (o instalar.py oferece).",
                       f"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE={ajuste} now delays compaction: from version 2.1.334 on, Claude "
                       f"Code compacts around {mil(compactacao.PONTO_AUTO)} on its own, and the override sets the window "
                       f"back to 1M ({mil(ponto_hoje)}). Remove it from the env in settings.json (instalar.py offers to)."))
    pausas = causas["pausa longa"] + causas["volta do limite de uso"]
    if total_gasto and pausas * 100 / total_gasto >= 3:
        recs.append(tr(f"Voltar a uma conversa grande depois de mais de 1 h (pausa ou fim do limite) reescreveu o cache "
                       f"inteiro: {pct(pausas, total_gasto)} do custo. Antes de sair, a passar-a-limpo grava o estado; "
                       "na volta, /clear e a sessão nova lê a passagem.",
                       f"Returning to a large conversation after more than 1 h (a break or the limit running out) rewrote "
                       f"the whole cache: {pct(pausas, total_gasto)} of the cost. Before leaving, passar-a-limpo saves the "
                       "state; when you return, /clear and the new session reads the handoff."))
    if total_gasto and adv["n"] and gasto["advisor"] * 100 / total_gasto >= 3:
        vezes = (gasto["advisor"] / adv["n"]) / max(1e-9, (total_gasto - gasto["advisor"]) / total_pedidos)
        recs.append(tr(f"O advisor custou {pct(gasto['advisor'], total_gasto)} do período, e cada chamada custou, em média, o "
                       f"mesmo que uns {vezes:.0f} pedidos comuns: ela manda a conversa inteira, sem cache, para o modelo dele, "
                       "e o custo cresce com o tamanho da conversa. Ele custa menos no começo da tarefa, com a conversa ainda "
                       "pequena; numa conversa grande, passe a limpo e chame depois do /clear.",
                       f"The advisor cost {pct(gasto['advisor'], total_gasto)} of the period, and each call cost, on average, "
                       f"as much as about {vezes:.0f} regular requests: it sends the whole conversation, without cache, to "
                       "its own model, and the cost grows with the size of the conversation. It costs less at the start of "
                       "a task, while the conversation is still small; in a large conversation, run passar-a-limpo and call "
                       "it after /clear."))
    tudo = sub["gasto"] + total_gasto
    adv_sub, adv_ch = (sum(x[k] for x in sub["tipos"].values()) for k in ("advisor", "chamadas"))
    if tudo and adv_sub * 100 / tudo >= 3:
        recs.append(tr(f"O advisor chamado dentro dos subagentes custou {pct1(adv_sub, tudo)} de tudo, em {adv_ch} chamada(s). O subagente "
                       "herda o advisor que você ligou, e quem decide se precisa de uma segunda opinião é a conversa principal. Desligue "
                       "com /advisor off (ou CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1 no env do settings.json) antes de uma tarefa que abre muitos.",
                       f"The advisor called inside subagents cost {pct1(adv_sub, tudo)} of the total, in {adv_ch} call(s). Subagents inherit "
                       "the advisor you turned on, and the main conversation is the one that decides whether a second opinion is needed. "
                       "Turn it off with /advisor off (or CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1 in the env of settings.json) before a task that "
                       "opens many."))
    fora = sum(x["n"] for (t, m), x in sub["tipos"].items() if t.endswith("limit-stretch:explorador") and "haiku" not in m)
    if fora:
        todos = sum(x["n"] for (t, _), x in sub["tipos"].items() if t.endswith("limit-stretch:explorador"))
        recs.append(tr(f"O limit-stretch:explorador rodou fora do Haiku em {fora} de {todos} vezes: o `model` do pedido (ou a variável "
                       "CLAUDE_CODE_SUBAGENT_MODEL_FORCE) vale mais que o arquivo dele. Sem o `model`, ele volta ao Haiku.",
                       f"limit-stretch:explorador ran outside Haiku {fora} out of {todos} times: the `model` in the call (or the "
                       "CLAUDE_CODE_SUBAGENT_MODEL_FORCE variable) wins over its own file. Without `model`, it goes back to Haiku."))
    cheias = sorted(((n, c, sid, ts) for sid, (n, c, ts) in sub["por_sessao"].items() if n >= MUITOS_SUBAGENTES), key=lambda x: -x[1])
    if cheias and tudo and sum(c for _, c, *_ in cheias) * 100 / tudo >= 5:
        recs.append(tr(f"{len(cheias)} sessão(ões) abriram {MUITOS_SUBAGENTES} ou mais subagentes: ",
                       f"{len(cheias)} session(s) opened {MUITOS_SUBAGENTES} or more subagents: ")
                    + "; ".join(f"{sid[:8]}, " + tr(f"com {n}", f"with {n}") + f" ({', '.join(f'{t} {q}' for t, q in ts.most_common(3))}) "
                                + tr(f"e {pct(c, tudo)} do custo de tudo", f"and {pct(c, tudo)} of the total cost") for n, c, sid, ts in cheias[:3])
                    + tr(". Antes de uma tarefa assim, combine um teto de subagentes e um modelo barato para os que só leem ou preenchem "
                         "um formato (veja a coluna Modelo).",
                         ". Before a task like that, agree on a cap of subagents and a cheap model for the ones that only read or fill in "
                         "a format (see the Model column)."))
    longos = {}  # CLAUDE.md com mais de LINHAS_CLAUDE_MD linhas -> (linhas, tokens)
    for _, _, c in comecos:
        for arq, n in c["linhas"].items():
            if n > LINHAS_CLAUDE_MD:
                longos[arq] = n, c["partes"][("instrucoes", arq)] / (c["razao"] or CHARS_TOKEN)
    for arq, (n, tokens) in sorted(longos.items(), key=lambda x: -x[1][1])[:3]:
        arq = arq.replace(str(Path.home()), "~")
        recs.append(tr(f"O {arq} tem {n} linhas e entra em todo pedido (uns {milhar(tokens)} tokens). A documentação recomenda menos "
                       f"de {LINHAS_CLAUDE_MD} por arquivo: passe para uma skill o que só serve a um tipo de tarefa e para "
                       ".claude/rules, com paths, o que só vale para parte do código. Dividir com @import não diminui.",
                       f"{arq} has {n} lines and goes into every request (about {milhar(tokens)} tokens). The documentation recommends "
                       f"fewer than {LINHAS_CLAUDE_MD} per file: move what only serves one kind of task to a skill, and what only applies to "
                       "part of the code to .claude/rules, with paths. Splitting it with @import does not shrink it."))
    sem_uso = [] if a.projeto else [(nome_mcp(i), por_pedido(v)) for (g, i), v in vem_de.most_common()
                                    if g == "mcp" and not usos.get("mcp__" + i) and por_pedido(v) >= 300]
    if sem_uso and total_ctx and sum(v for _, v in sem_uso) * total_pedidos * 100 >= total_ctx:
        recs.append(tr(f"Servidores MCP sem nenhum uso nos {a.dias} dias põem uns {mil(sum(v for _, v in sem_uso))} em cada pedido: ",
                       f"MCP servers with no use at all in {a.dias} days put about {mil(sum(v for _, v in sem_uso))} into every request: ")
                    + ", ".join(f"{i} ({milhar(v)})" for i, v in sem_uso[:5])
                    + tr(". Desligue os que você não usa em /mcp ou nos conectores do app (os do próprio app podem não ter essa opção).",
                         ". Turn off the ones you do not use in /mcp or in the app's connectors (the app's own ones may not have that option)."))
    if total_gasto and custo_sozinhas["rotina"] * 100 / total_gasto >= 5:
        n, qtos = sozinhas["rotina"], pedidos_sozinhas["rotina"]
        recs.append(tr(f"Rotinas agendadas e ciclos de /loop rodaram {n} vezes sem você digitar e levaram "
                       f"{pct(custo_sozinhas['rotina'], total_gasto)} do custo das conversas principais: em média, {qtos / n:.0f} pedido(s) "
                       f"por vez, cada um relendo {mil(ctx_sozinhas['rotina'] // qtos)}. Rode-os numa conversa só deles e curta, combine "
                       "quando param (número de vezes ou condição) e aumente o intervalo se quase nunca há novidade.",
                       f"Scheduled routines and /loop cycles ran {n} times without you typing and took "
                       f"{pct(custo_sozinhas['rotina'], total_gasto)} of the main conversations' cost: on average, {qtos / n:.0f} "
                       f"request(s) each time, each one rereading {mil(ctx_sozinhas['rotina'] // qtos)}. Run them in a short conversation "
                       "of their own, set when they stop (number of runs or a condition) and widen the interval if there is rarely news."))
    if total_gasto and causas["troca de modelo"] * 100 / total_gasto >= 2:
        recs.append(tr(f"Trocar de modelo no meio da conversa reescreveu o cache: {pct(causas['troca de modelo'], total_gasto)} "
                       "do custo. Escolha o modelo no começo e troque só ao mudar de assunto.",
                       f"Switching models in the middle of the conversation rewrote the cache: "
                       f"{pct(causas['troca de modelo'], total_gasto)} of the cost. Pick the model at the start and switch "
                       "only when changing topics."))
    if total_pedidos / max(1, len(sessoes)) > 150:
        total_ch = sum(chamadas.values())
        mais = ", ".join(f"{nome} ({n}, {pct(n, total_ch)})" for nome, n in chamadas.most_common(2))
        recs.append(tr("Muitos pedidos por sessão: juntar numa mensagem só as chamadas de ferramenta independentes "
                       "diminui as idas e voltas", "Many requests per session: putting independent tool calls in a single "
                       "message cuts down the round trips")
                    + (tr(f". As mais chamadas: {mais}. Juntar várias consultas numa chamada só (um script que faz tudo, "
                          "comandos encadeados) corta pedidos inteiros",
                          f". The most called: {mais}. Combining several queries into a single call (a script that does "
                          "it all, chained commands) cuts whole requests") if total_ch else "") + ".")
    if grandes:
        recs.append(tr(f"{len(grandes)} resultado(s) de ferramenta passaram de 20 mil tokens (o maior: {grandes and max(grandes)[1]}, "
                       f"{mil(max(grandes)[0])}). Grep, offset/limit e head/tail evitam isso; leitura ampla vai para o explorador.",
                       f"{len(grandes)} tool result(s) went over 20k tokens (the largest: {grandes and max(grandes)[1]}, "
                       f"{mil(max(grandes)[0])}). Grep, offset/limit and head/tail avoid this; broad reading goes to explorador."))
    if permanencia and total_ctx:
        nome, tokens = permanencia.most_common(1)[0]
        if tokens * 100 / total_ctx >= 10:
            media = por_ferramenta[nome] // max(1, chamadas[nome])
            txt = tr(f"Os resultados de {nome} ficaram no contexto e foram relidos nos pedidos seguintes: "
                     f"{pct(tokens, total_ctx)} de todo o contexto relido, de {chamadas[nome]} chamadas com média de {media} tokens. ",
                     f"The results of {nome} stayed in the context and were reread in the following requests: "
                     f"{pct(tokens, total_ctx)} of all the context reread, from {chamadas[nome]} calls averaging {media} tokens. ")
            if media < PEQUENO:  # resultado pequeno: o peso vem de a conversa ser longa, nao do tamanho de cada um
                txt += tr("Cada resultado já é pequeno; o peso vem de a conversa ser longa. Compactar mais cedo e /clear entre "
                          "assuntos cortam isso; encurtar a saída quase não muda.",
                          "Each result is already small; the weight comes from the conversation being long. Compacting "
                          "earlier and /clear between topics cut this; shortening the output barely changes it.")
            else:
                txt += tr("Trazer só o trecho que importa (Grep, offset/limit, head/tail, texto em vez de imagem) ou mandar a "
                          "leitura ampla ao explorador corta isso em cada pedido até a compactação.",
                          "Bringing in only the part that matters (Grep, offset/limit, head/tail, text instead of images) or "
                          "sending broad reading to explorador cuts this in every request until compaction.")
            recs.append(txt)
    if total_imgs + sub["imagens"] >= 20:
        if total_imgs:
            txt = tr(f"{total_imgs} imagens nos resultados de ferramenta ({fontes(imagens_por)})",
                     f"{total_imgs} images in tool results ({fontes(imagens_por)})") + (
                tr(f" e mais {sub['imagens']} nos subagentes ({fontes(sub['imagens_por'])})",
                   f" and {sub['imagens']} more in subagents ({fontes(sub['imagens_por'])})") if sub["imagens"] else "")
        else:
            txt = tr(f"{sub['imagens']} imagens nos resultados de ferramenta dos subagentes ({fontes(sub['imagens_por'])})",
                     f"{sub['imagens']} images in the subagents' tool results ({fontes(sub['imagens_por'])})")
        recs.append((txt + tr(". Cada uma fica no contexto e é relida em todos os pedidos seguintes. ",
                              ". Each one stays in the context and is reread in every following request. ")
                     + conselho_imagens(imagens_por + sub["imagens_por"])).strip())
    # Busca longa na conversa principal: no explorador ela roda com o contexto pequeno. Abaixo de 5% do relido, delegar
    # quase nao muda (medido em 05/12: 0,9%), e o subagente tambem custa para comecar.
    if total_ctx and busca[2] * 100 / total_ctx >= 5:
        recs.append(tr(f"A conversa principal fez {busca[0]} sequência(s) de {CORRIDA} ou mais pedidos só de leitura, que "
                       f"releram {pct(busca[2], total_ctx)} do contexto (média de {mil(busca[2] // busca[1])} por pedido). "
                       "Essa busca no subagente limit-stretch:explorador (Haiku) roda com o contexto pequeno e devolve "
                       "só o resumo.",
                       f"The main conversation made {busca[0]} run(s) of {CORRIDA} or more read-only requests, which "
                       f"reread {pct(busca[2], total_ctx)} of the context (average of {mil(busca[2] // busca[1])} per "
                       "request). That search in the limit-stretch:explorador subagent (Haiku) runs with a small context "
                       "and returns only the summary."))
    turnos_longos = [x for x in caras if x[1] >= TURNO_LONGO]
    parte_longos = sum(x[0] for x in turnos_longos) * 100 / total_gasto if total_gasto else 0
    if parte_longos >= 30:
        ctx_longos = sum(x[2] * x[1] for x in turnos_longos) // sum(x[1] for x in turnos_longos)
        recs.append(tr(f"{len(turnos_longos)} mensagem(ns) viraram turnos de {TURNO_LONGO} ou mais pedidos e levaram "
                       f"{parte_longos:.0f}% do custo, com contexto médio de {mil(ctx_longos)}: cada pedido do turno relê a "
                       "conversa inteira. Numa tarefa longa (fila de itens, trabalhar até um teto de uso), comece numa "
                       "conversa limpa (passar a limpo e /clear antes) e mande cada item independente para o subagente "
                       f"limit-stretch:etapa: ele usa o mesmo modelo, começa com uns {mil(PISO_ETAPA)} de contexto (o "
                       "general-purpose começa com uns 49 mil, por carregar todas as ferramentas) e devolve só o resumo.",
                       f"{len(turnos_longos)} message(s) turned into turns of {TURNO_LONGO} or more requests and took "
                       f"{parte_longos:.0f}% of the cost, with an average context of {mil(ctx_longos)}: each request in "
                       "the turn rereads the whole conversation. For a long task (a queue of items, working up to a usage "
                       "cap), start in a clean conversation (passar-a-limpo and /clear first) and send each independent "
                       f"item to the limit-stretch:etapa subagent: it uses the same model, starts with about "
                       f"{mil(PISO_ETAPA)} of context (general-purpose starts with about 49k, since it loads every tool) "
                       "and returns only the summary.")
                    + (tr(f" Simulado nesses turnos, com um item a cada {ITEM_ETAPA} pedidos: uns "
                          f"{etapas * 100 / total_gasto:.0f}% a menos no custo total (otimista: não conta o que cada "
                          "item precisaria reler).",
                          f" Simulated on those turns, with one item every {ITEM_ETAPA} requests: about "
                          f"{etapas * 100 / total_gasto:.0f}% less in the total cost (optimistic: does not count what each "
                          "item would need to reread).") if etapas * 100 / total_gasto >= 1 else ""))
    soma = sum(t for _, t, _ in parados)
    if parados and total_ctx and (soma * total_pedidos * 200 >= total_ctx or any(m for *_, m in parados)):  # 0,5% ou MCP
        recs.append(tr(f"Plugins ligados e sem uso nos {a.dias} dias ({', '.join(n for n, *_ in parados[:4])}) põem uns "
                       f"{soma} tokens em cada pedido ({pct(soma * total_pedidos, total_ctx)} do contexto relido)",
                       f"Plugins enabled but unused in {a.dias} days ({', '.join(n for n, *_ in parados[:4])}) put about "
                       f"{soma} tokens in every request ({pct(soma * total_pedidos, total_ctx)} of the context reread)")
                    + (tr(", mais as ferramentas MCP", ", plus the MCP tools") if any(m for *_, m in parados) else "")
                    + tr(". Desligue os que não vai usar tão cedo (/plugin, aba Installed; ou false no enabledPlugins do "
                         "settings.json) e ligue de novo quando precisar.",
                         ". Turn off the ones you won't use soon (/plugin, Installed tab; or false in enabledPlugins in "
                         "settings.json) and turn them back on when you need them."))
    print("\n".join(f"{i}. {r}" for i, r in enumerate(recs, 1))
          or tr("Nada fora do comum neste período.", "Nothing out of the ordinary in this period."))
    return 0


if __name__ == "__main__":
    sys.exit(principal())
