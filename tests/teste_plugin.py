# Testa as pecas do LimitStretch: os hooks com entradas de exemplo, a linha de status, o raio-x, o instalador num
# settings.json de teste e os manifestos. Uso: py -3 tests/teste_plugin.py   (codigo 1 se algum caso falhar)
# No Mac e no Linux: python3 tests/teste_plugin.py
import json
import os
import time
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PLUGIN = RAIZ / "plugins" / "limit-stretch"
SCRIPTS = PLUGIN / "scripts"
TMP = Path(tempfile.mkdtemp(prefix="promocao-teste-"))
# Identifica as sessoes de teste desta rodada. O numero do processo nao serve: o Windows o reaproveita, e o estado que
# o aviso de contexto guarda de uma rodada antiga faria a nova falhar.
RODADA = TMP.name
# O ponto da compactacao le o settings.json do usuario e variaveis do Claude Code: os testes usam uma pasta vazia e
# nenhuma dessas variaveis, para o resultado nao depender deste computador.
os.environ["CLAUDE_CONFIG_DIR"] = str(TMP / "config")
# As verificacoes conferem trechos do texto em portugues; as de ingles pedem PROMOCAO_IDIOMA=en caso a caso.
os.environ["PROMOCAO_IDIOMA"] = "pt"
for _v in ("CLAUDE_CODE_AUTO_COMPACT_WINDOW", "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"):
    os.environ.pop(_v, None)
falhas = []


def achar_shell():
    """O shell onde o Claude Code roda os hooks: sh no Mac e no Linux; no Windows, o Git Bash, que pode nao estar no
    PATH (o bash.exe do System32 e o do WindowsApps abrem o WSL e nao servem)."""
    if os.name != "nt":
        return shutil.which("sh")
    candidatos = [os.environ.get("CLAUDE_CODE_GIT_BASH_PATH")]
    git = shutil.which("git")
    for pasta in list(Path(git).resolve().parents if git else [])[:3]:
        candidatos += [pasta / "bin" / "bash.exe", pasta / "usr" / "bin" / "bash.exe"]
    candidatos += [shutil.which("bash"), shutil.which("sh")]
    for c in candidatos:
        if c and Path(c).is_file() and not any(x in str(c).lower() for x in ("system32", "windowsapps")):
            return str(c)
    return None


SH = achar_shell()


def confere(cond, nome):
    print(("ok   " if cond else "FALHA ") + nome)
    if not cond:
        falhas.append(nome)


def hook(script, entrada, env=None):
    # Como o Claude Code faz: manda UTF-8 e le a saida como UTF-8 (sem PYTHONIOENCODING, como no hook de verdade).
    ambiente = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    r = subprocess.run([sys.executable, "-I", "-S", str(SCRIPTS / script)],
                       input=json.dumps(entrada, ensure_ascii=False).encode("utf-8"),
                       capture_output=True, env=dict(ambiente, **(env or {})), timeout=30)
    saida = r.stdout.decode("utf-8").strip()
    return r.returncode, (json.loads(saida) if saida else None)


# manifestos e frontmatter
mk = json.loads((RAIZ / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
pj = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
hk = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))
confere(mk["plugins"][0]["name"] == pj["name"] == "limit-stretch" and (RAIZ / mk["plugins"][0]["source"]).is_dir(),
        "marketplace.json e plugin.json batem, e a fonte existe")
# O Claude Code só entrega uma atualização quando a versão do plugin.json muda: ela tem de estar no CHANGELOG, e a
# entrada do marketplace não pode trazer outra.
confere(re.fullmatch(r"\d+\.\d+\.\d+", pj.get("version", "")) and pj.get("homepage") and pj.get("repository")
        and mk["plugins"][0].get("version", pj.get("version")) == pj.get("version")
        and f"## [{pj.get('version')}]" in (RAIZ / "CHANGELOG.md").read_text(encoding="utf-8"),
        "plugin.json com versão semver, homepage e repository, e a versão está no CHANGELOG.md")
comandos = [h["command"] for ev in hk["hooks"].values() for m in ev for h in m["hooks"]]
confere(all((SCRIPTS / re.search(r"scripts/(\w+\.py)", c).group(1)).exists() for c in comandos), "todo hook aponta para script que existe")
for md in [PLUGIN / "agents" / "explorador.md", PLUGIN / "agents" / "operario.md", PLUGIN / "agents" / "etapa.md",
           PLUGIN / "skills" / "render-mais" / "SKILL.md"]:
    t = md.read_text(encoding="utf-8")
    confere(t.startswith("---") and re.search(r"^name: \S+", t, re.M) and re.search(r"^description: .{40,}", t, re.M),
            f"frontmatter de {md.parent.name}/{md.name}")
confere("model: haiku" in (PLUGIN / "agents" / "explorador.md").read_text(encoding="utf-8")
        and "model: sonnet" in (PLUGIN / "agents" / "operario.md").read_text(encoding="utf-8"), "explorador Haiku, operario Sonnet")
_etapa = (PLUGIN / "agents" / "etapa.md").read_text(encoding="utf-8")
confere("model: inherit" in _etapa and re.search(r"^tools: Read, Edit, Write, Bash, Grep, Glob$", _etapa, re.M),
        "etapa: mesmo modelo da conversa e só 6 ferramentas (sem MCP, para começar com o contexto pequeno)")
_agentes = {n: (PLUGIN / "agents" / f"{n}.md").read_text(encoding="utf-8") for n in ("explorador", "operario", "etapa")}
confere(all("Não chame o advisor" in t for t in _agentes.values())
        and all("Não mude um teste para ele passar" in _agentes[n] and "copiadas como saíram" in _agentes[n]
                and "na primeira linha, com o motivo" in _agentes[n] for n in ("operario", "etapa")),
        "subagentes: nenhum chama o advisor; operario e etapa não mexem em teste, dizem quando não deu e trazem a saída real")
_desc_operario = re.search(r"^description: (.+)$", _agentes["operario"], re.M).group(1)
confere("Escreva só o necessário: o menor código que resolve o pedido" in _agentes["etapa"]
        and "model haiku" in _desc_operario and "haiku model" in _desc_operario and ": " not in _desc_operario,
        "etapa escreve só o necessário; a descrição do operario diz quando pedir o Haiku (e continua sendo um YAML válido)")

# regras.py
c, o = hook("regras.py", {"hook_event_name": "SessionStart", "source": "startup"})
regras_pt = o["hookSpecificOutput"]["additionalContext"] if o else ""  # o texto de verdade, para o raio-x adiante
confere("não passe `model`" in regras_pt and "critério de pronto" in regras_pt, "regras: chamar os subagentes sem o model e com o pedido completo")
confere("(Sonnet; troca simples, com `model: haiku`)" in regras_pt, "regras: o Haiku no operario, só numa troca simples")
confere(c == 0 and "limit-stretch:explorador" in regras_pt and regras_pt.startswith("O usuário instalou o plugin LimitStretch"),
        "SessionStart devolve as regras")
confere("O advisor manda a conversa inteira, sem cache" in o["hookSpecificOutput"]["additionalContext"],
        "regras: lembra que o advisor relê a conversa inteira sem cache (chamar cedo, sem repetir em conversa grande)")

proj = TMP / "projeto com acentuação"
(proj / ".claude").mkdir(parents=True)
c, o = hook("regras.py", {"hook_event_name": "SessionStart", "source": "clear", "cwd": str(proj)})
confere(c == 0 and "Passagem" not in o["hookSpecificOutput"]["additionalContext"], "sem passagem: só as regras")
(proj / ".claude" / "passagem.md").write_text("# Passagem\nPróximo passo: x\n", encoding="utf-8")
c, o = hook("regras.py", {"hook_event_name": "SessionStart", "source": "clear", "cwd": str(proj)})
ctx = o["hookSpecificOutput"]["additionalContext"]
confere("Passagem de trabalho" in ctx and str(proj / ".claude" / "passagem.md") in ctx,
        "depois do /clear: aponta a passagem (caminho com acento)")
c, o = hook("regras.py", {"hook_event_name": "SessionStart", "source": "compact", "cwd": str(proj)})
confere("Passagem" not in o["hookSpecificOutput"]["additionalContext"], "depois do /compact: não aponta (o resumo já tem o estado)")
velho = time.time() - 30 * 3600
os.utime(proj / ".claude" / "passagem.md", (velho, velho))
c, o = hook("regras.py", {"hook_event_name": "SessionStart", "source": "clear", "cwd": str(proj)})
confere("há 30 h" in o["hookSpecificOutput"]["additionalContext"], "passagem de 30 h ainda vale (pausa de um dia) e diz a idade em horas")
velho = time.time() - 49 * 3600
os.utime(proj / ".claude" / "passagem.md", (velho, velho))
c, o = hook("regras.py", {"hook_event_name": "SessionStart", "source": "clear", "cwd": str(proj)})
confere("Passagem" not in o["hookSpecificOutput"]["additionalContext"], "passagem com mais de 48 h é ignorada")
# Sessão aberta por outra, que só compartilha a pasta: o .claude é barrado e a passagem vai para a pasta de dados do plugin
dados = TMP / "dados-do-plugin"
(dados / "passagens").mkdir(parents=True)
pd = dados / "passagens" / "2026-12-05-0130.md"
pd.write_text(f"Pasta: `{str(proj).replace(os.sep, '/')}`\n# Passagem\n", encoding="utf-8")
(dados / "passagens" / "2026-12-05-0100.md").write_text(f"Pasta: {TMP / 'outra'}\n# Passagem\n", encoding="utf-8")
c, o = hook("regras.py", {"hook_event_name": "SessionStart", "source": "clear", "cwd": str(proj)}, {"CLAUDE_PLUGIN_DATA": str(dados)})
ctx = o["hookSpecificOutput"]["additionalContext"] if o else ""
confere("Passagem de trabalho" in ctx and "2026-12-05-0130.md" in ctx and "0100" not in ctx,
        "passagem na pasta de dados do plugin: acha a desta pasta pela linha Pasta (com crases e /), não a de outra")
tres_h = time.time() - 3 * 3600
os.utime(pd, (tres_h, tres_h))
(proj / ".claude" / "passagem.md").write_text("# Passagem\n", encoding="utf-8")
c, o = hook("regras.py", {"hook_event_name": "SessionStart", "source": "clear", "cwd": str(proj)}, {"CLAUDE_PLUGIN_DATA": str(dados)})
ctx = o["hookSpecificOutput"]["additionalContext"] if o else ""
confere(str(proj / ".claude" / "passagem.md") in ctx and "0130" not in ctx, "passagem nos dois lugares: vale a mais recente")
skp = (PLUGIN / "skills" / "passar-a-limpo" / "SKILL.md").read_text(encoding="utf-8")
confere(skp.startswith("---\nname: passar-a-limpo\ndescription: "), "skill passar-a-limpo com frontmatter válido")
confere("${CLAUDE_PLUGIN_DATA}/passagens/" in skp and "Pasta: <caminho absoluto" in skp,
        "skill passar-a-limpo: com o .claude barrado, grava na pasta de dados do plugin com a linha Pasta que o hook procura")

# guarda_leitura.py
grande = TMP / "grande.py"
grande.write_text("x = 1\n" * 5000, encoding="utf-8")
pequeno = TMP / "pequeno.py"
pequeno.write_text("x = 1\n" * 50, encoding="utf-8")
base = {"session_id": "s1", "tool_name": "Read"}
c, o = hook("guarda_leitura.py", {**base, "tool_input": {"file_path": str(grande)}})
confere(o and o["hookSpecificOutput"]["permissionDecision"] == "deny" and "5000 linhas" in o["hookSpecificOutput"]["permissionDecisionReason"],
        "Read inteiro de arquivo grande é segurado")
c, o = hook("guarda_leitura.py", {**base, "tool_input": {"file_path": str(grande)}})
confere(o is None, "repetir o mesmo Read libera")
c, o = hook("guarda_leitura.py", {**base, "tool_input": {"file_path": str(grande), "offset": 100, "limit": 50}})
confere(o is None, "Read com offset/limit passa")
c, o = hook("guarda_leitura.py", {**base, "tool_input": {"file_path": str(pequeno)}})
confere(o is None, "arquivo pequeno passa")
c, o = hook("guarda_leitura.py", {**base, "tool_input": {"file_path": str(TMP / "nao-existe.py")}})
confere(o is None and c == 0, "arquivo que não existe passa (o Read dá o erro)")
acento = TMP / "relatório-ação.py"
acento.write_text("x = 1\n" * 5000, encoding="utf-8")
c, o = hook("guarda_leitura.py", {**base, "tool_input": {"file_path": str(acento)}})
confere(o and o["hookSpecificOutput"]["permissionDecision"] == "deny", "caminho com acento é lido certo (entrada em UTF-8)")
c, o = hook("guarda_leitura.py", {"session_id": "s2", "tool_input": {"file_path": str(grande)}}, {"PROMOCAO_LEITURA_MAX_LINHAS": "9000", "PROMOCAO_LEITURA_MAX_KB": "500"})
confere(o is None, "limites ajustáveis por variável de ambiente")
medido = TMP / "medido.log"  # em bytes: no Windows, o write_text trocaria o fim de linha e mudaria o tamanho
medido.write_bytes((b"x" * 99 + b"\n") * 2300)
for lingua, trecho in (("pt", "uns 104 mil tokens"), ("en", "about 104k tokens")):
    c, o = hook("guarda_leitura.py", {"session_id": f"medida-{lingua}-{RODADA}", "tool_input": {"file_path": str(medido)}}, {"PROMOCAO_IDIOMA": lingua})
    confere(o and trecho in o["hookSpecificOutput"]["permissionDecisionReason"],
            f"guarda de leitura ({lingua}): conta 2,2 caracteres por token, como o raio-x mediu (230 mil são uns 104 mil tokens, e não 57 mil)")

# encurtar_testes.py
def bash(cmd, **extra):
    return hook("encurtar_testes.py", {"tool_name": "Bash", "tool_input": {"command": cmd, "description": "x", **extra}})[1]

o = bash("py -3 -m pytest tests -q")
confere(o and o["hookSpecificOutput"]["updatedInput"]["command"].endswith("| tail -n 150")
        and "set -o pipefail" in o["hookSpecificOutput"]["updatedInput"]["command"]
        and o["hookSpecificOutput"]["updatedInput"]["description"] == "x", "pytest ganha tail com pipefail e mantém os outros campos")
for cmd in ("npm test", "npm run test", "mvn -q test", "./gradlew test", "go test ./...", "cargo test", "dotnet test", "pytest -x"):
    confere(bash(cmd) is not None, f"encurta: {cmd}")
for cmd in ("pytest | tee log.txt", "npm test > saida.txt", "git status", "py -3 -m pytest && echo ok", "ls tests", "npm install"):
    confere(bash(cmd) is None, f"não mexe: {cmd}")
confere(bash("npm test", run_in_background=True) is None, "não mexe em comando em segundo plano")
# o comando reescrito roda de verdade no bash e mantém o código de saída do teste
falhando = TMP / "test_falha.py"
falhando.write_text("def test_x():\n    assert 1 == 2\n", encoding="utf-8")
PY = "py -3" if shutil.which("py") else "python3"  # no Mac e no Linux nao ha py: o teste passaria sem rodar nada
saida = bash(f"{PY} -m pytest {falhando.as_posix()} -q")
novo = saida["hookSpecificOutput"]["updatedInput"]["command"] if saida else "false"
# O comando reescrito vai para a ferramenta Bash do Claude Code (bash, ou zsh no Mac), nao para o sh dos hooks: o sh do
# Ubuntu (dash) pode nao ter pipefail.
BASH = SH if os.name == "nt" else shutil.which("bash")
r = subprocess.run([BASH or "bash", "-c", novo], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
# o Python tem de ter rodado (sem pytest instalado, ele diz isso): "comando nao encontrado" tambem sairia com erro
confere(r.returncode != 0 and ("failed" in r.stdout or "No module named pytest" in r.stdout),
        "pipefail: teste que falha continua saindo com erro")

# aviso_contexto.py
transc = TMP / "t.jsonl"
def usa(n):
    transc.write_text(json.dumps({"type": "assistant", "message": {"usage": {"input_tokens": 10, "cache_read_input_tokens": n, "cache_creation_input_tokens": 0}}}) + "\n", encoding="utf-8")
    return hook("aviso_contexto.py", {"session_id": "ctx-teste-" + RODADA, "transcript_path": str(transc)})[1]
confere(usa(90_000) is None, "contexto pequeno: sem aviso")
o = usa(160_000)
confere(o and "160 mil" in o["systemMessage"] and "/clear" in o["systemMessage"]
        and o["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit", "passa de 150 mil: avisa")
confere(usa(170_000) is None, "mesma faixa: não repete")
o = usa(320_000)
confere(o is not None and "mais de 1 h" in o["systemMessage"] and "Passe a limpo antes" in o["systemMessage"],
        "faixa nova (300 mil): avisa de novo e lembra de passar a limpo antes de uma pausa longa")
confere(usa(50_000) is None and usa(160_000) is not None, "depois de compactar, volta a avisar")
# No meio de um turno longo (PostToolUse): só a partir da 20ª chamada, uma vez por faixa, com estado próprio
def chamada(n, sid, extra=None):
    transc.write_text(json.dumps({"type": "assistant", "message": {"usage": {"input_tokens": 10, "cache_read_input_tokens": n,
                                                                             "cache_creation_input_tokens": 0}}}) + "\n", encoding="utf-8")
    return hook("aviso_contexto.py", dict({"session_id": f"meio-{sid}-{RODADA}", "transcript_path": str(transc),
                                           "hook_event_name": "PostToolUse"}, **(extra or {})))[1]
confere(all(chamada(160_000, "a") is None for _ in range(19)), "no meio do turno: antes da 20ª chamada, não avisa")
o = chamada(160_000, "a")
confere(o and o["hookSpecificOutput"]["hookEventName"] == "PostToolUse" and "160 mil" in o["systemMessage"]
        and "20 chamadas" in o["hookSpecificOutput"]["additionalContext"]
        and "limit-stretch:etapa" in o["hookSpecificOutput"]["additionalContext"],
        "turno longo passa de 150 mil: avisa no meio e sugere o subagente etapa")
confere(chamada(170_000, "a") is None, "mesma faixa no meio do turno: não repete")
confere(chamada(50_000, "a") is None and chamada(160_000, "a") is not None, "compactou no meio do turno: avisa de novo ao crescer")
o = hook("aviso_contexto.py", {"session_id": f"meio-a-{RODADA}", "transcript_path": str(transc)})[1]  # mensagem do usuário
confere(o is not None and o["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit",
        "o aviso do meio do turno não engole o da próxima mensagem")
confere(chamada(320_000, "a") is None, "mensagem nova zera o contador do turno")
confere(all(chamada(320_000, "b", {"agent_id": "x"}) is None for _ in range(25)) and chamada(320_000, "b") is None,
        "chamada de dentro de um subagente não avisa nem conta para o turno")
def usa_advisor(topo, fim, sid):  # resposta que chamou o advisor: o topo do "usage" soma as duas leituras do principal
    transc.write_text(json.dumps({"type": "assistant", "message": {"usage": {"input_tokens": 4, "cache_read_input_tokens": topo,
        "cache_creation_input_tokens": 0, "iterations": [
            {"type": "message", "input_tokens": 2, "cache_read_input_tokens": topo - fim, "cache_creation_input_tokens": 0},
            {"type": "advisor_message", "model": "claude-fable-5-2", "input_tokens": fim, "output_tokens": 3000},
            {"type": "message", "input_tokens": 2, "cache_read_input_tokens": fim - 2, "cache_creation_input_tokens": 0}]}}}) + "\n", encoding="utf-8")
    return hook("aviso_contexto.py", {"session_id": f"ctx-{sid}-{RODADA}", "transcript_path": str(transc)})[1]
confere(usa_advisor(226_000, 115_000, "adv") is None, "resposta com advisor: o tamanho é o da última leitura, não a soma (226 mil eram 115 mil)")
o = usa_advisor(640_000, 320_000, "adv2")
confere(o is not None and "320 mil" in o["systemMessage"], "resposta com advisor: avisa pelo tamanho de verdade")
def faixa_com(pct, sid, versao=None):
    transc.write_text(json.dumps({"type": "assistant", **({"version": versao} if versao else {}),
                                  "message": {"usage": {"cache_read_input_tokens": 320_000}}}) + "\n", encoding="utf-8")
    env = {"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": pct} if pct else {}
    r = subprocess.run([sys.executable, "-I", "-S", str(SCRIPTS / "aviso_contexto.py")], capture_output=True, timeout=30,
                       input=json.dumps({"session_id": f"ctx-{sid}-{RODADA}", "transcript_path": str(transc)}).encode(),
                       env=dict({k: v for k, v in os.environ.items() if k != "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"}, **env))
    return json.loads(r.stdout.decode())["systemMessage"]
confere("compacta sozinho perto de 392 mil" in faixa_com("40", "pct40") and "perto de 367 mil" in faixa_com("", "pct0")
        and "perto de 367 mil" in faixa_com("lixo", "pctlixo") and "perto de 967 mil" in faixa_com("", "pctvelha", "2.1.331"),
        "aviso da faixa diz onde o Claude Code compacta sozinho (padrão de 400 mil, ajuste, versão antiga de 1 milhão)")
def perto_com(ctx, pct, sid, versao=None):  # saída inteira do aviso (ou None), com o ajuste dado e numa sessão própria
    transc.write_text(json.dumps({"type": "assistant", **({"version": versao} if versao else {}),
                                  "message": {"usage": {"cache_read_input_tokens": ctx}}}) + "\n", encoding="utf-8")
    env = dict({k: v for k, v in os.environ.items() if k != "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"}, **({"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": pct} if pct else {}))
    r = subprocess.run([sys.executable, "-I", "-S", str(SCRIPTS / "aviso_contexto.py")], capture_output=True, timeout=30, env=env,
                       input=json.dumps({"session_id": f"perto-{sid}-{RODADA}", "transcript_path": str(transc)}).encode())
    return json.loads(r.stdout.decode()) if r.stdout.strip() else None
o = perto_com(320_000, "40", "p40")
confere(perto_com(160_000, "40", "p40b") is not None and perto_com(270_000, "40", "p40b") is None and o is not None
        and "passar-a-limpo grava o estado agora" in o["systemMessage"]
        and "perto da compactação automática (392 mil)" in o["hookSpecificOutput"]["additionalContext"],
        "com o ajuste de 40%: a faixa de 300 mil vira o aviso de compactação próxima (313 mil)")
o, o2, o3 = perto_com(160_000, "", "q0"), perto_com(290_000, "", "q0"), perto_com(300_000, "", "q0")
confere(o is not None and "passar-a-limpo grava o estado agora" not in o["systemMessage"] and o2 is None and o3 is not None
        and "passar-a-limpo grava o estado agora" in o3["systemMessage"] and "(367 mil)" in o3["hookSpecificOutput"]["additionalContext"],
        "padrão (janela de 400 mil): faixa de 150 mil e o aviso de compactação próxima em 293 mil")
o = perto_com(320_000, "", "p0", "2.1.331")
o2 = perto_com(760_000, "", "p0b", "2.1.331")
o3 = perto_com(780_000, "", "p0b", "2.1.331")
confere(o is not None and "passar-a-limpo grava o estado agora" not in o["systemMessage"] and o2 is not None
        and o3 is not None and "passar-a-limpo grava o estado agora" in o3["systemMessage"],
        "versão antiga (janela de 1 milhão): faixas de 150, 300 e 500 mil, e o aviso de compactação próxima em 774 mil")
o = perto_com(160_000, "20", "p20")
confere(o is not None and "passar-a-limpo grava o estado agora" not in o["systemMessage"],
        "ajuste baixo (ponto abaixo de 250 mil): ficam as faixas fixas, sem aviso de compactação próxima")
transc.write_text(json.dumps({"type": "assistant", "message": {"usage": {"cache_read_input_tokens": 160_000}}}) + "\n", encoding="utf-8")
o = hook("aviso_contexto.py", {"session_id": f"ctx-janela-{RODADA}", "transcript_path": str(transc)})[1]  # sessão nova
confere(o is not None and "Contexto com 160 mil" in o["systemMessage"] and "compacta sozinho" not in o["systemMessage"],
        "aviso abaixo de 200 mil não cita o ponto (o hook não sabe se a janela é de 200 mil)")
import datetime as _dt
def parado(n, minutos, env=None, sid="frio"):
    ts = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(minutes=minutos)).isoformat().replace("+00:00", "Z")
    transc.write_text(json.dumps({"type": "assistant", "timestamp": ts, "message": {"usage": {
        "input_tokens": 10, "cache_read_input_tokens": n, "cache_creation_input_tokens": 0}}}) + "\n", encoding="utf-8")
    return hook("aviso_contexto.py", {"session_id": f"ctx-{sid}-{RODADA}", "transcript_path": str(transc)}, env)[1]
o = parado(200_000, 120)
confere(o and "expirou" in o["systemMessage"] and "Se o Claude Code não compactar" in o["systemMessage"]
        and "Contexto com" not in o["systemMessage"] and "Medido antes" in o["hookSpecificOutput"]["additionalContext"],
        "2 h parado com 200 mil: só o aviso de cache, que lembra da compactação ociosa")
o = parado(200_000, 30)
confere(o and "Contexto com 200 mil" in o["systemMessage"] and "Medido antes" in o["hookSpecificOutput"]["additionalContext"],
        "a faixa vem na mensagem seguinte (cache ainda vale), se a conversa não compactou")
confere(parado(200_000, 30) is None, "30 min parado e faixa já avisada: sem aviso")
o = parado(200_000, 180)
confere(o and "expirou" in o["systemMessage"] and "Contexto com" not in o["systemMessage"] and "3 h" in o["systemMessage"], "de novo parado (3 h): só o aviso de cache")
msg = lambda o: (o or {}).get("systemMessage", "")
confere("expirou" not in msg(parado(100_000, 180, sid="pequeno")), "conversa pequena: sem aviso de cache")
confere("expirou" not in msg(parado(200_000, 180, {"PROMOCAO_CACHE_MIN": "300"}, sid="env")), "PROMOCAO_CACHE_MIN muda a validade")
# entrada estranha não pode virar erro de hook na tela do usuário
for bruto in (b"", b"[]", b"nao e json", b'{"transcript_path": 5}', b'{"transcript_path": null}'):
    r = subprocess.run([sys.executable, "-I", "-S", str(SCRIPTS / "aviso_contexto.py")], input=bruto, capture_output=True, timeout=30)
    confere(r.returncode == 0 and not r.stdout.strip() and not r.stderr.strip(), f"aviso aguenta entrada {bruto[:20]!r}")
transc.write_text('[1, 2]\n{"usage": 3}\n{"message": {"usage": {"input_tokens": "x"}}}\n', encoding="utf-8")
confere(hook("aviso_contexto.py", {"session_id": "estranha", "transcript_path": str(transc)}) == (0, None), "aviso aguenta transcrição com linhas estranhas")

# statusline.py
r = subprocess.run([sys.executable, "-I", "-S", str(SCRIPTS / "statusline.py")], input=json.dumps({
    "model": {"display_name": "Opus 5.5"}, "effort": {"level": "max"},
    "rate_limits": {"five_hour": {"used_percentage": 42.4, "resets_at": 1900000000}, "seven_day": {"used_percentage": 81}},
    "context_window": {"used_percentage": 12, "context_window_size": 1000000},
    "prompt_cache": {"warm": True, "hit_ratio": 0.93}}), capture_output=True, text=True, encoding="utf-8", timeout=30)
linha = re.sub(r"\033\[\d+m", "", r.stdout)
confere(all(t in linha for t in ("Opus 5.5 · max", "5h 42%", "semana 81%", "contexto 120/", "cache quente 93%")), "linha de status completa")
r = subprocess.run([sys.executable, "-I", "-S", str(SCRIPTS / "statusline.py")], input="{}", capture_output=True, text=True, encoding="utf-8")
confere(r.returncode == 0 and r.stdout.strip() == "?", "linha de status sem dados não quebra")
def contexto_linha(pct, tam=1_000_000, versao=None):
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"}
    if pct:
        env["CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"] = pct
    r = subprocess.run([sys.executable, "-I", "-S", str(SCRIPTS / "statusline.py")], capture_output=True, timeout=30, env=env,
                       input=json.dumps({"context_window": {"used_percentage": 35, "context_window_size": tam},
                                         **({"version": versao} if versao else {})}).encode())
    return r.stdout.decode("utf-8")
confere("[31mcontexto 350/392 mil" in contexto_linha("40") and "[31mcontexto 350/367 mil" in contexto_linha("")
        and "contexto 350/967 mil" in contexto_linha("", versao="2.1.331")
        and "contexto 70/167 mil" in contexto_linha("", 200_000), "linha de status: contexto junto do ponto da compactação automática (e a cor sobe perto dele)")
for estranho in ('{"model": "claude-opus-5-5"}', '{"rate_limits": {"five_hour": {"used_percentage": null}}}', "[]",
                 '{"context_window": {"used_percentage": "x"}}', '{"prompt_cache": {"hit_ratio": "?"}}',
                 '{"rate_limits": {"five_hour": {"used_percentage": 40, "resets_at": 1e30}}}', "não é json"):
    r = subprocess.run([sys.executable, "-I", "-S", str(SCRIPTS / "statusline.py")], input=estranho.encode("utf-8"), capture_output=True, timeout=30)
    confere(r.returncode == 0 and r.stdout.strip() and not r.stderr.strip(), f"linha de status aguenta {estranho[:45]}")
r = subprocess.run([sys.executable, "-I", "-S", str(SCRIPTS / "statusline.py")], input=json.dumps({"rate_limits": {"five_hour": {
    "used_percentage": 40, "resets_at": "2026-11-28T23:20:00Z"}}}), capture_output=True, text=True, encoding="utf-8", timeout=30)
confere(re.search(r"5h 40%.*zera \d\d:\d\d", re.sub(r"\033\[\d+m", "", r.stdout)) is not None, "linha de status: hora que zera também em texto ISO")

# raio_x.py (nas conversas de verdade deste PC; só leitura)
r = subprocess.run([sys.executable, str(SCRIPTS / "raio_x.py"), "--dias", "3"], capture_output=True, text=True, encoding="utf-8", timeout=300)
confere(r.returncode == 0 and ("Contexto relido" in r.stdout or "Nenhuma conversa" in r.stdout), "raio-x roda nas conversas reais")
falso = TMP / "projetos"
(falso / "D--x" / "s1" / "subagents").mkdir(parents=True)
def resp(mid, modelo, ctx):
    return json.dumps({"type": "assistant", "message": {"id": mid, "model": modelo, "usage": {
        "input_tokens": 0, "cache_read_input_tokens": ctx, "cache_creation_input_tokens": 0, "output_tokens": 100}}})
(falso / "D--x" / "s1.jsonl").write_text(resp("m1", "claude-opus-5-5", 400_000) + "\n", encoding="utf-8")
(falso / "D--x" / "s1" / "subagents" / "a1.jsonl").write_text(resp("a1", "claude-haiku-5-5", 50_000) + "\n" + resp("a2", "claude-haiku-5-5", 50_000) + "\n", encoding="utf-8")
(falso / "D--x" / "s1" / "subagents" / "a2.jsonl").write_text(resp("b1", "claude-opus-5-5", 100_000) + "\n", encoding="utf-8")
r = subprocess.run([sys.executable, str(SCRIPTS / "raio_x.py"), "--dias", "3"], capture_output=True, text=True, encoding="utf-8",
                   timeout=120, env=dict(os.environ, PROMOCAO_PROJETOS=str(falso)))
confere(r.returncode == 0 and "1 sessões, 1 pedidos" in r.stdout, "raio-x: a conversa principal conta à parte")
confere("2 subagentes em 1 sessão(ões), 3 pedidos" in r.stdout and "200 mil tokens (33.3% de tudo" in r.stdout,
        "raio-x: soma os subagentes e diz a parte deles no total")
confere("haiku-5-5 66%" in r.stdout and "opus-5-5 33%" in r.stdout and "modelo caro" not in r.stdout,
        "raio-x: modelos dos subagentes; sem alerta com a maioria no Haiku")
# raio-x: peso por tipo de token, cache reescrito (e por que), pedidos por mensagem e simulação de compactar
falso2 = TMP / "projetos2"
(falso2 / "D--y").mkdir(parents=True)
BASE = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=1)).replace(second=0, microsecond=0)  # dentro do --dias 3
def iso(minuto):
    return (BASE + _dt.timedelta(minutes=minuto)).isoformat().replace("+00:00", "Z")
def pedido(mid, minuto, cr, cw, modelo="claude-opus-5-5"):
    ts = iso(minuto)
    return json.dumps({"type": "assistant", "timestamp": ts, "message": {"id": mid, "model": modelo, "usage": {
        "input_tokens": 0, "cache_read_input_tokens": cr, "cache_creation_input_tokens": cw, "output_tokens": 500,
        "cache_creation": {"ephemeral_1h_input_tokens": cw, "ephemeral_5m_input_tokens": 0}}}})
linhas = [pedido("p1", 0, 0, 60_000), json.dumps({"type": "user", "message": {"role": "user", "content": "oi, faz isso"}}),
          pedido("p2", 1, 60_000, 5_000), pedido("p3", 130, 0, 70_000),  # 2 h parado: pausa longa
          json.dumps({"type": "assistant", "error": "rate_limit", "isApiErrorMessage": True, "message": {
              "id": "lim", "model": "<synthetic>", "usage": {"input_tokens": 0, "output_tokens": 0}}}),
          pedido("p4", 140, 0, 75_000),                                    # volta do limite
          pedido("p5", 141, 0, 80_000, "claude-sonnet-5-5"),               # trocou de modelo
          json.dumps({"type": "system", "subtype": "compact_boundary"}), pedido("p6", 142, 0, 45_000)]
(falso2 / "D--y" / "s2.jsonl").write_text("\n".join(linhas) + "\n", encoding="utf-8")
r = subprocess.run([sys.executable, str(SCRIPTS / "raio_x.py"), "--dias", "3"], capture_output=True, text=True, encoding="utf-8",
                   timeout=120, env=dict(os.environ, PROMOCAO_PROJETOS=str(falso2)))
confere(r.returncode == 0 and "1 sessões, 6 pedidos" in r.stdout and "Pedidos por mensagem sua:** 6 (1 mensagens)" in r.stdout,
        "raio-x: mensagem de limite não conta como pedido; pedidos por mensagem do usuário")
confere("Cache reescrito inteiro** 4 vezes" in r.stdout and all(t in r.stdout for t in (
        "1 por pausa longa", "1 na volta do limite de uso", "1 por troca de modelo", "1 por compactação")),
        "raio-x: conta o cache reescrito e separa as causas")
confere(all(t in r.stdout for t in ("cache escrito:", "cache lido:", "saída:", "Piso fixo")), "raio-x: peso de cada tipo de token")
sys.path.insert(0, str(SCRIPTS))
import raio_x  # pyright: ignore[reportMissingImports]  (vem do sys.path acima)
confere(raio_x.preco("claude-opus-5-5") == (4.0, 20.0, 0.20) and raio_x.preco("claude-opus-5")[0] == 5.0
        and raio_x.preco("claude-haiku-5-5")[0] == 0.10 and raio_x.preco("modelo-novo") == (4.0, 20.0, 0.20),
        "raio-x: preço por modelo (opus-5-5 antes de opus-5; desconhecido conta como Opus 5.5)")
c = raio_x.custo({"modelo": "claude-opus-5-5", "cr": 1_000_000, "cw": 1_000_000, "w1h": 1_000_000, "w5m": 0, "inp": 0, "saida": 1_000_000})
confere(abs(c["cache lido"] - 0.20) < 1e-9 and abs(c["cache escrito"] - 8.0) < 1e-9 and abs(c["saída"] - 20.0) < 1e-9,
        "raio-x: custo de cache lido, cache escrito (1 h = 2x) e saída")
crescendo = {str(i): {"modelo": "claude-opus-5-5", "ctx": 50_000 + i * 3_000} for i in range(300)}  # 50 mil a 947 mil
real, sim = raio_x.simular(crescendo, 400_000)
confere(sim < real * 0.8 and abs(raio_x.simular(crescendo, 2_000_000)[1] - real) < 1e-6,
        "raio-x: simulação de compactar economiza numa sessão que cresce, e nada muda com teto acima do máximo")
# raio-x: compactações por tipo (por tamanho, ociosa, pedida) e o ajuste CLAUDE_AUTOCOMPACT_PCT_OVERRIDE
falso3 = TMP / "base3" / "projects"
(falso3 / "D--z").mkdir(parents=True)
def fronteira(ts=None, **meta):
    return json.dumps({"type": "system", "subtype": "compact_boundary", "compactMetadata": meta, **({"timestamp": ts} if ts else {})})
(falso3 / "D--z" / "s3.jsonl").write_text("\n".join([
    pedido("q1", 0, 0, 60_000), fronteira(iso(1), trigger="auto", preTokens=967_000, postTokens=30_000), pedido("q2", 1, 0, 50_000),
    fronteira(trigger="auto", preTokens=480_000, precomputed=True), pedido("q3", 90, 0, 50_000),
    fronteira(trigger="manual", preTokens="lixo"), pedido("q4", 91, 0, 50_000), fronteira(trigger="auto")]) + "\n", encoding="utf-8")
sem_ajuste = {k: v for k, v in os.environ.items() if k != "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"}
def raio3(**env):
    return subprocess.run([sys.executable, str(SCRIPTS / "raio_x.py"), "--dias", "3"], capture_output=True, text=True,
                          encoding="utf-8", timeout=120, env=dict(sem_ajuste, PROMOCAO_PROJETOS=str(falso3), **env))
r = raio3()
confere(r.returncode == 0 and all(t in r.stdout for t in (
        "Automáticas, por tamanho:** 2", "Na volta de uma pausa (resumo feito enquanto você estava fora):** 1, com o contexto em 480 mil",
        "Automáticas, por tamanho:** 2, com o contexto em 967 mil", "Pedidas (/compact):** 1.", "Sem ajuste:** o Claude Code compacta perto de 367 mil")),
        "raio-x: separa as compactações (por tamanho, na volta de pausa, pedidas) e aguenta metadado estranho")
r = raio3(CLAUDE_AUTOCOMPACT_PCT_OVERRIDE="40")
quando = (BASE + _dt.timedelta(minutes=1)).astimezone().strftime("%d/%m %H:%M")
confere("CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=40, para compactar perto de 392 mil" in r.stdout and "1 das 2 por tamanho passaram bem disso" in r.stdout
        and "a janela volta a 1 milhão" in r.stdout and "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=40 agora atrasa a compactação" in r.stdout
        and f"A mais recente por tamanho: {quando}, com 967 mil tokens (passou do ponto" in r.stdout,
        "raio-x: mostra o ajuste, as compactações acima dele e a mais recente (com data), que diz se pegou")
r = raio3(CLAUDE_AUTOCOMPACT_PCT_OVERRIDE="97")
confere(f"A mais recente por tamanho: {quando}, com 967 mil tokens, dentro do ponto." in r.stdout, "raio-x: compactação dentro do ponto do ajuste")
(falso3.parent / "settings.json").write_text(json.dumps({"env": {"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "30"}}), encoding="utf-8-sig")
confere("CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=30" in raio3().stdout, "raio-x: lê o ajuste do env do settings.json (gravado com BOM, como no PowerShell 5.1)")
falso4 = TMP / "base4" / "projects"
(falso4 / "D--w").mkdir(parents=True)
img = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}}
linhas4 = [pedido("i0", 0, 0, 60_000)]
for i in range(22):
    nome = "Read" if i < 21 else "mcp__Claude_Browser__computer"
    linhas4 += [json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": f"t{i}", "name": nome, "input": {}}]}}),
                json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": f"t{i}", "content": [img]}]}})]
(falso4 / "D--w" / "s4.jsonl").write_text("\n".join(linhas4) + "\n", encoding="utf-8")
r = subprocess.run([sys.executable, str(SCRIPTS / "raio_x.py"), "--dias", "3"], capture_output=True, text=True, encoding="utf-8",
                   timeout=120, env=dict(sem_ajuste, PROMOCAO_PROJETOS=str(falso4)))
confere("22 imagens nos resultados de ferramenta (21 de arquivo lido com Read, 1 de mcp__Claude_Browser__computer)" in r.stdout
        and "Imagem do disco" in r.stdout and "Navegador:" not in r.stdout,
        "raio-x: diz de onde vieram as imagens, com o conselho só de quem trouxe a maior parte")
(falso3.parent / "settings.json").write_text("{quebrado", encoding="utf-8")
r = raio3()
confere(r.returncode == 0 and "Sem ajuste:** o Claude Code compacta perto de 367 mil" in r.stdout, "raio-x: settings.json quebrado não derruba")
# raio-x: permanência (tokens do resultado x pedidos em que ficou no contexto) e imagens dos subagentes
falso5 = TMP / "base5" / "projects"
(falso5 / "D--v" / "s5" / "subagents").mkdir(parents=True)
def resultado(tid, nome, conteudo):
    return [json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tid, "name": nome, "input": {}}]}}),
            json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": conteudo}]}})]
linhas5 = [pedido("v0", 0, 0, 60_000)] + resultado("ta", "Read", "x" * 40_000)           # 13 mil tokens (3 caracteres por token), cedo
linhas5 += [pedido(f"v{i}", i, 70_000, 0) for i in range(1, 21)]                         # fica 20 pedidos
linhas5 += [fronteira(trigger="auto", preTokens=70_000)] + [pedido(f"w{i}", 30 + i, 50_000, 0) for i in range(5)]
linhas5 += resultado("tb", "Bash", "y" * 400_000) + [pedido("w5", 40, 150_000, 0)]         # 133 mil, tarde, 1 pedido
linhas5 += [pedido(f"z{i}", 41 + i, 40_000, 0) for i in range(4)]                         # caiu sem a marca: saiu
(falso5 / "D--v" / "s5.jsonl").write_text("\n".join(linhas5) + "\n", encoding="utf-8")
sub5 = [pedido("s0", 0, 0, 30_000)]
for i in range(20):
    sub5 += resultado(f"si{i}", "Read", [img])
(falso5 / "D--v" / "s5" / "subagents" / "a.jsonl").write_text("\n".join(sub5) + "\n", encoding="utf-8")
r = subprocess.run([sys.executable, str(SCRIPTS / "raio_x.py"), "--dias", "3"], capture_output=True, text=True, encoding="utf-8",
                   timeout=120, env=dict(sem_ajuste, PROMOCAO_PROJETOS=str(falso5)))
trouxe, pesou = r.stdout.partition("## Ferramentas que mais pesaram")[::2]
confere(r.returncode == 0 and 0 <= trouxe.find("- Bash: 133 mil") < trouxe.find("- Read: 13 mil") and 0 <= pesou.find("- Read:") < pesou.find("- Bash:"),
        "raio-x: permanência inverte a ordem (resultado pequeno que fica muito pesa mais que um grande no fim)")
confere("- Read: 267 mil tokens relidos (" in pesou and "- Bash: 133 mil tokens relidos (" in pesou,
        "raio-x: permanência zera na compactação e quando o contexto cai sem a marca")
confere("(mais 20 nos subagentes)" in r.stdout and "- **Imagens:** 20 (20 de arquivo lido com Read)" in r.stdout
        and "20 imagens nos resultados de ferramenta dos subagentes (20 de arquivo lido com Read)" in r.stdout and "()" not in r.stdout,
        "raio-x: conta as imagens dos subagentes, também sem imagem nas conversas principais")
# raio-x: resposta com o advisor (o topo do usage soma as leituras do principal; o advisor vem à parte, sem cache)
falso6 = TMP / "base6" / "projects"
(falso6 / "D--u").mkdir(parents=True)
adv6 = json.dumps({"type": "assistant", "timestamp": iso(2), "message": {"id": "u1", "model": "claude-opus-5-5", "usage": {
    "input_tokens": 4, "cache_read_input_tokens": 142_000, "cache_creation_input_tokens": 0, "output_tokens": 800, "iterations": [
        {"type": "message", "input_tokens": 2, "cache_read_input_tokens": 70_000, "cache_creation_input_tokens": 0},
        {"type": "advisor_message", "model": "claude-fable-5-2", "input_tokens": 70_000, "output_tokens": 2_000},
        {"type": "message", "input_tokens": 2, "cache_read_input_tokens": 71_998, "cache_creation_input_tokens": 0}]}}})
(falso6 / "D--u" / "s6.jsonl").write_text("\n".join([pedido("u0", 0, 0, 60_000)] + resultado("tr", "Read", "x" * 40_000)
    + [adv6, pedido("u2", 3, 75_000, 0), pedido("u3", 4, 76_000, 0)]) + "\n", encoding="utf-8")
r = subprocess.run([sys.executable, str(SCRIPTS / "raio_x.py"), "--dias", "3"], capture_output=True, text=True, encoding="utf-8",
                   timeout=120, env=dict(sem_ajuste, PROMOCAO_PROJETOS=str(falso6)))
confere(r.returncode == 0 and "Advisor** (outro modelo chamado no meio da resposta): 1 chamadas em 1 sessão(ões)" in r.stdout
        and "média de 70 mil tokens), no modelo dele (1 no fable-5-2)" in r.stdout and "O advisor custou" in r.stdout,
        "raio-x: conta o advisor, o custo dele (sem cache, no modelo dele) e recomenda chamá-lo com a conversa pequena")
confere("- Read: 53 mil tokens relidos (" in r.stdout and "| 76 mil tokens |" in r.stdout,
        "raio-x: com o advisor, o principal relê duas vezes, e o tamanho é o da última leitura (não é queda de contexto)")
confere(raio_x.iteracoes({"iterations": 5}) == (None, 1, []) and raio_x.iteracoes({"iterations": [{"type": "message", "input_tokens": "x"}]})
        == (None, 1, []) and raio_x.iteracoes({}) == (None, 1, []), "raio-x: iterações estranhas não derrubam")
# raio-x: o conselho da permanência depende do tamanho médio de cada resultado
def raio_de(nome, linhas, *args, env=None):
    base = TMP / nome / "projects"
    (base / "D--t").mkdir(parents=True)
    (base / "D--t" / "s.jsonl").write_text("\n".join(linhas) + "\n", encoding="utf-8")
    return subprocess.run([sys.executable, str(SCRIPTS / "raio_x.py"), "--dias", "3", *args], capture_output=True, text=True,
                          encoding="utf-8", timeout=120, env=dict(sem_ajuste, PROMOCAO_PROJETOS=str(base), **(env or {}))).stdout
miudos = [pedido("k", 0, 0, 20_000)]
for i in range(50):  # 50 saídas de 266 tokens que ficam até o fim
    miudos += resultado(f"k{i}", "Bash", "z" * 800) + [pedido(f"kp{i}", 1 + i, 25_000, 0)]
s = raio_de("base7", miudos)
confere("50 chamadas com média de 266 tokens" in s and "Cada resultado já é pequeno" in s and "Trazer só o trecho" not in s,
        "raio-x: resultados pequenos que pesam pela conversa longa: o conselho é compactar ou /clear")
s = raio_de("base8", [pedido("g0", 0, 0, 60_000)] + resultado("g1", "Read", "x" * 400_000) + [pedido(f"g{i}", i, 130_000, 0) for i in range(2, 7)])
confere("Trazer só o trecho que importa" in s and "Cada resultado já é pequeno" not in s,
        "raio-x: resultado grande que pesa: o conselho é trazer só o trecho")
confere("Nada registrado" in s, "raio-x: sem linha de hook, o que o plugin fez diz que nada foi registrado")
# raio-x: o que o plugin fez. Só conta o que um hook pôs no contexto (linha attachment hook_...) e o Read negado pelo
# guarda; o mesmo texto citado em código, comando, resultado comum ou mensagem do usuário não conta.
def anexo(tipo, minuto: "int | None" = 1, **campos):  # minuto None: 30 dias antes, fora do período
    return json.dumps({"type": "attachment", "timestamp": iso(minuto) if minuto is not None else
                       (BASE - _dt.timedelta(days=30)).isoformat().replace("+00:00", "Z"), "attachment": {"type": tipo, **campos}})
regras_json = json.dumps({"hookSpecificOutput": {"additionalContext": regras_pt}})  # JSON ASCII: o acento vira á
negado = "PreToolUse:Read hook error: Arquivo grande (1300 linhas, 40 KB). Lido inteiro, ele fica no contexto e é relido"
s = raio_de("base13", [anexo("hook_success", None, content=regras_json, stdout=regras_json),  # antes do período
                       anexo("hook_success", 0, content="", stdout=regras_json, hookEvent="SessionStart"),
                       anexo("hook_additional_context", 0, hookEvent="SessionStart",  # o mesmo começo, segunda linha
                             content=[regras_pt]),
                       pedido("h0", 1, 0, 60_000),
                       anexo("hook_additional_context", 2, content=["O contexto desta sessão está em 320 mil tokens."]),
                       anexo("hook_additional_context", 3, content=["O cache da conversa expirou (mais de 1 hora parada)"]),
                       anexo("hook_additional_context", 3, content=["O contexto desta sessão está em 320 mil tokens, "
                                                                    "perto da compactação automática (392 mil)."]),
                       anexo("hook_additional_context", 3, hookEvent="PostToolUse", content=[
                           "O contexto desta sessão está em 160 mil tokens no meio de uma tarefa longa (20 chamadas)"]),
                       anexo("edited_text_file", 4, snippet="O contexto desta sessão / Lido inteiro, ele fica no contexto"),
                       anexo("hook_success", 4, hookName="PreToolUse:Bash", stdout=json.dumps({"hookSpecificOutput": {
                           "updatedInput": {"command": "set -o pipefail; ( pytest -q ) 2>&1 | tail -n 150"}}})),
                       anexo("hook_success", 4, hookName="PreToolUse:mcp__Claude_Browser__computer", stdout=json.dumps(
                           {"hookSpecificOutput": {"updatedInput": {"action": "screenshot", "scale": 0.5}}})),
                       anexo("hook_success", 4, hookName="PreToolUse:Bash", stdout=json.dumps(  # outro hook: não conta
                           {"hookSpecificOutput": {"updatedInput": {"command": "magick -scale 50% a.png", "scale": 1}}})),
                       json.dumps({"type": "user", "timestamp": iso(5), "message": {"content": "O cache da conversa expirou?"}}),
                       json.dumps({"type": "assistant", "timestamp": iso(6), "message": {"content": [{"type": "tool_use",
                           "id": "hx", "name": "Bash", "input": {"command": "grep 'Lido inteiro, ele fica no contexto'"}}]}}),
                       json.dumps({"type": "user", "timestamp": iso(7), "message": {"content": [{"type": "tool_result",
                           "tool_use_id": "hx", "is_error": True, "content": negado}]}})]
                      + resultado("hr", "Read", negado)  # Read que passou e trouxe o texto: não foi negado
                      + resultado("hn", "Read", "x")[:1] + [json.dumps({"type": "user", "message": {"content": [{
                          "type": "tool_result", "tool_use_id": "hn", "is_error": True, "content": negado}]}}),
                          pedido("h1", 9, 60_000, 0)])
confere("- 1 começo(s) de sessão com as regras" in s
        and "- 3 aviso(s) de contexto grande (1 perto da compactação automática, 1 no meio de um turno longo)" in s
        and "- 1 aviso(s) de cache frio" in s and "- 1 leitura(s) inteira(s) de arquivo grande segurada(s)" in s
        and "- 1 bateria(s) de testes com a saída encurtada" in s and "- 1 chamada(s) de screenshot do navegador" in s
        and "passagem gravada" not in s and "Nada registrado" not in s,
        "raio-x: conta o que o plugin fez (regras, avisos, Read segurado, testes e screenshots) sem pegar o texto "
        "citado fora dos hooks")
linhas14 = [pedido("j0", 0, 0, 60_000)]  # computer use, captura de outro MCP e um Read: conselho para as duas primeiras
for i, nome in enumerate(["mcp__computer-use__computer_batch"] * 14 + ["mcp__jogo__screen_capture"] * 5 + ["Read"]):
    linhas14 += resultado(f"j{i}", nome, [img])
s = raio_de("base14", linhas14)
confere("Computer use:" in s and "Captura de tela de outro MCP" in s and "Imagem do disco" not in s,
        "raio-x: o conselho das imagens segue a origem (computer use e captura de MCP, não o Read que trouxe uma)")
linhas15 = [pedido("m0", 0, 0, 60_000)]  # 160 pedidos numa sessão: 120 chamadas de um MCP, 40 de Bash
for i in range(160):
    linhas15 += resultado(f"m{i}", "mcp__x__executar" if i % 4 else "Bash", "ok") + [pedido(f"mp{i}", 1 + i // 20, 60_000, 0)]
s = raio_de("base15", linhas15)
confere("Muitos pedidos por sessão" in s and "As mais chamadas: mcp__x__executar (120, 75%), Bash (40, 25%)" in s,
        "raio-x: muitos pedidos por sessão diz quais ferramentas mais foram chamadas")
def pedido_com(mid, minuto, cr, *ferr):  # pedido cujas chamadas de ferramenta vêm na mesma linha (como no Claude Code)
    d = json.loads(pedido(mid, minuto, cr, 0))
    d["message"]["content"] = [{"type": "tool_use", "id": f"{mid}-{i}", "name": n, "input": e} for i, (n, e) in enumerate(ferr)]
    return json.dumps(d)
diga = lambda txt: json.dumps({"type": "user", "message": {"role": "user", "content": txt}})
ler, grep_ = ("Read", {"file_path": "a.py"}), ("Grep", {"pattern": "x"})
linhas16 = [pedido("b0", 0, 0, 60_000), diga("procura isso")]
linhas16 += [pedido_com(f"r{i}", 1 + i, 300_000, ler, grep_) for i in range(5)]                       # 5 só de leitura: conta
linhas16 += [diga("e aquilo?")] + [pedido_com(f"g{i}", 10 + i, 100_000, grep_) for i in range(2)]
linhas16 += [diga("mais")] + [pedido_com(f"h{i}", 20 + i, 100_000, grep_) for i in range(2)]           # 2 + 2: o usuário corta
linhas16 += [pedido_com(f"e{i}", 30 + i, 100_000, ler, ("Edit", {})) for i in range(4)]                # lê e escreve: não conta
linhas16 += [pedido_com(f"s{i}", 40 + i, 100_000, ("Bash", {"command": "git status"})) for i in range(3)]
linhas16 += [pedido_com("s3", 43, 100_000, ("Bash", {"command": "rm a.txt"}))]                        # 3 e um que apaga
s = raio_de("base16", linhas16)
confere("1 sequência(s) de 4 ou mais pedidos só de leitura" in s and "5 pedidos" in s
        and "A conversa principal fez 1 sequência(s)" in s and "Mais de 90%" not in s,
        "raio-x: mede a busca longa na conversa principal e só sugere o explorador quando ela pesa")
confere("Comparado com" not in s, "raio-x: sem --comparar, não compara (é uma passada a mais nas conversas)")
# --comparar: 4 pedidos e 1 mensagem nos 3 dias antes (4 dias atrás), 3 pedidos e 2 mensagens agora
linhas17 = [pedido("a0", -4320, 0, 60_000), diga("antes")] + [pedido(f"a{i}", -4320 + i, 400_000, 0) for i in (1, 2, 3)]
linhas17 += [pedido("c0", 0, 0, 60_000), diga("agora"), pedido("c1", 1, 100_000, 0), diga("e mais"), pedido("c2", 2, 100_000, 0)]
s = raio_de("base17", linhas17, "--comparar")
confere("| Mensagens suas | 1 | 2 | +100% |" in s and "| Pedidos ao modelo | 4 | 3 | −25% |" in s
        and "| Contexto médio por pedido | 315 mil tokens |" in s and "Custo por mensagem sua" in s,
        "raio-x --comparar: os 3 dias antes ficam separados dos 3 últimos (mensagens, pedidos, contexto médio)")
s = raio_de("base18", linhas17[5:], "--comparar")
confere("Sem conversas (ou sem mensagens suas) para comparar" in s, "raio-x --comparar sem nada antes: diz que não há o que comparar")
# raio-x: as mensagens que mais custaram (cada uma soma os pedidos até a próxima; o pedido antes da primeira fica sem dono)
linhas19 = [pedido("q0", 0, 0, 900_000), diga("barata"), pedido("q1", 1, 60_000, 0),
            diga("<command-name>/codex:rescue</command-name><command-args>conserta | tudo</command-args>")]
linhas19 += [pedido(f"q{i}", i, 300_000, 0) for i in range(2, 6)]
linhas19 += [diga("<system-reminder>só aviso</system-reminder>"), pedido("q6", 20, 60_000, 0)]
s = raio_de("base19", linhas19)
confere("## Mensagens suas que mais custaram" in s and "| /codex:rescue conserta / tudo | D--t | 4 | 300 mil tokens |" in s
        and "| barata | D--t | 1 |" in s and "| (aviso automático, sem texto seu) | D--t | 1 |" in s
        and s.index("/codex:rescue conserta") < s.index("| barata |"),
        "raio-x: mensagens que mais custaram, com o comando digitado, a ordem pelo custo e sem o pedido de antes delas")
# raio-x: só o que a pessoa digitou conta como mensagem dela. Aviso de tarefa, rotina, relato de agente e retomada do app começam
# respostas sozinhos (o Claude Code marca em turnOrigin; antes, em origin; antes ainda, só no texto do aviso de tarefa).
def de(txt, minuto, **campos):
    return json.dumps({"type": "user", "timestamp": iso(minuto), **campos, "message": {"role": "user", "content": txt}})
aviso = "<task-notification>terminou</task-notification>"
linhas_o = [de("faz tudo", 0, turnOrigin="human", promptSource="sdk"), pedido("o1", 1, 0, 60_000),
            de("Base directory for this skill: x", 2, isMeta=True), pedido("o2", 3, 100_000, 0),   # no meio da resposta
            de(aviso, 4, turnOrigin="task_notification"), pedido("o3", 5, 100_000, 0),
            de(aviso, 6, origin={"kind": "task-notification"}), pedido("o4", 7, 100_000, 0),
            de(aviso, 8), pedido("o5", 9, 100_000, 0),
            de("Another Claude session sent a message", 10, turnOrigin="peer", isMeta=True), pedido("o6", 11, 100_000, 0),
            de("This session is being continued", 12, turnOrigin="peer", isCompactSummary=True), pedido("o7", 13, 100_000, 0),
            de("Rotina da noite", 14, turnOrigin="scheduled", isMeta=True), pedido("o8", 15, 100_000, 0),
            de("I hit my usage limit", 16, turnOrigin="host_synthetic"), pedido("o9", 17, 100_000, 0),
            de("valeu", 18), pedido("o10", 19, 100_000, 0),
            de("[Request interrupted by user]", 20), de("<local-command-stdout>Set model</local-command-stdout>", 21)]
s = raio_de("base-origem", linhas_o)
confere("Pedidos por mensagem sua:** 5 (2 mensagens)" in s, "raio-x: só o que foi digitado conta como mensagem")
# Custo: o primeiro pedido, 0,49 (60 mil escritos por 1 h e 500 de saída); os outros nove, 0,03 cada. Sozinhos: 0,21 de 0,76
confere("Sem você digitar:** 6 respostas começaram sozinhas, 28% do custo das conversas principais: 3 de aviso de tarefa em segundo "
        "plano (12%), 1 de mensagem de outra sessão ou agente (8%), 1 de rotina agendada (4%), 1 de aviso do app ou script (4%)." in s
        and "Rotinas agendadas e ciclos" not in s,
        "raio-x: conta à parte o que rodou sem a pessoa digitar, por origem; o resumo da compactação não muda de dono")
confere("| faz tudo | D--t | 9 |" in s and "| valeu | D--t | 1 |" in s and "Rotina da noite" not in s and "Another Claude" not in s,
        "raio-x: a mensagem que mais custou soma o que rodou sozinho depois dela")
s = raio_de("base-origem-en", linhas_o, env={"PROMOCAO_IDIOMA": "en"})
confere("Requests per message you sent:** 5 (2 messages)" in s and "Without you typing:** 6 replies started on their own, 28% of the "
        "main conversations' cost: 3 from a background task notice (12%), 1 from a message from another session or agent (8%), 1 from a "
        "scheduled routine (4%), 1 from an app notice or script (4%)." in s, "raio-x: o mesmo em inglês")
ciclos = [de("vigia isso", 0), pedido("c0", 1, 0, 60_000)]
for i in range(10):  # cada ciclo da rotina: 2 pedidos com 200 mil tokens
    ciclos += [de("Rotina", 2 + 3 * i, turnOrigin="scheduled", isMeta=True), pedido(f"ca{i}", 3 + 3 * i, 200_000, 0), pedido(f"cb{i}", 4 + 3 * i, 200_000, 0)]
s = raio_de("base-ciclos", ciclos)
confere("Rotinas agendadas e ciclos de /loop rodaram 10 vezes sem você digitar e levaram 67% do custo das conversas principais: em média, "
        "2 pedido(s) por vez, cada um relendo 200 mil tokens" in s, "raio-x: rotina que pesa vira recomendação, com o custo de cada ciclo")
confere("Sem você digitar" not in raio_de("base-origem-so", linhas_o[:2]), "raio-x: sem resposta automática, sem essa linha")
confere(raio_x.resumo_mensagem("a" * 100).endswith("…") and len(raio_x.resumo_mensagem("a" * 100)) == 70
        and raio_x.resumo_mensagem("  vê\n o\tlog  ") == "vê o log", "raio-x: a mensagem vira uma linha curta")
linhas22 = [pedido("t0", 0, 0, 60_000), diga("trabalha sozinho até 70%")] + [pedido(f"t{i}", i, 200_000, 0) for i in range(1, 101)]
linhas22 += [diga("oi"), pedido("u1", 150, 200_000, 0)]
s = raio_de("base22", linhas22)
confere("1 mensagem(ns) viraram turnos de 100 ou mais pedidos e levaram 90% do custo, com contexto médio de 200 mil tokens" in s
        and "subagente" in s, "raio-x: turno longo que pesa vira recomendação (começar limpo e itens em subagentes)")
_m = re.search(r"limit-stretch:etapa.*Simulado nesses turnos, com um item a cada 40 pedidos: uns (\d+)% a menos", s)
confere(_m and 45 <= int(_m.group(1)) <= 90, "raio-x: o turno longo aponta o subagente etapa e mostra a economia simulada")
_q = [{"ctx": c, "fim": c, "modelo": "claude-opus-5-5"} for c in [200_000] * 40 + [80_000] + [100_000] * 39]
_real, _sim = raio_x.simular_etapas(_q)
_r20, _s20 = raio_x.simular_etapas(_q[:20])
confere(_sim < _real and _s20 < _r20 and raio_x.simular_etapas([]) == (0.0, 0.0),
        "simular_etapas: blocos de 40 pedidos começam do piso da etapa, também com compactação no meio")
confere("viraram turnos" not in raio_de("base23", linhas19), "raio-x: sem turno de 100 pedidos, sem essa recomendação")
# raio-x: plugins ligados sem uso e sem hooks (pela pasta de instalação de cada um)
b20 = TMP / "base20"
def plugin_falso(nome, skill="", agente="", hooks=False, mcp=False):
    p = b20 / "pl" / nome
    if skill:
        (p / "skills" / "s1").mkdir(parents=True)
        (p / "skills" / "s1" / "SKILL.md").write_text(f"---\nname: s1\ndescription: {skill}\n---\ncorpo longo que não conta\n", encoding="utf-8")
    if agente:
        (p / "agents").mkdir(parents=True)
        (p / "agents" / "ag.md").write_text(f"---\nname: ag\ndescription: {agente}\n---\n", encoding="utf-8")
    if hooks:
        (p / "hooks").mkdir(parents=True)
        (p / "hooks" / "hooks.json").write_text("{}", encoding="utf-8")
    if mcp:
        p.mkdir(parents=True, exist_ok=True)
        (p / ".mcp.json").write_text("{}", encoding="utf-8")
    return {"installPath": str(p), "version": "1"}
instalados = {"parado@l": [plugin_falso("parado", skill=">\n  " + "x" * 200 + "\n  " + "y" * 196, agente="agente", mcp=True)],
              "usado@l": [plugin_falso("usado", skill="z" * 300)], "comhook@l": [plugin_falso("comhook", skill="z" * 300, hooks=True)],
              "digitado@l": [plugin_falso("digitado", skill="z" * 300)], "mcpusado@l": [plugin_falso("mcpusado", mcp=True)],
              "desligado@l": [plugin_falso("desligado", skill="z" * 300)], "sumiu@l": [{"installPath": str(b20 / "nao-existe")}]}
(b20 / "plugins").mkdir(parents=True)
(b20 / "plugins" / "installed_plugins.json").write_text(json.dumps({"version": 2, "plugins": instalados}), encoding="utf-8")
(b20 / "settings.json").write_text("﻿" + json.dumps({"enabledPlugins": {k: k != "desligado@l" for k in instalados}}), encoding="utf-8")
linhas20 = [pedido("v0", 0, 0, 60_000), diga("<command-name>/digitado:faz</command-name>"),
            pedido_com("v1", 1, 60_000, ("Skill", {"skill": "usado:s1"}), ("mcp__plugin_mcpusado_srv__vai", {}))]
s = raio_de("base20", linhas20)
confere("## Plugins ligados sem uso nos 3 dias" in s and "- parado: uns 158 tokens por pedido (mais as ferramentas do servidor MCP dele)" in s
        and all(f"- {n}:" not in s for n in ("usado", "comhook", "digitado", "mcpusado", "desligado", "sumiu")),
        "raio-x: plugin parado aparece; usado por skill, comando ou MCP, com hooks, desligado ou sem pasta não")
confere("Plugins ligados e sem uso nos 3 dias (parado) põem uns 158 tokens em cada pedido" in s and "mais as ferramentas MCP" in s,
        "raio-x: plugin parado com servidor MCP vira recomendação")
s = subprocess.run([sys.executable, str(SCRIPTS / "raio_x.py"), "--dias", "3", "--projeto", "D--t"], capture_output=True, text=True,
                   encoding="utf-8", timeout=120, env=dict(sem_ajuste, PROMOCAO_PROJETOS=str(b20 / "projects"))).stdout
confere("1 sessões" in s and "## Plugins ligados" not in s,
        "raio-x: com --projeto, não lista plugins parados (o uso nas outras pastas ficaria de fora)")
# raio-x: o período vale pela hora de cada linha (conversa aberta há meses tem o arquivo alterado hoje)
velho = (BASE - _dt.timedelta(days=30)).isoformat().replace("+00:00", "Z")
s = raio_de("base9", [json.dumps({"type": "assistant", "timestamp": velho, "message": {"id": "o1", "model": "claude-opus-5-5",
                      "usage": {"input_tokens": 0, "cache_read_input_tokens": 900_000, "cache_creation_input_tokens": 0, "output_tokens": 9}}}),
                      json.dumps({"type": "system", "subtype": "compact_boundary", "timestamp": velho, "compactMetadata": {"trigger": "auto", "preTokens": 967_000}}),
                      json.dumps({"type": "user", "message": {"role": "user", "content": "pedido antigo"}}),
                      pedido("n1", 0, 50_000, 0), json.dumps({"type": "user", "timestamp": iso(1), "message": {"role": "user", "content": "pedido novo"}}),
                      pedido("n2", 2, 52_000, 0)])
confere("1 sessões, 2 pedidos" in s and "(1 mensagens)" in s and "| 52 mil tokens |" in s and "Compactações" not in s,
        "raio-x: pedido, mensagem e compactação de antes do período ficam fora, mesmo com o arquivo alterado hoje")
base10 = TMP / "base10" / "projects" / "D--p"
base10.mkdir(parents=True)
(base10 / "nova.jsonl").write_text("\n".join([pedido("a1", 0, 0, 40_000), pedido("a2", 1, 45_000, 0)]) + "\n", encoding="utf-8")
(base10 / "antiga.jsonl").write_text("\n".join([json.dumps({"type": "assistant", "timestamp": velho, "message": {"id": "b0", "model": "claude-opus-5-5",
    "usage": {"input_tokens": 0, "cache_read_input_tokens": 40_000, "cache_creation_input_tokens": 0, "output_tokens": 9}}}),
    pedido("b1", 2, 300_000, 0), pedido("b2", 3, 310_000, 0)]) + "\n", encoding="utf-8")
s = subprocess.run([sys.executable, str(SCRIPTS / "raio_x.py"), "--dias", "3"], capture_output=True, text=True, encoding="utf-8",
                   timeout=120, env=dict(sem_ajuste, PROMOCAO_PROJETOS=str(base10.parent))).stdout
confere("uns 40 mil tokens por pedido" in s, "raio-x: o piso de uma sessão que começou antes do período não usa o menor contexto do período")
# raio-x: antes e depois do ajuste (a primeira compactação no ponto marca o começo)
linhas11 = [pedido(f"x{i}", i, 900_000, 0) for i in range(12)] + [fronteira(iso(12), trigger="auto", preTokens=968_000)]
linhas11 += [pedido(f"y{i}", 13 + i, 300_000, 0) for i in range(12)] + [fronteira(iso(30), trigger="auto", preTokens=393_000)]
linhas11 += [pedido(f"z{i}", 31 + i, 200_000, 0) for i in range(12)] + [fronteira(iso(50), trigger="auto", preTokens=395_000)]
base11 = TMP / "base11" / "projects"
(base11 / "D--a").mkdir(parents=True)
(base11 / "D--a" / "s.jsonl").write_text("\n".join(linhas11) + "\n", encoding="utf-8")
s = subprocess.run([sys.executable, str(SCRIPTS / "raio_x.py"), "--dias", "3"], capture_output=True, text=True, encoding="utf-8",
                   timeout=120, env=dict(sem_ajuste, PROMOCAO_PROJETOS=str(base11), CLAUDE_AUTOCOMPACT_PCT_OVERRIDE="40")).stdout
inicio11 = (BASE + _dt.timedelta(minutes=30)).astimezone().strftime("%d/%m %H:%M")
confere(f"Desde a primeira no ponto ({inicio11}): 2 por tamanho, todas no ponto. Antes disso: 1, com mediana de 968 mil tokens." in s
        and "Contexto médio por pedido: 600 mil tokens antes, 200 mil tokens depois." in s and "passaram bem disso" not in s,
        "raio-x: separa as compactações de antes e de depois do ajuste e compara o contexto médio por pedido")
# raio-x: --projeto filtra as pastas, e os subagentes também contam só os pedidos do período
base12 = TMP / "base12" / "projects"
(base12 / "D--alfa" / "s" / "subagents").mkdir(parents=True)
(base12 / "D--beta").mkdir(parents=True)
(base12 / "D--alfa" / "s.jsonl").write_text(pedido("al1", 0, 50_000, 0) + "\n", encoding="utf-8")
(base12 / "D--beta" / "s.jsonl").write_text(pedido("be1", 0, 50_000, 0) + "\n", encoding="utf-8")
(base12 / "D--alfa" / "s" / "subagents" / "a.jsonl").write_text("\n".join([json.dumps({"type": "assistant", "timestamp": velho,
    "message": {"id": "sv", "model": "claude-haiku-5-5", "usage": {"input_tokens": 0, "cache_read_input_tokens": 30_000, "output_tokens": 5}}}),
    pedido("sn", 1, 30_000, 0, "claude-haiku-5-5")]) + "\n", encoding="utf-8")
def raio12(*args):
    return subprocess.run([sys.executable, str(SCRIPTS / "raio_x.py"), "--dias", "3", *args], capture_output=True, text=True,
                          encoding="utf-8", timeout=120, env=dict(sem_ajuste, PROMOCAO_PROJETOS=str(base12))).stdout
confere("2 sessões, 2 pedidos" in raio12() and "1 sessões, 1 pedidos" in raio12("--projeto", "ALFA"),
        "raio-x: --projeto filtra as pastas (sem diferença de maiúscula)")
confere("1 subagentes em 1 sessão(ões), 1 pedidos" in raio12() and "1 subagentes" not in raio12("--projeto", "beta"),
        "raio-x: subagentes contam só os pedidos do período e seguem o --projeto")

# raio-x: caracteres por token medidos no próprio histórico. De um pedido para o seguinte, o contexto cresce a saída do
# primeiro (500 em todo pedido daqui) e o que entrou no meio: 6.000 caracteres que somam 3.000 tokens dão 2 por token.
def conversa(*passos):  # passo: (resultado do Bash ou o tamanho dele, tokens que somou ao contexto, linhas a mais no meio)
    ctx, linhas = 60_000, [pedido("cv", 0, 0, 60_000)]
    for i, (res, tokens, *meio) in enumerate(passos):
        ctx += 500 + tokens
        linhas += resultado(f"cv{i}", "Bash", "x" * res if isinstance(res, int) else res) + meio + [pedido(f"cvp{i}", 1 + i // 20, ctx, 0)]
    return linhas
def com_advisor(mid, minuto, ctx):  # o principal lê a conversa, chama o advisor e lê de novo: o topo do usage soma as duas
    d = json.loads(pedido(mid, minuto, 2 * ctx, 0))
    leitura = {"type": "message", "cache_read_input_tokens": ctx}
    d["message"]["usage"]["iterations"] = [leitura, {"type": "advisor_message", "model": "claude-fable-5-2", "input_tokens": ctx,
                                                     "output_tokens": 2_000}, leitura]
    return json.dumps(d)
def sem_uso(linha):  # a resposta que ainda estava saindo quando a conversa foi copiada: o uso vem zerado
    d = json.loads(linha)
    d["message"]["usage"] = dict.fromkeys(d["message"]["usage"], 0)
    return json.dumps(d)
def raio_em(projetos):
    return subprocess.run([sys.executable, str(SCRIPTS / "raio_x.py"), "--dias", "3"], capture_output=True, text=True, encoding="utf-8",
                          timeout=120, env=dict(sem_ajuste, PROMOCAO_PROJETOS=str(projetos))).stdout
s = raio_de("base-medida", conversa(*[(6_000, 3_000)] * 25))
confere("Conta com 2,00 caracteres por token, medidos" in s and "- Bash: 75 mil tokens\n" in s and "- Bash: 975 mil tokens relidos (" in s,
        "raio-x: mede os caracteres por token pelo crescimento do contexto e conta com eles o peso dos resultados")
s = raio_de("base-medida-en", conversa(*[(6_000, 3_000)] * 25), env={"PROMOCAO_IDIOMA": "en"})
confere("Counted at 2.00 characters per token, measured" in s and "- Bash: 75k tokens\n" in s, "em inglês: raio-x diz os caracteres por token que mediu")
s = raio_de("base-pouca-medida", conversa(*[(6_000, 3_000)] * 10))
confere("Conta com 3,00 caracteres por token, o padrão" in s and "- Bash: 20 mil tokens\n" in s,
        "raio-x: com poucos resultados para medir, conta 3 caracteres por token")
sub_m = TMP / "base-pouca-medida" / "projects" / "D--t" / "s" / "subagents"
sub_m.mkdir(parents=True)
(sub_m / "a.jsonl").write_text("\n".join(conversa(*[(6_000, 3_000)] * 10)).replace('"cv', '"sb') + "\n", encoding="utf-8")
s = raio_em(TMP / "base-pouca-medida" / "projects")
confere("Conta com 2,00 caracteres por token, medidos" in s and "- Bash: 30 mil tokens\n" in s,
        "raio-x: os resultados dos subagentes também servem para medir (10 deles e 10 da conversa principal)")
# Fora da medida: valor absurdo (entrou ou saiu outra coisa), resultado pequeno, mensagem, lembrete ou imagem junto, e os
# pedidos ao lado de uma resposta sem uso ou com o advisor. A linha hook_success não entra no contexto e não atrapalha.
no_hook = anexo("hook_success", 1, hookName="PostToolUse:Bash", content="", stdout="")
suja = [pedido("cvy", 0, 10_000, 0), sem_uso(pedido("cvw", 0, 0, 0)), *resultado("cvz", "Bash", "x" * 30_000)]
suja += conversa(*[(6_000, 3_000, no_hook)] * 25, (6_000, 90_000), (6_000, 100), (900, 1_800), (6_000, 9_000, diga("e isto?")),
                 (6_000, 9_000, anexo("critical_system_reminder", 1, content="lembrete")),
                 ([{"type": "text", "text": "x" * 6_000}, img], 4_500))
ctx_adv = json.loads(suja[-1])["message"]["usage"]["cache_read_input_tokens"] + 60_500
suja += [*resultado("cva", "Bash", "x" * 120_000), com_advisor("cvadv", 9, ctx_adv),
         *resultado("cvb", "Bash", "x" * 1_000_000), pedido("cvfim", 9, ctx_adv + 500_500, 0)]
s = raio_de("base-medida-suja", suja)
confere("Conta com 2,00 caracteres por token, medidos" in s, "raio-x: na medida só entra o que cresceu por causa de resultado (sem valor "
        "absurdo, resultado pequeno, mensagem, lembrete, imagem, resposta sem uso ou advisor)")
# raio-x: quanto cada subagente custou, por tipo (do .meta.json ao lado da transcrição) e modelo, e quanto disso foi o advisor.
# Custo: conversa principal 0,49; a etapa, 0,93 (0,88 do advisor, que leu 100 mil sem cache); cada explorador, 0,015; o sem tipo,
# 0,00125. Total: 1,45125.
def com_subagentes(nome, subagentes, **env):  # subagentes: (tipo ou None, linhas)
    pasta = TMP / nome / "projects" / "D--t" / "s1234567-89" / "subagents"
    pasta.mkdir(parents=True)
    (pasta.parents[1] / "s1234567-89.jsonl").write_text(pedido("n0", 0, 0, 60_000) + "\n", encoding="utf-8")
    for i, (tipo, linhas) in enumerate(subagentes):
        (pasta / f"agent-{i}.jsonl").write_text("\n".join(linhas) + "\n", encoding="utf-8")
        if tipo:
            (pasta / f"agent-{i}.meta.json").write_text(json.dumps({"agentType": tipo}), encoding="utf-8")
    return subprocess.run([sys.executable, str(SCRIPTS / "raio_x.py"), "--dias", "3"], capture_output=True, text=True, encoding="utf-8",
                          timeout=120, env=dict(sem_ajuste, PROMOCAO_PROJETOS=str(pasta.parents[2]), **env)).stdout
quatro = [("limit-stretch:etapa", [com_advisor("sa", 1, 100_000)])] + [
    ("limit-stretch:explorador", [pedido(f"sb{i}", 1, 100_000, 0, "claude-sonnet-5-5")]) for i in range(2)] + [
    (None, [pedido("sd", 1, 100_000, 0, "claude-haiku-5-5")])]
s = com_subagentes("base-sub", quatro)
confere("| limit-stretch:etapa | opus-5-5 | 1 | 1 | 64,1% | 60,6% |" in s and "| limit-stretch:explorador | sonnet-5-5 | 2 | 2 | 2,1% | 0,0% |" in s
        and "| ? | haiku-5-5 | 1 | 1 | 0,1% | 0,0% |" in s and s.index("| limit-stretch:etapa |") < s.index("| limit-stretch:explorador |"),
        "raio-x: tabela por subagente e modelo, com a parte do custo de tudo e a do advisor")
confere("Advisor nos subagentes:** 1 chamada(s), 60,6% do custo de tudo" in s and "O advisor chamado dentro dos subagentes custou 60,6%" in s
        and "/advisor off" in s, "raio-x: o advisor dos subagentes aparece e, se pesa, vira recomendação")
confere("limit-stretch:explorador rodou fora do Haiku em 2 de 2 vezes" in s and "ou mais subagentes" not in s,
        "raio-x: diz quando o pedido trocou o modelo do explorador; poucos subagentes não viram aviso")
s = com_subagentes("base-sub-en", quatro, PROMOCAO_IDIOMA="en")
confere("| limit-stretch:etapa | opus-5-5 | 1 | 1 | 64.1% | 60.6% |" in s and "Advisor in subagents:** 1 call(s), 60.6% of the total cost" in s
        and "limit-stretch:explorador ran outside Haiku 2 out of 2 times" in s, "raio-x: o mesmo em inglês")
muitos = [("pesquisa", [pedido(f"sm{i}", 1, 100_000, 0)]) for i in range(15)] + [("triagem", [pedido(f"st{i}", 1, 100_000, 0)]) for i in range(6)]
s = com_subagentes("base-sub-muitos", muitos)
confere("1 sessão(ões) abriram 20 ou mais subagentes: s1234567, com 21 (pesquisa 15, triagem 6) e 56% do custo de tudo" in s
        and "Advisor nos subagentes" not in s, "raio-x: sessão com muitos subagentes vira aviso, com os tipos e o custo")
# raio-x: de onde vem o piso fixo. O primeiro pedido tem 100 mil tokens e 400 mil caracteres (4 por token): 40 mil de sistema,
# 60 mil do Bash, 80 mil da ferramenta do servidor srv e 220 mil de textos, com as listas, as instruções e as regras dentro.
def linha_api(tipo, **campos):
    return json.dumps({"type": f"api-request-{tipo}", "timestamp": iso(0), **campos})
def ferramenta(nome, letras):  # o JSON do nome, da descrição e do esquema vazio soma esse tanto
    return {"name": nome, "description": "d" * (letras - len(nome) - 6), "input_schema": {}}
do_comeco = [
    anexo("skill_listing", 0, names=["minha", "plug:b"], content="- minha: " + "s" * 19_990 + "\n- plug:b: " + "s" * 39_990),
    anexo("agent_listing_delta", 0, addedTypes=["Explore", "plug:ag"], addedLines=["e" * 4_000, "g" * 8_000]),
    anexo("mcp_instructions_delta", 0, addedNames=["srv", "abc-1"], addedBlocks=["i" * 8_000, 'This connector is named "Canva".'.ljust(4_000)]),
    anexo("deferred_tools_delta", 0, addedNames=["WebSearch", "mcp__srv__y"], addedLines=["WebSearch", "mcp__srv__y"]),
    anexo("instructions", 0, files=[
        {"path": "D:\\proj\\CLAUDE.md", "type": "Project", "content": "regra\n" * 200 + "x" * 18_800},
        {"path": "D:\\mem\\MEMORY.md", "type": "AutoMem", "content": "\n" * 300}]),
    anexo("hook_additional_context", 0, hookEvent="SessionStart", content=[regras_pt]),
    anexo("prompt_snapshot", 0, systemPrompt=["p" * 40_000]),
    anexo("skill_listing", 0, content=None), anexo("instructions", 0, files="x"),  # formato desconhecido: fica no resto
    anexo("mcp_instructions_delta", 0, addedNames=5, addedBlocks=7)]
gravado = [linha_api("shape", shape={"system": [{"type": "text", "text": "p" * 40_000}],
                                     "tools": [ferramenta("Bash", 60_000), ferramenta("mcp__srv__x", 80_000)]}),
           linha_api("blob", hash="h", message={"role": "user", "content": [{"type": "text", "text": "t" * 220_000}]})]
dois = [pedido("v0", 0, 0, 100_000), pedido("v1", 1, 100_000, 1_000)]
s = raio_de("base-piso", do_comeco + gravado + dois)
linhas_piso = ["| Avisos do Claude Code e a primeira mensagem | 28,4 mil | 28% |  |",
               "| Servidores MCP: ferramentas e instruções | 23,0 mil | 23% | srv 22,0 mil, Canva 1,0 mil |",
               "| Lista de skills | 15,0 mil | 15% | plug 10,0 mil, suas e do Claude Code 5,0 mil |",
               "| Ferramentas do Claude Code | 15,0 mil | 15% | Bash 15,0 mil |", "| Instruções do Claude Code | 10,0 mil | 10% |  |",
               "| CLAUDE.md e memória | 5,1 mil | 5% | D:\\proj\\CLAUDE.md 5,0 mil, D:\\mem\\MEMORY.md 0,1 mil |",
               "| Lista de subagentes | 3,0 mil | 3% | plug 2,0 mil, Explore 1,0 mil |", "| Texto dos hooks | 0,6 mil | 1% | LimitStretch 0,6 mil |"]
confere("em 1 conversa(s) que começaram no período" in s and all(x in s for x in linhas_piso) and abs(sum(
    float(m.replace(",", ".")) for m in re.findall(r"^\| [^|]+ \| ([\d,]+) mil \| \d+% \|", s, re.M)) - 100) < 0.5,
    "raio-x: abre o piso fixo por origem, e as partes somam o piso")
confere("O D:\\proj\\CLAUDE.md tem 201 linhas e entra em todo pedido (uns 5,0 mil tokens)" in s and "MEMORY.md tem" not in s,
        "raio-x: CLAUDE.md com mais de 200 linhas vira recomendação; a memória, que tem limite próprio, não")
confere("Servidores MCP sem nenhum uso nos 3 dias põem uns 23 mil tokens em cada pedido: srv (22,0 mil), Canva (1,0 mil)" in s,
        "raio-x: servidor MCP que pesa e não foi usado vira recomendação, com o nome do conector")
s = raio_de("base-piso-usado", do_comeco + gravado + [dois[0], pedido_com("v1", 1, 101_000, ("mcp__srv__x", {}))])
confere("srv 22,0 mil" in s and "Servidores MCP sem nenhum uso" not in s, "raio-x: servidor MCP usado não vira recomendação")
s = raio_de("base-piso-sem-ferramentas", do_comeco + dois)
confere("| Ferramentas e o resto (estas conversas não gravaram quais) | 51,1 mil | 51% |  |" in s and "| Lista de skills | 20,0 mil | 20% |" in s
        and "Servidores MCP: só instruções e nomes" in s, "raio-x: sem o registro das ferramentas, elas ficam no resto e a conta fecha")
s = raio_de("base-piso-en", do_comeco + gravado + dois, env={"PROMOCAO_IDIOMA": "en"})
confere("| MCP servers: tools and instructions | 23.0k | 23% | srv 22.0k, Canva 1.0k |" in s and "D:\\proj\\CLAUDE.md has 201 lines" in s
        and "MCP servers with no use at all in 3 days put about 23k tokens into every request" in s, "raio-x: o mesmo em inglês")
s = raio_de("base-piso-conector", [anexo("mcp_instructions_delta", 0, addedNames=["0b5de2e0-e6ed-4f9d-b195-dcf63714c662"], addedBlocks=["i" * 9_000])] + dois)
confere("| 3,0 mil | 3% | conector 0b5de2e0 3,0 mil |" in s, "raio-x: conector sem o nome gravado aparece com o começo do código")
confere("De onde vem o piso" not in raio_de("base-piso-antigo", dois), "raio-x: conversa sem esses registros não ganha a tabela do piso")
(b20 / "projects" / "D--t" / "medida.jsonl").write_text("\n".join(conversa(*[(6_000, 3_000)] * 25)) + "\n", encoding="utf-8")
s = raio_em(b20 / "projects")
confere("- parado: uns 227 tokens por pedido" in s, "raio-x: o texto dos plugins parados também conta com os caracteres por token medidos")
# raio-x: a conversa retomada ou ramificada vira outro arquivo, com as linhas da anterior copiadas (mesmos ids e mesma
# hora). O copiado já contou na original; na outra conversa, só segue no contexto.
def com_uuid(linhas, nome):
    return [json.dumps(dict(json.loads(l), uuid=f"{nome}{i}")) for i, l in enumerate(linhas)]
original = com_uuid([anexo("hook_additional_context", 0, hookEvent="SessionStart", content=[regras_pt]), pedido("o0", 0, 0, 60_000),
                     fronteira(iso(1), trigger="auto", preTokens=400_000), diga("faz isso"), pedido("o1", 1, 0, 50_000),
                     *resultado("or", "Read", [{"type": "text", "text": "x" * 31_500}, img]), com_advisor("o2", 2, 61_000),
                     pedido("o3", 3, 62_000, 0)], "a")
copiadas = original[:-1] + [sem_uso(original[-1])]
pasta_c = TMP / "base-copia" / "projects" / "D--t"
(pasta_c / "original" / "subagents").mkdir(parents=True)
f_orig, f_copia = pasta_c / "original.jsonl", pasta_c / "copia.jsonl"
novos_c = com_uuid([pedido("o4", 10, 63_000, 0), pedido("o5", 11, 64_000, 0)], "b") + [diga("sem uuid")]  # não é cópia
for f, linhas, idade in ((f_orig, original + [diga("sem uuid")], 60), (f_copia, copiadas + novos_c, 0),
                         (pasta_c / "original" / "subagents" / "a.jsonl", copiadas + com_uuid([pedido("o6", 4, 62_500, 0, "claude-haiku-5-5")], "c"), 0)):
    f.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    os.utime(f, (time.time() - idade,) * 2)
s = raio_em(pasta_c.parent)
confere("2 sessões, 6 pedidos" in s and "(3 mensagens)" in s and "1 subagentes em 1 sessão(ões), 1 pedidos" in s,
        "raio-x: a resposta e a mensagem copiadas para outra conversa (ou para um subagente) contam uma vez")
confere("| D--t | original | 4 |" in s and "| D--t | copia | 2 |" in s and "| faz isso | D--t | 3 |" in s and "| faz isso | D--t | 2 |" in s
        and "uns 50 mil tokens por pedido" in s, "raio-x: o copiado fica na conversa original; a outra só soma os pedidos dela")
confere(all(t in s for t in ("ferramenta: 1.", "Cache reescrito inteiro** 1 vezes", "1 chamadas em 1 sessão(ões)",
                             "Automáticas, por tamanho:** 1,", "- 1 começo(s) de sessão com as regras")),
        "raio-x: imagem, cache reescrito, advisor, compactação e aviso de hook copiados também contam uma vez")
confere("- Read: 60 mil tokens relidos (" in s and "de 12 mil tokens trazidos" in s,
        "raio-x: o resultado copiado segue no contexto da segunda conversa, e só os pedidos novos dela o releem")
so_a, ab, ba = (raio_x.resumo_periodo(fs, None, None) for fs in ([f_orig], [f_orig, f_copia], [f_copia, f_orig]))
confere(ab["pedidos"] == ba["pedidos"] == so_a["pedidos"] + 2 and ab["mensagens"] == ba["mensagens"] == 3
        and abs(ab["custo"] - so_a["custo"] - 0.0454) < 1e-9 and all(abs(ab[k] - ba[k]) < 1e-9 for k in ab),  # 0,0454: só o o4 e o o5
        "raio-x --comparar: a cópia não soma custo, em qualquer ordem de leitura (nem a zerada toma o lugar da completa)")
# raio-x: a tabela oficial de preços, com os nomes que a busca por trecho pode confundir (versão nova, data no fim)
tabela = {(8, 40, .20): "fable-5-2", (10, 50, .25): "fable-5-1", (10, 50, 1.00): "fable-5 fable-5-20260801",
          (4, 20, .20): "opus-5-6 opus-5-5 opus-5-6-20261201", (15, 75, 1.50): "opus-4-1 opus-4 opus-4-1-20250805 opus-4-20250514",
          (5, 25, .50): "opus-5 opus-5-20261001 opus-4-5 opus-4-5-20251101 opus-4-6 opus-4-7 opus-4-8",
          (2, 10, .10): "sonnet-5-6 sonnet-5-5", (2, 10, .20): "sonnet-5 sonnet-5-20260901",
          (3, 15, .30): "sonnet-4 sonnet-4-20250514 sonnet-4-5-20250929 sonnet-4-6", (.10, .50, .01): "haiku-5-5",
          (1, 5, .10): "haiku-4-5 haiku-4-5-20251001"}
errados = {m: raio_x.preco("claude-" + m) for p, ms in tabela.items() for m in ms.split() if raio_x.preco("claude-" + m) != p}
confere(not errados, "raio-x: cada modelo no preço da tabela oficial" + (f" (errados: {errados})" if errados else ""))
def haiku(cr, cw):  # custo de um pedido do Haiku 5.5 com 1.000 tokens de saída
    return sum(raio_x.custo({"modelo": "claude-haiku-5-5", "cr": cr, "cw": cw, "w1h": cw, "w5m": 0, "inp": 0, "saida": 1_000}).values())
confere(abs(haiku(90_000, 10_000) - 0.0034) < 1e-9 and abs(haiku(90_000, 10_001) - 0.0170010) < 1e-9
        and abs(raio_x.custo_outro("claude-haiku-5-5", 60_000, 50_000, 1_000) - 0.035) < 1e-9,
        "raio-x: o Haiku 5.5 cobra mais acima de 100 mil tokens de entrada, com o cache lido e o escrito na conta")
_h = {str(i): {"modelo": "claude-haiku-5-5", "ctx": 150_000} for i in range(40)}
confere(abs(raio_x.simular(_h, 400_000)[0] - 0.30) < 1e-9 and abs(raio_x.simular_etapas(list(_h.values()))[0] - 0.30) < 1e-9,
        "raio-x: as simulações também usam o preço do Haiku 5.5 pelo tamanho de cada pedido")

# screenshot_menor.py
SC = "mcp__Claude_Browser__computer"
c, j = hook("screenshot_menor.py", {"tool_name": SC, "tool_input": {"action": "screenshot"}})
confere(j and j["hookSpecificOutput"]["updatedInput"] == {"action": "screenshot", "scale": 0.5}, "screenshot sem escala sai em 0.5")
c, j = hook("screenshot_menor.py", {"tool_name": SC, "tool_input": {"action": "screenshot", "scale": 1}})
confere(j is None, "escala dada pelo Claude é respeitada")
c, j = hook("screenshot_menor.py", {"tool_name": SC, "tool_input": {"action": "left_click", "coordinate": [1, 2]}})
confere(j is None, "clique não é mexido")
c, j = hook("screenshot_menor.py", {"tool_name": SC, "tool_input": {"action": "zoom", "region": [0, 0, 9, 9]}})
confere(j is None, "zoom (pedido de detalhe) não é mexido")
lote = {"actions": [{"name": "navigate", "input": {"url": "https://exemplo.com"}},
                    {"name": "computer", "input": {"action": "left_click", "ref": "ref_1"}},
                    {"name": "computer", "input": {"action": "screenshot"}}]}
c, j = hook("screenshot_menor.py", {"tool_name": "mcp__Claude_Browser__browser_batch", "tool_input": lote})
novo = j and j["hookSpecificOutput"]["updatedInput"]["actions"]
confere(novo and novo[2]["input"] == {"action": "screenshot", "scale": 0.5} and novo[:2] == lote["actions"][:2],
        "no lote, só o screenshot ganha escala")
c, j = hook("screenshot_menor.py", {"tool_name": SC, "tool_input": {"action": "screenshot"}}, {"PROMOCAO_SCREENSHOT_ESCALA": "1"})
confere(j is None, "PROMOCAO_SCREENSHOT_ESCALA=1 desliga")
c, j = hook("screenshot_menor.py", {"tool_name": SC, "tool_input": "quebrado"})
confere(c == 0 and j is None, "entrada estranha não quebra")

# todos os hooks: entrada estranha não pode virar erro de hook na tela do usuário
estranhas = [b"", b"[]", b"nao e json", b'{"tool_input": null}', b'{"tool_input": {"file_path": 5}}',
             b'{"tool_input": {"command": ["a"]}}', b'{"cwd": 7, "source": "clear"}', b'{"tool_name": 5, "tool_input": {"action": "screenshot"}}',
             b'{"tool_name": "mcp__Claude_Browser__browser_batch", "tool_input": {"actions": "x"}}']
for script in ("regras.py", "guarda_leitura.py", "encurtar_testes.py", "screenshot_menor.py"):
    ruins = [e for e in estranhas if (lambda r: r.returncode != 0 or r.stderr.strip())(subprocess.run(
        [sys.executable, "-I", "-S", str(SCRIPTS / script)], input=e, capture_output=True, timeout=30))]
    confere(not ruins, f"{script} aguenta entrada estranha" + (f" (falhou: {ruins[0][:40]!r})" if ruins else ""))
c, o = hook("encurtar_testes.py", {"tool_input": {"command": "pytest -q"}}, {"PROMOCAO_TESTES_LINHAS": "abc"})
confere(c == 0 and o is not None and o["hookSpecificOutput"]["updatedInput"]["command"].endswith("tail -n 150"), "PROMOCAO_TESTES_LINHAS inválida volta ao padrão")
c, o = hook("guarda_leitura.py", {"session_id": "env-ruim", "tool_input": {"file_path": str(grande)}}, {"PROMOCAO_LEITURA_MAX_KB": "x"})
confere(c == 0 and o and o["hookSpecificOutput"]["permissionDecision"] == "deny", "PROMOCAO_LEITURA_MAX_KB inválida volta ao padrão")

# compactacao.py: onde o Claude Code compacta sozinho, pelas regras da documentação
import compactacao  # pyright: ignore[reportMissingImports]  (vem do sys.path acima)
nada = TMP / "nao-existe.json"
cfg_c = TMP / "compactacao-settings.json"
cfg_c.write_text(json.dumps({"autoCompactWindow": 500000, "modelSettings": {"claude-opus-5-5": {"autoCompactWindow": "1M"}}}),
                 encoding="utf-8-sig")
proj_c = TMP / "compactacao-projeto"
(proj_c / ".claude").mkdir(parents=True)
(proj_c / ".claude" / "settings.local.json").write_text('{"modelSettings": {"claude-opus-5-5": {"autoCompactWindow": "auto"}}}',
                                                        encoding="utf-8")
for nome, kw, esperado in [
        ("padrão: janela auto de 400 mil", dict(env={}, usuario=nada), 367_000),
        ("ajuste de 40%: volta a janela para 1 milhão", dict(env={"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "40"}, usuario=nada), 392_000),
        ("versão antes da 2.1.334: 1 milhão", dict(versao="2.1.331", env={}, usuario=nada), 967_000),
        ("modelo de 200 mil", dict(janela_modelo=200_000, env={}, usuario=nada), 167_000),
        ("modelo antigo com 1 milhão (Opus 4.6)", dict(modelo="claude-opus-4-6[1m]", env={}, usuario=nada), 967_000),
        ("CLAUDE_CODE_AUTO_COMPACT_WINDOW=200k", dict(env={"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "200k"}, usuario=nada), 167_000),
        ("CLAUDE_CODE_AUTO_COMPACT_WINDOW abaixo de 100 mil sobe para 100 mil", dict(env={"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "50"}, usuario=nada), 67_000),
        ("CLAUDE_CODE_AUTO_COMPACT_WINDOW inválida é ignorada", dict(env={"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "abc"}, usuario=nada), 367_000),
        ("autoCompactWindow do settings.json", dict(modelo="claude-sonnet-5", env={}, usuario=cfg_c), 467_000),
        ("modelSettings do modelo vale mais que o autoCompactWindow", dict(modelo="claude-opus-5-5-20261001", env={}, usuario=cfg_c), 967_000),
        ("a variável vale mais que os settings.json", dict(modelo="claude-opus-5-5", env={"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "400000"}, usuario=cfg_c), 367_000),
        ("settings.local.json do projeto vale mais que o do usuário", dict(modelo="claude-opus-5-5", cwd=proj_c, env={}, usuario=cfg_c), 367_000)]:
    confere(compactacao.ponto(**kw) == esperado, f"compactação: {nome} ({esperado // 1000} mil)")

# instalar.py num settings.json de teste
cfg = TMP / "settings.json"
cfg.write_text(json.dumps({"enabledPlugins": {"outro@loja": True}, "hooks": {"Stop": []}}), encoding="utf-8")
inst = lambda *a, entrada="s\n": subprocess.run([sys.executable, str(RAIZ / "instalar.py"), "--settings", str(cfg), *a], input=entrada,
                                                capture_output=True, text=True, encoding="utf-8", timeout=60)
inst()
s = json.loads(cfg.read_text(encoding="utf-8"))
confere(s["extraKnownMarketplaces"]["limit-stretch"]["source"] == {"source": "directory", "path": str(RAIZ)}
        and s["enabledPlugins"] == {"outro@loja": True, "limit-stretch@limit-stretch": True}
        and "statusline.py" in s["statusLine"]["command"] and s["hooks"] == {"Stop": []}, "instala sem estragar o resto")
confere(len(list(TMP.glob("settings.json.antes-limit-stretch-*"))) == 1, "guarda cópia antes de mexer")
r = inst(entrada="n\n")  # instalar de novo: nada muda
confere("Nada mudou" in r.stdout, "instalar de novo não muda nada")
inst("--remover")
s = json.loads(cfg.read_text(encoding="utf-8"))
confere(s == {"enabledPlugins": {"outro@loja": True}, "hooks": {"Stop": []}}, "remover devolve o settings ao que era")
inst(entrada="s\ns\n")
confere("env" not in json.loads(cfg.read_text(encoding="utf-8")),
        "instalar não liga mais o ajuste de compactação (o padrão do Claude Code já compacta perto de 367 mil)")
cfg.write_text(json.dumps({"env": {"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "40", "OUTRA": "1"}}), encoding="utf-8")
r = inst(entrada="s\ns\n")
confere("agora atrasa a compactação" in r.stdout and json.loads(cfg.read_text(encoding="utf-8")).get("env") == {"OUTRA": "1"},
        "o ajuste de 40% de versões antigas: oferece tirar e tira, sem mexer no resto do env")
cfg.write_text(json.dumps({"env": {"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "40"}}), encoding="utf-8")
inst(entrada="s\nn\n")
fica = json.loads(cfg.read_text(encoding="utf-8")).get("env") == {"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "40"}
inst("--remover")
confere(fica and json.loads(cfg.read_text(encoding="utf-8")) == {}, "recusando, o ajuste de 40% fica; o remover tira")
cfg.write_text(json.dumps({"env": {"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "70"}}), encoding="utf-8")
inst(entrada="s\ns\n")
confere(json.loads(cfg.read_text(encoding="utf-8"))["env"]["CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"] == "70", "não mexe num valor que você já escolheu")
cfg.write_text(json.dumps({"hooks": {"Stop": []}}), encoding="utf-8-sig")  # BOM, como o PowerShell 5.1 grava
r = inst(entrada="s\nn\n")
confere(r.returncode == 0 and json.loads(cfg.read_text(encoding="utf-8")).get("enabledPlugins", {}).get("limit-stretch@limit-stretch") is True,
        "instala num settings.json com BOM")
for ruim in ("[]", '{"env": ["x"]}', '{"statusLine": "py x.py"}', "{quebrado"):
    cfg.write_text(ruim, encoding="utf-8")
    copias = len(list(TMP.glob("settings.json.antes-limit-stretch-*")))
    r1, r2 = inst(entrada="s\ns\n"), inst("--remover")
    confere(r1.returncode != 0 and r2.returncode != 0 and "nada foi alterado" in r1.stderr and "Traceback" not in r1.stderr + r2.stderr
            and cfg.read_text(encoding="utf-8") == ruim and len(list(TMP.glob("settings.json.antes-limit-stretch-*"))) == copias,
            f"settings.json estranho ({ruim[:20]}): avisa sem traceback e não grava nada")
cfg.write_text(json.dumps({"env": None, "hooks": {}}), encoding="utf-8")
r = inst("--remover")
confere(r.returncode == 0 and "não estava instalado" in r.stdout, "remover sem nada instalado (e env nulo) não muda nada")

# Até a versão 1.3.0 o plugin se chamava promocao-limite. Instalar tira a instalação antiga (a loja, o plugin e a linha
# de status, mesmo de outro clone e com \ no caminho) e põe a nova, sem perguntar pela linha de status; o --remover
# tira as duas. Uma linha de status que só cita o caminho antigo é de outra pessoa: pergunta.
LINHA_NOVA = f'{"py -3" if shutil.which("py") else "python3"} -I -S "{(SCRIPTS / "statusline.py").as_posix()}"'
loja_outra = {"source": {"source": "github", "repo": "x/y"}}
antiga = {"extraKnownMarketplaces": {"promocao-limite": {"source": {"source": "directory", "path": "C:/outro"}},
                                     "loja": loja_outra},
          "enabledPlugins": {"outro@loja": True, "promocao-limite@promocao-limite": True},
          "statusLine": {"type": "command", "padding": 0,
                         "command": 'python3 -I -S "/home/x/outro/plugins/promocao-limite/scripts/statusline.py"'},
          "hooks": {"Stop": []}}
sem_antiga = {"extraKnownMarketplaces": {"loja": loja_outra}, "enabledPlugins": {"outro@loja": True}, "hooks": {"Stop": []}}
cfg.write_text(json.dumps(antiga), encoding="utf-8")
r = inst(entrada="")
s = json.loads(cfg.read_text(encoding="utf-8"))
confere(r.returncode == 0 and r.stdout.count("agora se chama LimitStretch") == 1 and "Trocar pela do plugin" not in r.stdout
        and s["extraKnownMarketplaces"] == {"loja": loja_outra, "limit-stretch": {"source": {"source": "directory", "path": str(RAIZ)}}}
        and s["enabledPlugins"] == {"outro@loja": True, "limit-stretch@limit-stretch": True}
        and s["statusLine"] == {"type": "command", "padding": 0, "command": LINHA_NOVA} and s["hooks"] == {"Stop": []},
        "instalação antiga (promocao-limite): instalar tira a loja, o plugin e a linha de status antigos e põe os novos")
r = inst(entrada="")
confere("Nada mudou" in r.stdout and "agora se chama" not in r.stdout, "depois da troca, instalar de novo não muda nada")
r = inst("--remover")
confere(json.loads(cfg.read_text(encoding="utf-8")) == sem_antiga, "remover depois da troca devolve o settings ao resto")
cfg.write_text(json.dumps(dict(antiga, enabledPlugins={"outro@loja": True, "promocao-limite@promocao-limite": True,
                                                       "limit-stretch@limit-stretch": True})), encoding="utf-8")
r = inst("--remover")
confere("Removido" in r.stdout and json.loads(cfg.read_text(encoding="utf-8")) == sem_antiga,
        "remover tira a instalação antiga e a nova juntas")
cfg.write_text(json.dumps(antiga), encoding="utf-8")
r = inst("--remover")
confere("Removido" in r.stdout and json.loads(cfg.read_text(encoding="utf-8")) == sem_antiga,
        "remover tira a instalação antiga sozinha (com a linha de status dela)")
# Pelo GitHub (sem a loja no settings.json), com py -3 e o caminho do Windows com \
cfg.write_text(json.dumps({"enabledPlugins": {"promocao-limite@promocao-limite": False}, "statusLine": {
    "type": "command", "command": 'py -3 -I -S "C:\\Users\\x\\clone\\plugins\\promocao-limite\\scripts\\statusline.py"'}}),
    encoding="utf-8")
r = inst(entrada="")
s = json.loads(cfg.read_text(encoding="utf-8"))
confere("agora se chama LimitStretch" in r.stdout and "Trocar pela do plugin" not in r.stdout
        and s["enabledPlugins"] == {"limit-stretch@limit-stretch": True} and s["statusLine"]["command"] == LINHA_NOVA,
        "instalação antiga com py -3 e \\ no caminho: troca a linha de status sem perguntar")
terceira = {"type": "command", "command": 'sh -c "python3 /x/plugins/promocao-limite/scripts/statusline.py | head -1"'}
cfg.write_text(json.dumps(dict(antiga, statusLine=terceira)), encoding="utf-8")
r = inst(entrada="n\n")
s = json.loads(cfg.read_text(encoding="utf-8"))
confere("agora se chama LimitStretch" in r.stdout and "Você já tem uma linha de status" in r.stdout and s["statusLine"] == terceira
        and "promocao-limite" not in s["extraKnownMarketplaces"] and "promocao-limite@promocao-limite" not in s["enabledPlugins"],
        "linha de status de outra pessoa que só cita o caminho antigo: pergunta e, recusando, fica")
inst("--remover")
confere(json.loads(cfg.read_text(encoding="utf-8")) == dict(sem_antiga, statusLine=terceira),
        "remover não tira a linha de status de outra pessoa")

# Com o settings.json num repositório git que já acompanha o arquivo: commit do estado de antes e do de depois, sem
# cópia. Uma mudança de fora ainda sem commit vira o commit de antes.
if shutil.which("git"):
    rep = TMP / "com-git"
    rep.mkdir()
    g = lambda *a: subprocess.run(["git", "-C", str(rep), *a], capture_output=True, text=True, encoding="utf-8", timeout=60)
    cg = rep / "settings.json"
    cg.write_text(json.dumps({"hooks": {}}), encoding="utf-8")
    for passo in (("init", "-q"), ("config", "user.name", "Teste"), ("config", "user.email", "teste@exemplo.com"),
                  ("add", "settings.json"), ("commit", "-q", "-m", "inicial")):
        g(*passo)
    cg.write_text(json.dumps({"hooks": {}, "outra": 1}), encoding="utf-8")
    ig = lambda *a: subprocess.run([sys.executable, str(RAIZ / "instalar.py"), "--settings", str(cg), *a], input="n\n",
                                   capture_output=True, text=True, encoding="utf-8", timeout=60)
    r = ig()
    confere(g("log", "--format=%s").stdout.split("\n")[:3] == ["limit-stretch: liga o plugin",
            "settings.json: estado antes do instalador do LimitStretch", "inicial"]
            and not g("status", "--porcelain").stdout.strip() and not list(rep.glob("settings.json.antes-limit-stretch-*"))
            and "Commit no git" in r.stdout, "settings.json no git: commit antes e depois, e nenhuma cópia")
    ig("--remover")
    confere(g("log", "-1", "--format=%s").stdout.strip() == "limit-stretch: desliga o plugin"
            and json.loads(cg.read_text(encoding="utf-8")) == {"hooks": {}, "outra": 1}
            and not list(rep.glob("settings.json.antes-limit-stretch-*")), "remover também commita, sem cópia")
    # Commit que falha (outro git segurando o índice; sem nome e e-mail dá no mesmo): o instalador volta para a cópia
    (rep / ".git" / "index.lock").write_text("", encoding="utf-8")
    cg.write_text(json.dumps({"hooks": {}, "terceira": 1}), encoding="utf-8")
    r = ig()
    (rep / ".git" / "index.lock").unlink()
    confere(len(list(rep.glob("settings.json.antes-limit-stretch-*"))) == 1 and "Cópia do anterior" in r.stdout
            and "limit-stretch@limit-stretch" in cg.read_text(encoding="utf-8"), "commit que falha: cai na cópia e instala igual")
    # A troca da instalação antiga também vai para o git: o commit anterior guarda a antiga, o novo só tem a nova
    rep2 = TMP / "com-git-antiga"
    rep2.mkdir()
    g2 = lambda *a: subprocess.run(["git", "-C", str(rep2), *a], capture_output=True, text=True, encoding="utf-8", timeout=60)
    cg2 = rep2 / "settings.json"
    cg2.write_text(json.dumps(antiga), encoding="utf-8")
    for passo in (("init", "-q"), ("config", "user.name", "Teste"), ("config", "user.email", "teste@exemplo.com"),
                  ("add", "settings.json"), ("commit", "-q", "-m", "inicial")):
        g2(*passo)
    ig2 = lambda *a: subprocess.run([sys.executable, str(RAIZ / "instalar.py"), "--settings", str(cg2), *a], input="",
                                    capture_output=True, text=True, encoding="utf-8", timeout=60)
    r = ig2()
    s = json.loads(cg2.read_text(encoding="utf-8"))
    confere(g2("log", "--format=%s").stdout.split("\n")[:2] == ["limit-stretch: liga o plugin", "inicial"]
            and "agora se chama LimitStretch" in r.stdout and "Commit no git" in r.stdout
            and "promocao-limite@promocao-limite" in g2("show", "HEAD~1:settings.json").stdout
            and s["enabledPlugins"] == {"outro@loja": True, "limit-stretch@limit-stretch": True}
            and s["statusLine"]["command"] == LINHA_NOVA and "promocao-limite" not in s["extraKnownMarketplaces"]
            and not g2("status", "--porcelain").stdout.strip() and not list(rep2.glob("settings.json.antes-*")),
            "settings.json no git: a troca da instalação antiga vira um commit, sem cópia")
    cg2.write_text(json.dumps(antiga), encoding="utf-8")  # a antiga de volta, de fora e sem commit
    ig2("--remover")
    confere(g2("log", "-2", "--format=%s").stdout.split("\n")[:2] == ["limit-stretch: desliga o plugin",
            "settings.json: estado antes do instalador do LimitStretch"]
            and json.loads(cg2.read_text(encoding="utf-8")) == sem_antiga and not list(rep2.glob("settings.json.antes-*")),
            "settings.json no git: remover tira a instalação antiga e commita")
else:
    print("pulado: sem git neste sistema, os testes do commit do instalador não rodaram")

# Windows, Mac e Linux: a linha de status usa py -3 onde o py existe e python3 onde não existe; reinstalar e remover
# reconhecem as duas formas
cfg.write_text("{}", encoding="utf-8")
inst(entrada="s\nn\n")
linha = json.loads(cfg.read_text(encoding="utf-8"))["statusLine"]["command"]
confere(linha.startswith(("py -3" if shutil.which("py") else "python3") + " -I -S "), "linha de status com o Python deste sistema")
inst("--remover")
sem_py = lambda *a, entrada: subprocess.run([sys.executable, str(RAIZ / "instalar.py"), "--settings", str(cfg), *a],
                                            input=entrada, capture_output=True, text=True, encoding="utf-8", timeout=60,
                                            env=dict(os.environ, PATH=str(TMP)))
sem_py(entrada="s\nn\n")
linha = json.loads(cfg.read_text(encoding="utf-8"))["statusLine"]["command"]
confere(linha.startswith("python3 -I -S ") and linha.endswith('statusline.py"'), "sem py no PATH (Mac e Linux), a linha de status usa python3")
r = inst(entrada="n\n")
confere("já está ligada" in r.stdout and "Nada mudou" in r.stdout, "reinstalar reconhece a linha de status com python3")
inst("--remover")
confere("statusLine" not in json.loads(cfg.read_text(encoding="utf-8")), "remover tira a linha de status com python3")

# Os hooks pelo shell, como o Claude Code roda (sh -c no Mac e no Linux, Git Bash no Windows). Com py no PATH e sem
# ele (só python3, como no Mac e no Linux), a saída e o código têm de ser os da chamada direta.
sh = SH
confere(sh is not None, "shell dos hooks encontrado (sh; no Windows, o Git Bash)")
confere(all(h.get("onFailure") == "continue" for m in hk["hooks"]["PreToolUse"] for h in m["hooks"]),
        "PreToolUse com onFailure continue: sem Git Bash, o hook falha mas não trava o Read nem o Bash")
if sh:
    shim = TMP / "so-python3"
    shim.mkdir()
    (shim / "python3").write_text(f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "$@"\n', encoding="utf-8")
    os.chmod(shim / "python3", 0o755)
    limpo = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    limpo["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN)
    so_python3 = dict(limpo, PATH=str(shim))
    r = subprocess.run([sh, "-c", "command -v py || echo SEM_PY"], capture_output=True, text=True, env=so_python3)
    confere(r.stdout.strip() == "SEM_PY", "o PATH de teste sem py não acha py")
    lido = TMP / "lancador-grande.py"
    lido.write_text("x = 1  # linha de teste comprida\n" * 3000, encoding="utf-8")
    tr = TMP / "lancador.jsonl"
    tr.write_text(json.dumps({"type": "assistant", "message": {"usage": {"input_tokens": 10, "cache_read_input_tokens": 160_000,
                                                                         "cache_creation_input_tokens": 0}}}) + "\n", encoding="utf-8")
    entradas = {"regras.py": {"hook_event_name": "SessionStart", "source": "startup"},
                "guarda_leitura.py": {"tool_name": "Read", "tool_input": {"file_path": str(lido)}},
                "encurtar_testes.py": {"tool_name": "Bash", "tool_input": {"command": "pytest -q"}},
                "screenshot_menor.py": {"tool_name": "mcp__Claude_Browser__computer", "tool_input": {"action": "screenshot"}},
                "aviso_contexto.py": {"transcript_path": str(tr)}}
    n = 0
    for cmd in comandos:
        script = re.search(r"scripts/(\w+\.py)", cmd).group(1)
        res = []
        for modo in ("direto", "sh", "só python3"):
            n += 1
            dados = json.dumps(dict(entradas[script], session_id=f"lancador-{RODADA}-{n}")).encode("utf-8")
            argv = [sys.executable, "-I", "-S", str(SCRIPTS / script)] if modo == "direto" else [sh, "-c", cmd]
            r = subprocess.run(argv, input=dados, capture_output=True, timeout=60, env=so_python3 if modo == "só python3" else limpo)
            res.append((r.returncode, r.stdout, r.stderr))
        confere(res[0][1] and all(x[:2] == res[0][:2] and not x[2] for x in res), f"hook pelo shell, com py e só com python3: {script}")

# Em inglês: a língua vem do PROMOCAO_IDIOMA ou do locale do sistema, e o texto sai inteiro em inglês
def lingua(**env):
    limpo = {k: v for k, v in os.environ.items() if k not in ("PROMOCAO_IDIOMA", "LC_ALL", "LC_MESSAGES", "LANG")}
    r = subprocess.run([sys.executable, "-I", "-S", "-c", "import sys; sys.path.insert(0, sys.argv[1]); "
                        "from idioma import idioma; print(idioma())", str(SCRIPTS)],
                       capture_output=True, text=True, timeout=30, env=dict(limpo, **env))
    return r.stdout.strip()
confere(lingua(LANG="pt_BR.UTF-8") == "pt" and lingua(LANG="pt_PT") == "pt" and lingua(LANG="en_US.UTF-8") == "en"
        and lingua(LANG="de_DE.UTF-8") == "en" and lingua(LC_ALL="Portuguese_Brazil.1252") == "pt",
        "língua pelo locale: português dá pt, qualquer outra dá en")
confere(lingua(LC_ALL="en_US.UTF-8", LANG="pt_BR.UTF-8") == "en" and lingua(LC_MESSAGES="pt_BR", LANG="en_US") == "pt",
        "língua: LC_ALL vale mais que LC_MESSAGES, que vale mais que LANG")
confere(lingua(PROMOCAO_IDIOMA="pt", LANG="en_US") == "pt" and lingua(PROMOCAO_IDIOMA="EN", LANG="pt_BR") == "en"
        and lingua(PROMOCAO_IDIOMA="xx", LANG="pt_BR") == "pt", "PROMOCAO_IDIOMA manda; valor desconhecido segue o locale")
confere(lingua(LANG="C") in ("pt", "en") and lingua() in ("pt", "en"), "locale C ou vazio: cai no sistema, sem erro")
EN = {"PROMOCAO_IDIOMA": "en"}
sem_pt = lambda t: t and not re.search(r"[ãõçáéíóúâêà]|\bmil\b|\bvocê\b|\bcontexto\b", t)
c, o = hook("regras.py", {"hook_event_name": "SessionStart", "source": "startup"}, EN)
ctx = o["hookSpecificOutput"]["additionalContext"]
en_ctx = {"regras": ctx}  # os textos em inglês que os hooks põem no contexto, para o raio-x reconhecer adiante
confere("(Sonnet; simple swaps, with `model: haiku`)" in ctx, "em inglês: o Haiku no operario, só numa troca simples")
confere(c == 0 and ctx.startswith("The user installed the LimitStretch plugin") and "limit-stretch:explorador" in ctx
        and sem_pt(ctx), "em inglês: regras da sessão")
(proj / ".claude" / "passagem.md").write_text("# Handoff\n", encoding="utf-8")
c, o = hook("regras.py", {"hook_event_name": "SessionStart", "source": "clear", "cwd": str(proj)}, EN)
ctx = o["hookSpecificOutput"]["additionalContext"]
en_ctx["passagem"] = ctx
confere("Work handoff: an earlier session saved its state in" in ctx and " min ago" in ctx, "em inglês: aponta a passagem")
c, o = hook("guarda_leitura.py", {"session_id": "en-" + RODADA, "tool_name": "Read", "tool_input": {"file_path": str(grande)}}, EN)
motivo = o["hookSpecificOutput"]["permissionDecisionReason"] if o else ""
confere(motivo.startswith("Large file (5000 lines") and sem_pt(motivo), "em inglês: guarda de leitura")
transc.write_text(json.dumps({"type": "assistant", "message": {"usage": {"cache_read_input_tokens": 160_000}}}) + "\n", encoding="utf-8")
o = hook("aviso_contexto.py", {"session_id": f"en-ctx-{RODADA}", "transcript_path": str(transc)}, EN)[1]
en_ctx["faixa"] = (o or {}).get("hookSpecificOutput", {}).get("additionalContext", "")
confere(o and o["systemMessage"].startswith("Context at 160k tokens: every message rereads all of it")
        and "This session's context is at 160k tokens. Measured before" in o["hookSpecificOutput"]["additionalContext"]
        and sem_pt(o["systemMessage"] + o["hookSpecificOutput"]["additionalContext"]), "em inglês: aviso da faixa de contexto")
transc.write_text(json.dumps({"type": "assistant", "message": {"usage": {"cache_read_input_tokens": 300_000}}}) + "\n", encoding="utf-8")
o = hook("aviso_contexto.py", {"session_id": f"en-ctx-{RODADA}", "transcript_path": str(transc)}, EN)[1]
en_ctx["perto"] = (o or {}).get("hookSpecificOutput", {}).get("additionalContext", "")
confere(o and "Claude Code auto-compacts near 367k" in o["systemMessage"] and "passar-a-limpo skill saves the state now" in o["systemMessage"]
        and "close to automatic compaction (367k)" in o["hookSpecificOutput"]["additionalContext"], "em inglês: aviso de compactação próxima")
o = parado(200_000, 180, EN, sid="en-frio")
en_ctx["cache frio"] = (o or {}).get("hookSpecificOutput", {}).get("additionalContext", "")
confere(o and o["systemMessage"].startswith("It's been 3 h since the last reply: this conversation's cache has expired")
        and "The conversation cache expired" in o["hookSpecificOutput"]["additionalContext"] and sem_pt(o["systemMessage"]),
        "em inglês: aviso de cache frio")
transc.write_text(json.dumps({"type": "assistant", "message": {"usage": {"cache_read_input_tokens": 160_000}}}) + "\n", encoding="utf-8")
for _ in range(20):
    o = hook("aviso_contexto.py", {"session_id": f"meio-en-{RODADA}", "transcript_path": str(transc), "hook_event_name": "PostToolUse"}, EN)[1]
en_ctx["meio"] = (o or {}).get("hookSpecificOutput", {}).get("additionalContext", "")
confere(o and "in the middle of a long task" in o["systemMessage"] and "20 tool calls in this turn" in o["hookSpecificOutput"]["additionalContext"]
        and "limit-stretch:etapa subagent" in o["hookSpecificOutput"]["additionalContext"], "em inglês: aviso no meio do turno longo")
r = subprocess.run([sys.executable, "-I", "-S", str(SCRIPTS / "statusline.py")], input=json.dumps({
    "model": {"display_name": "Opus 5.5"}, "effort": {"level": "max"},
    "rate_limits": {"five_hour": {"used_percentage": 42.4, "resets_at": 1900000000}, "seven_day": {"used_percentage": 81}},
    "context_window": {"used_percentage": 12, "context_window_size": 1000000},
    "prompt_cache": {"warm": False, "hit_ratio": 0.93}}), capture_output=True, text=True, encoding="utf-8", timeout=30,
    env=dict(os.environ, **EN))
linha = re.sub(r"\033\[\d+m", "", r.stdout)
confere(all(t in linha for t in ("Opus 5.5 · max", "5h 42% resets ", "week 81%", "context 120k/", "cache cold 93%")) and sem_pt(linha),
        "em inglês: linha de status")
cfg_en = TMP / "ingles" / "settings.json"
cfg_en.parent.mkdir()
cfg_en.write_text("{}", encoding="utf-8")
ie = lambda *a, entrada="": subprocess.run([sys.executable, str(RAIZ / "instalar.py"), "--settings", str(cfg_en), *a], input=entrada,
                                           capture_output=True, text=True, encoding="utf-8", timeout=60, env=dict(os.environ, **EN))
r = ie(entrada="y\n")
confere(r.returncode == 0 and "[Y/n]" in r.stdout and "Copy of the previous settings" in r.stdout and "Done: the plugin" in r.stdout
        and "statusLine" in json.loads(cfg_en.read_text(encoding="utf-8")), "em inglês: o instalador pergunta em inglês e aceita y")
r = ie(entrada="n\n")
confere("The plugin's status line is already on." in r.stdout and "Already installed. Nothing changed." in r.stdout,
        "em inglês: instalar de novo não muda nada")
r1, r2 = ie("--remover"), ie("--remover")
confere("Removed." in r1.stdout and "The plugin was not installed. Nothing changed." in r2.stdout
        and json.loads(cfg_en.read_text(encoding="utf-8")) == {}, "em inglês: remover")
cfg_en.write_text(json.dumps(antiga), encoding="utf-8")
r = ie(entrada="")
s = json.loads(cfg_en.read_text(encoding="utf-8"))
confere(r.stdout.count("The plugin is now called LimitStretch: the old installation (promocao-limite@promocao-limite)") == 1
        and "Replace it" not in r.stdout and s["enabledPlugins"] == {"outro@loja": True, "limit-stretch@limit-stretch": True},
        "em inglês: a troca da instalação antiga é dita numa linha")
cfg_en.write_text("{quebrado", encoding="utf-8")
r = ie(entrada="y\n")
confere(r.returncode != 0 and "is not valid JSON" in r.stderr and "nothing was changed" in r.stderr and "Traceback" not in r.stderr,
        "em inglês: settings.json quebrado avisa sem traceback")
if shutil.which("git"):
    cfg_en.write_text("{}", encoding="utf-8")
    ge = lambda *a: subprocess.run(["git", "-C", str(cfg_en.parent), *a], capture_output=True, text=True, encoding="utf-8", timeout=60)
    for passo in (("init", "-q"), ("config", "user.name", "Teste"), ("config", "user.email", "teste@exemplo.com"),
                  ("add", "settings.json"), ("commit", "-q", "-m", "inicial")):
        ge(*passo)
    cfg_en.write_text('{"outra": 1}', encoding="utf-8")
    r = ie(entrada="n\n")
    confere(ge("log", "--format=%s").stdout.split("\n")[:2] == ["limit-stretch: turn the plugin on",
            "settings.json: state before the LimitStretch installer"] and "Commit in git at" in r.stdout,
            "em inglês: as mensagens de commit do instalador")
# O raio-x em inglês reconhece os textos que os hooks põem no contexto em inglês (e no meio de conversas em português)
s = raio_de("base-en", [anexo("hook_additional_context", 0, hookEvent="SessionStart", content=[en_ctx["regras"]]),
                        anexo("hook_additional_context", 0, hookEvent="SessionStart", content=[en_ctx["passagem"]]),
                        pedido("e0", 1, 0, 60_000)]
                       + [anexo("hook_additional_context", 2, content=[en_ctx[k]]) for k in ("faixa", "perto", "cache frio")]
                       + [anexo("hook_additional_context", 3, hookEvent="PostToolUse", content=[en_ctx["meio"]]),
                          anexo("hook_additional_context", 3, content=["O contexto desta sessão está em 320 mil tokens."])]
                       + resultado("en", "Read", "x")[:1] + [json.dumps({"type": "user", "message": {"content": [{
                           "type": "tool_result", "tool_use_id": "en", "is_error": True, "content": motivo}]}}),
                           pedido("e1", 9, 60_000, 0)], env=EN)
# o começo depois do /clear traz as regras e a passagem: são 2 começos com as regras
confere("- 2 session start(s) with the saving rules" in s and "- 1 notice(s) to read the saved handoff" in s
        and "- 4 large-context notice(s) (1 close to automatic compaction, 1 in the middle of a long turn)" in s
        and "- 1 cold-cache notice(s) on return from a break" in s and "- 1 full read(s) of a large file held back" in s,
        "em inglês: o raio-x reconhece o que os hooks fizeram em inglês e em português")
# O raio-x reconhece as regras e o Read segurado nas conversas de depois da troca de nome e nas de antes (o plugin se
# chamava promocao-limite até a versão 1.3.0), em português e em inglês. Os textos novos vêm dos hooks; os antigos
# estão congelados como a versão 1.3.0 os punha.
c, o = hook("guarda_leitura.py", {"session_id": "nomes-" + RODADA, "tool_name": "Read", "tool_input": {"file_path": str(grande)}})
negado_pt = o["hookSpecificOutput"]["permissionDecisionReason"] if o else ""
regras_antigas = [
    "O usuário instalou o plugin promocao-limite para o limite de uso do Claude render mais. O modelo e o esforço continuam "
    "como ele escolheu; o objetivo é cortar o desperdício em volta.",
    "The user installed the promocao-limite plugin so Claude's usage limit goes further. The model and effort stay as they "
    "chose; the goal is to cut the waste around them."]
negados_antigos = [
    "Arquivo grande (5000 linhas, 29 KB, uns 7 mil tokens). Lido inteiro, ele fica no contexto e é relido em todo pedido "
    "daqui para frente. Ache o trecho com Grep e leia com offset/limit, ou peça ao subagente promocao-limite:explorador. Se "
    "precisar mesmo dele inteiro, repita este mesmo Read e ele passa.",
    "Large file (5000 lines, 29 KB, about 7k tokens). Read whole, it stays in context and is reread on every request from "
    "here on. Find the section with Grep and read it with offset/limit, or ask the promocao-limite:explorador subagent. If "
    "you really need the whole file, repeat this same Read and it will go through."]
confere("plugin LimitStretch para o limite" in regras_pt and "installed the LimitStretch plugin" in en_ctx["regras"]
        and "limit-stretch:explorador" in negado_pt and "limit-stretch:explorador" in motivo,
        "os hooks falam o nome novo: plugin LimitStretch, subagente limit-stretch:explorador")
nomes = [pedido("nm0", 0, 0, 60_000)]
for i, t in enumerate([regras_pt, en_ctx["regras"]] + regras_antigas):
    nomes.append(anexo("hook_additional_context", 1 + i, hookEvent="SessionStart", content=[t]))
for i, t in enumerate([negado_pt, motivo] + negados_antigos):
    nomes += resultado(f"nr{i}", "Read", "x")[:1] + [json.dumps({"type": "user", "message": {"content": [{
        "type": "tool_result", "tool_use_id": f"nr{i}", "is_error": True, "content": "PreToolUse:Read hook error: " + t}]}})]
nomes.append(pedido("nm1", 9, 60_000, 0))
s = raio_de("base-nomes", nomes)
confere("- 4 começo(s) de sessão com as regras" in s and "- 4 leitura(s) inteira(s) de arquivo grande segurada(s)" in s,
        "raio-x: reconhece as regras e o Read segurado com o nome novo e com o antigo (promocao-limite), em português e inglês")
s = raio_de("base-nomes-antigos", [pedido("na0", 0, 0, 60_000)] + [anexo("hook_additional_context", 1 + i, content=[t])
                                   for i, t in enumerate(regras_antigas)] + [pedido("na1", 9, 60_000, 0)])
confere("- 2 começo(s) de sessão com as regras" in s, "raio-x: uma conversa só com o nome antigo ainda conta as regras")
r = subprocess.run([sys.executable, str(SCRIPTS / "raio_x.py"), "--dias", "3"], capture_output=True, text=True, encoding="utf-8",
                   timeout=120, env=dict(os.environ, PROMOCAO_PROJETOS=str(falso2), **EN))
confere(r.returncode == 0 and "1 sessions, 6 requests" in r.stdout and "Requests per message you sent" in r.stdout
        and all(t in r.stdout for t in ("1 after a long pause", "1 after the usage limit reset", "1 from a model switch",
                                         "1 from compaction", "cache writes:", "output:")) and sem_pt(r.stdout),
        "em inglês: raio-x (pedidos, cache reescrito e por quê, peso de cada tipo de token)")
r = subprocess.run([sys.executable, str(SCRIPTS / "raio_x.py"), "--dias", "3"], capture_output=True, text=True, encoding="utf-8",
                   timeout=120, env=dict(os.environ, PROMOCAO_PROJETOS=str(TMP / "vazio"), **EN))
confere(r.returncode == 0 and "No conversations in the last 3 days." in r.stdout, "em inglês: raio-x sem conversas")
for md in [PLUGIN / "agents" / "explorador.md", PLUGIN / "agents" / "operario.md", PLUGIN / "agents" / "etapa.md",
           PLUGIN / "skills" / "render-mais" / "SKILL.md", PLUGIN / "skills" / "passar-a-limpo" / "SKILL.md"]:
    d = re.search(r"^description: (.+)$", md.read_text(encoding="utf-8"), re.M).group(1)
    confere(len(d) <= 1024 and re.search(r"\. (Cheap|Worker|Step|Saves|Makes) .* (Use|No MCP|Does not)", d),
            f"descrição bilíngue (português e depois inglês) em {md.parent.name}/{md.name}")
# Codex: a versão do plugin para o OpenAI Codex CLI (scripts/codex.py, hooks/codex.json, .codex-plugin/plugin.json,
# codex/skills e o marketplace em .agents/plugins). As entradas imitam as do teste real no Codex 0.160.1 (08/12/2026).
def codex(sub, entrada, env=None):
    """Como o hook(), com o subcomando do codex.py: (código, JSON da saída ou None, stderr)."""
    ambiente = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    r = subprocess.run([sys.executable, "-I", "-S", str(SCRIPTS / "codex.py"), sub],
                       input=json.dumps(entrada, ensure_ascii=False).encode("utf-8"),
                       capture_output=True, env=dict(ambiente, **(env or {})), timeout=30)
    saida = r.stdout.decode("utf-8").strip()
    return r.returncode, (json.loads(saida) if saida else None), r.stderr.decode("utf-8", errors="replace").strip()


CX = {"session_id": "019b0000-0000-7000-8000-codexteste", "transcript_path": None, "cwd": str(TMP),
      "hook_event_name": "SessionStart", "model": "gpt-6-luna", "permission_mode": "default"}
limpo_cx = lambda t: bool(t) and not re.search(r"advisor|Haiku|Sonnet|367|Claude|subagent|limit-stretch:", t)
ac = lambda o: (o or {}).get("hookSpecificOutput", {}).get("additionalContext", "")

# Codex, regras (SessionStart)
c, o, err = codex("regras", dict(CX, source="startup"))
regras_cx = ac(o)
confere(c == 0 and not err and o["hookSpecificOutput"]["hookEventName"] == "SessionStart"
        and regras_cx.startswith("O usuário instalou o plugin LimitStretch para o limite de uso do Codex")
        and all(t in regras_cx for t in ("rg (ou Select-String", "Get-Content", "/clear", "skill passar-a-limpo",
                                         ".codex/passagem.md", "desconto do cache", "Testes: primeiro"))
        and limpo_cx(regras_cx), "Codex: regras do Codex no começo da sessão, sem nada do Claude (advisor, Haiku, Sonnet, "
        "subagentes, 367 mil)")
c, o, err = codex("regras", dict(CX, source="startup"), EN)
confere(c == 0 and ac(o).startswith("The user installed the LimitStretch plugin so the Codex usage limit goes further")
        and "rg (or Select-String" in ac(o) and sem_pt(ac(o)) and limpo_cx(ac(o)), "Codex em inglês: regras")
projc = TMP / "projeto codex ação"
(projc / ".claude").mkdir(parents=True)
(projc / ".codex").mkdir()
pcx = projc / ".codex" / "passagem.md"
def regras_em(cwd, source="startup", env=None):
    return ac(codex("regras", dict(CX, source=source, cwd=cwd), env)[1])
(projc / ".claude" / "passagem.md").write_text("# Passagem do Claude\n", encoding="utf-8")
confere(regras_em(str(projc), "clear") == regras_cx, "Codex: sem .codex/passagem.md, só as regras (a passagem do Claude não conta)")
pcx.write_text("# Passagem\nPróximo passo: x\n", encoding="utf-8")
ctx = regras_em(str(projc), "clear")
confere(ctx.startswith(regras_cx) and "Passagem de trabalho" in ctx and str(pcx) in ctx and re.search(r"há \d+ min", ctx),
        "Codex: depois do /clear, aponta a passagem recente em .codex/passagem.md (caminho com acento)")
confere(all("Passagem de trabalho" in regras_em(str(projc), s) for s in ("startup", "resume", "fork")),
        "Codex: a passagem também vale na sessão nova, no resume e no fork")
confere(regras_em(str(projc), "compact") == regras_cx, "Codex: depois da compactação não aponta (o resumo já tem o estado)")
ctx = regras_em(str(projc), "clear", EN)
confere("Work handoff: an earlier session saved its state in" in ctx and str(pcx) in ctx and " min ago" in ctx,
        "Codex em inglês: aponta a passagem")
velho = time.time() - 30 * 3600
os.utime(pcx, (velho, velho))
confere("há 30 h" in regras_em(str(projc), "clear"), "Codex: passagem de 30 h ainda vale e diz a idade em horas")
velho = time.time() - 49 * 3600
os.utime(pcx, (velho, velho))
confere(regras_em(str(projc), "clear") == regras_cx, "Codex: passagem de 49 h é ignorada")
confere(regras_em("", "clear") == regras_cx and regras_em(str(TMP / "não existe"), "clear") == regras_cx
        and ac(codex("regras", {"source": "clear"})[1]) == regras_cx, "Codex: sem cwd ou com cwd que não existe, só as regras")

# Codex, aviso de contexto (UserPromptSubmit): pelo último token_count do rollout, em 40%, 60% e 80% da janela
roll = TMP / "rollout-2026-12-08T01-02-39-teste.jsonl"
def rollout(*ctxs, janela=258_400, depois=None):
    linhas = [{"timestamp": "2026-12-08T04:02:39.000Z", "type": "session_meta", "payload": {"id": "teste", "cwd": str(TMP)}}]
    for n in ctxs:
        uso = {"input_tokens": n, "cached_input_tokens": max(0, n - 500), "cache_write_input_tokens": 0,
               "output_tokens": 38, "reasoning_output_tokens": 0, "total_tokens": n + 38}
        info = dict({"total_token_usage": uso, "last_token_usage": uso}, **({"model_context_window": janela} if janela else {}))
        linhas += [{"type": "response_item", "payload": {"type": "message", "role": "assistant",
                                                         "content": [{"type": "output_text", "text": "ok"}]}},
                   {"timestamp": "2026-12-08T04:02:46.065Z", "type": "event_msg", "payload": {
                       "type": "token_count", "info": info, "rate_limits": {"limit_id": "codex", "primary": {"used_percent": 0.0}}}}]
    linhas += depois or [{"type": "event_msg", "payload": {"type": "task_complete"}}]
    roll.write_text("\n".join(json.dumps(x, separators=(",", ":")) for x in linhas) + "\n", encoding="utf-8")
def avisa(n, sid, env=None, **kw):
    rollout(n, **kw)
    return codex("aviso", dict(CX, session_id=f"codex-{sid}-{RODADA}", turn_id="t1", transcript_path=str(roll),
                               hook_event_name="UserPromptSubmit", prompt="oi"), env)[1]
sm = lambda o: (o or {}).get("systemMessage", "")
confere(avisa(100_000, "a") is None, "Codex: abaixo de 40% da janela (103 mil de 258 mil), sem aviso")
o = avisa(110_000, "a")
confere(o and o["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
        and sm(o).startswith("Contexto com 110 mil tokens (43% da janela de 258 mil): cada mensagem relê tudo isso")
        and "Assunto novo? /clear." in sm(o) and "A skill passar-a-limpo grava o estado" in sm(o)
        and "compactação automática" not in sm(o)
        and ac(o).startswith("O contexto desta sessão está em 110 mil tokens") and "vale sugerir /clear" in ac(o)
        and limpo_cx(sm(o) + ac(o)), "Codex: passa de 40%: avisa o usuário e o modelo")
confere(avisa(150_000, "a") is None, "Codex: mesma faixa, não repete")
o = avisa(160_000, "a")
confere(o and "160 mil tokens (62% da janela de 258 mil)" in sm(o) and "compactação automática" not in sm(o),
        "Codex: passa de 60%: avisa de novo")
o = avisa(210_000, "a")
confere(o and "210 mil tokens (81% da janela de 258 mil): perto da compactação automática" in sm(o)
        and "passar-a-limpo grava o estado agora" in sm(o) and "perto da compactação automática" in ac(o)
        and "passar a limpo (skill passar-a-limpo)" in ac(o) and limpo_cx(sm(o) + ac(o)),
        "Codex: passa de 80%: fala da compactação automática e manda passar a limpo agora")
confere(avisa(215_000, "a") is None, "Codex: faixa de 80% já avisada, não repete")
confere(avisa(50_000, "a") is None and avisa(110_000, "a") is not None, "Codex: compactou e cresceu de novo, volta a avisar")
confere("43% da janela de 258 mil" in sm(avisa(110_000, "b", janela=None))
        and "43% da janela de 258 mil" in sm(avisa(110_000, "b2", janela="lixo")),
        "Codex: token_count sem a janela (ou com janela estranha) usa a de 258 mil")
confere("47% da janela de 128 mil" in sm(avisa(60_000, "c", janela=128_000)), "Codex: as faixas seguem a janela do modelo")
o = avisa(110_000, "d", depois=[{"type": "event_msg", "payload": {"type": "token_count", "info": None, "rate_limits": {}}},
                                {"type": "response_item", "payload": {"type": "function_call_output", "output": "x" * 400_000}}])
confere(o and "110 mil" in sm(o), "Codex: pula o token_count sem info e o resultado grande no fim do rollout")
o = avisa(110_000, "en", EN)
confere(o and sm(o).startswith("Context at 110k tokens (43% of the 258k window): every message rereads all of it")
        and "The passar-a-limpo skill saves the state" in sm(o) and ac(o).startswith("This session's context is at 110k tokens")
        and sem_pt(sm(o) + ac(o)) and limpo_cx(sm(o) + ac(o)), "Codex em inglês: aviso de contexto")
o = avisa(210_000, "en", EN)
confere(o and "close to automatic compaction" in sm(o) and "passar-a-limpo skill saves the state now" in sm(o)
        and sem_pt(sm(o) + ac(o)), "Codex em inglês: aviso de compactação próxima")
roll.write_text("", encoding="utf-8")
confere(codex("aviso", dict(CX, session_id="codex-vazio", transcript_path=str(roll), hook_event_name="UserPromptSubmit"))[:2] == (0, None)
        and codex("aviso", dict(CX, session_id="codex-sem", transcript_path=None, hook_event_name="UserPromptSubmit"))[:2] == (0, None)
        and codex("aviso", dict(CX, session_id="codex-nao", transcript_path=str(TMP / "nao.jsonl")))[:2] == (0, None),
        "Codex: sem rollout ou sem token_count, nada")
roll.write_text('[1, 2]\n{"type":"event_msg","payload":"token_count"}\n{"type":"event_msg","payload":{"type":"token_count",'
                '"info":{"last_token_usage":{"input_tokens":"x"}}}}\n{"type":"event_msg","payload":{"type":"token_count",'
                '"info":{"last_token_usage":{"input_tokens":true}}}}\n{"type":"event_msg","payload":{"type":"token_count",'
                '"info":{"last_token_usage":[1]}}}\n', encoding="utf-8")
confere(codex("aviso", dict(CX, session_id="codex-estranho", transcript_path=str(roll), hook_event_name="UserPromptSubmit"))
        == (0, None, ""), "Codex: rollout com linhas estranhas, nada")

# Codex, no meio de um turno longo (PostToolUse): só a partir da 20ª chamada do turno, uma vez por faixa
def meio_cx(n, sid, turno="t1", env=None, **kw):
    rollout(n, **kw)
    entrada = dict(CX, session_id=f"codex-meio-{sid}-{RODADA}", transcript_path=str(roll), hook_event_name="PostToolUse",
                   tool_name="Bash", tool_input={"command": "ls"}, tool_use_id="call_1", tool_response="ok")
    if turno:
        entrada["turn_id"] = turno
    return codex("aviso", entrada, env)[1]
confere(all(meio_cx(110_000, "a") is None for _ in range(19)), "Codex no meio do turno: antes da 20ª chamada, não avisa")
o = meio_cx(110_000, "a")
confere(o and o["hookSpecificOutput"]["hookEventName"] == "PostToolUse"
        and sm(o).startswith("Contexto com 110 mil tokens (43% da janela de 258 mil) no meio de uma tarefa longa")
        and "20 chamadas de ferramenta neste turno" in ac(o) and "divida a tarefa" in ac(o) and "passar-a-limpo" in ac(o)
        and limpo_cx(sm(o) + ac(o)), "Codex no meio do turno: na 20ª chamada avisa e sugere dividir e passar a limpo")
confere(meio_cx(120_000, "a") is None, "Codex no meio do turno: mesma faixa, não repete")
confere(meio_cx(50_000, "a") is None and meio_cx(110_000, "a") is not None, "Codex no meio do turno: compactou, avisa de novo ao crescer")
o = meio_cx(210_000, "a")
confere(o and "no meio de uma tarefa longa, perto da compactação automática" in sm(o), "Codex no meio do turno: faixa de 80%")
confere(all(meio_cx(50_000, "b") is None for _ in range(25)) and all(meio_cx(110_000, "b", "t2") is None for _ in range(19))
        and meio_cx(110_000, "b", "t2") is not None, "Codex no meio do turno: turn_id novo recomeça a contagem")
confere(all(meio_cx(110_000, "c") is None for _ in range(19)) and meio_cx(110_000, "c") is not None
        and avisa(110_000, "meio-c") is not None and meio_cx(160_000, "c") is None,
        "Codex no meio do turno: não engole o aviso da próxima mensagem, e a mensagem nova zera a contagem")
confere(all(meio_cx(110_000, "d", None) is None for _ in range(19)) and meio_cx(110_000, "d", None) is not None
        and avisa(110_000, "meio-d") is not None and meio_cx(160_000, "d", None) is None,
        "Codex no meio do turno: sem turn_id no PostToolUse, a mensagem do usuário recomeça a contagem")
grande_fim = [{"type": "response_item", "payload": {"type": "function_call_output", "output": "x" * 400_000}}]
confere(all(meio_cx(110_000, "e", depois=grande_fim) is None for _ in range(19))
        and meio_cx(110_000, "e", depois=grande_fim) is not None, "Codex no meio do turno: resultado grande no fim, procura mais para trás")
for _ in range(20):
    o = meio_cx(110_000, "en", env=EN)
confere(o and sm(o).startswith("Context at 110k tokens (43% of the 258k window) in the middle of a long task")
        and "20 tool calls in this turn" in ac(o) and "split the task" in ac(o) and sem_pt(sm(o) + ac(o)) and limpo_cx(sm(o) + ac(o)),
        "Codex em inglês: aviso no meio do turno longo")

# Codex, saída de teste (PreToolUse do Bash): a mesma reescrita do encurtar_testes.py, só fora do Windows
BASH_CX = dict(CX, hook_event_name="PreToolUse", turn_id="t1", tool_name="Bash", tool_use_id="call_1")
def testes_cx(cmd, windows):  # a função do codex.py direto, para conferir os dois lados em qualquer sistema
    r = subprocess.run([sys.executable, "-I", "-S", "-c", "import json, sys; sys.path.insert(0, sys.argv[1]); import codex; "
                        "print(json.dumps(codex.testes(json.loads(sys.argv[2]), windows=sys.argv[3] == '1')))",
                        str(SCRIPTS), json.dumps(dict(BASH_CX, tool_input={"command": cmd})), "1" if windows else "0"],
                       capture_output=True, text=True, timeout=30)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else "erro"
iguais = []
for cmd in ("pytest -q", "py -3 -m pytest tests -q", "npm test", "go test ./...", "ls", "pytest | tee log.txt", "git status"):
    o_claude = hook("encurtar_testes.py", {"tool_name": "Bash", "tool_input": {"command": cmd}})[1]
    o_cx = testes_cx(cmd, False)
    iguais.append(o_cx is None if o_claude is None else (
        o_cx not in (None, "erro") and o_cx["hookSpecificOutput"]["hookEventName"] == "PreToolUse"
        and o_cx["hookSpecificOutput"]["permissionDecision"] == "allow"
        and o_cx["hookSpecificOutput"]["updatedInput"] == o_claude["hookSpecificOutput"]["updatedInput"]))
confere(all(iguais), "Codex fora do Windows: reescreve os mesmos comandos do encurtar_testes.py, do mesmo jeito (com allow)")
confere(testes_cx("pytest -q", True) is None, "Codex no Windows (PowerShell): não reescreve")
c, o, err = codex("testes", dict(BASH_CX, tool_input={"command": "pytest -q"}))
confere(c == 0 and not err and (o is None if os.name == "nt" else (
    o and o["hookSpecificOutput"]["permissionDecision"] == "allow"
    and o["hookSpecificOutput"]["updatedInput"]["command"] == "set -o pipefail; ( pytest -q ) 2>&1 | tail -n 150")),
        "Codex: pytest -q " + ("no Windows não imprime nada" if os.name == "nt" else "ganha o tail com pipefail"))
confere(codex("testes", dict(BASH_CX, tool_input={"command": "ls"}))[:2] == (0, None), "Codex: ls nunca é reescrito")

# Codex: entrada estranha não pode virar erro de hook na tela do usuário
def codex_bruto(sub, bruto):
    r = subprocess.run([sys.executable, "-I", "-S", str(SCRIPTS / "codex.py"), *sub], input=bruto, capture_output=True, timeout=30)
    saida = r.stdout.decode("utf-8", errors="replace").strip()
    if r.returncode != 0 or r.stderr.strip():
        return False
    if sub == ["regras"]:
        try:
            return json.loads(saida)["hookSpecificOutput"]["additionalContext"] == regras_cx
        except (ValueError, KeyError, TypeError):
            return False
    return not saida
estranhas_cx = estranhas + [b"\xff\xfe\x00", b'{"transcript_path": 5}', b'{"transcript_path": "\\u0000"}',
                            b'{"hook_event_name": "PostToolUse", "transcript_path": 5, "turn_id": 3}',
                            b'{"cwd": "\\u0000x", "source": "clear"}', b'{"cwd": "", "source": "resume"}',
                            b'{"session_id": {"a": 1}, "transcript_path": []}',
                            b'{"tool_input": {"command": "pytest", "run_in_background": true}}']
for sub in (["regras"], ["aviso"], ["testes"], ["outro"], []):
    ruins = [e for e in estranhas_cx if not codex_bruto(sub, e)]
    confere(not ruins, f"Codex: codex.py {' '.join(sub) or '(sem subcomando)'} aguenta entrada estranha"
            + (f" (falhou: {ruins[0][:40]!r})" if ruins else ""))

# Codex: manifestos, hooks, skill e marketplace
cpj = json.loads((PLUGIN / ".codex-plugin" / "plugin.json").read_text(encoding="utf-8"))
confere(cpj.get("name") == pj["name"] and cpj.get("version") == pj["version"] and cpj.get("description")
        and all(cpj.get(k) == pj.get(k) for k in ("author", "homepage", "repository", "license", "keywords"))
        and cpj.get("interface", {}).get("displayName") == "LimitStretch" and cpj["interface"].get("shortDescription")
        and cpj["interface"].get("category") == "Productivity",
        "Codex: .codex-plugin/plugin.json com o nome, a versão, o autor e as palavras-chave do plugin.json do Claude Code")
confere(cpj.get("hooks") == "./hooks/codex.json" and (PLUGIN / cpj["hooks"]).is_file() and cpj.get("skills") == "./codex/skills/"
        and (PLUGIN / cpj["skills"] / "passar-a-limpo" / "SKILL.md").is_file(),
        "Codex: o manifesto aponta hooks e skills próprios (o hooks/hooks.json e as skills do Claude Code ficam de fora)")
hcx = json.loads((PLUGIN / "hooks" / "codex.json").read_text(encoding="utf-8"))
hooks_cx = [(ev, m.get("matcher"), h) for ev, ms in hcx["hooks"].items() for m in ms for h in m["hooks"]]
def alvo(cmd):  # (script, subcomando) do comando de um hook do Codex
    m = re.fullmatch(r'(python3|py -3) -I -S "\$\{PLUGIN_ROOT\}/scripts/(\w+\.py)" (\w+)', cmd or "")
    return (m.group(2), m.group(3)) if m else ("", "")
confere(sorted(ev for ev, _, _ in hooks_cx) == ["PostToolUse", "PreToolUse", "SessionStart", "UserPromptSubmit"]
        and all(h.get("type") == "command" and h.get("command", "").startswith("python3 ")
                and h.get("commandWindows", "").startswith("py -3 ") and alvo(h["command"]) == alvo(h["commandWindows"])
                and (SCRIPTS / alvo(h["command"])[0]).is_file() and alvo(h["command"])[0] == "codex.py"
                and isinstance(h.get("timeout"), int) and 10 <= h["timeout"] <= 30 for _, _, h in hooks_cx),
        "Codex: hooks/codex.json com command (sh) e commandWindows (PowerShell) em todo hook, apontando para script que existe")
confere({ev: (mt, alvo(h["command"])[1]) for ev, mt, h in hooks_cx}
        == {"SessionStart": (None, "regras"), "UserPromptSubmit": (None, "aviso"), "PostToolUse": (None, "aviso"),
            "PreToolUse": ("Bash", "testes")}, "Codex: cada evento chama o subcomando certo (o PreToolUse só no Bash)")
confere(not any("codex" in c for c in comandos), "Claude Code: o hooks/hooks.json não chama nada do Codex")
# Os comandos do hooks/codex.json como o Codex roda (com o ${PLUGIN_ROOT} trocado pelo caminho): no Windows o
# commandWindows no PowerShell, no Mac e no Linux o command no sh. Saída e código iguais aos da chamada direta.
PS = shutil.which("powershell") or shutil.which("pwsh")
if (PS and shutil.which("py")) if os.name == "nt" else (SH and shutil.which("python3")):
    rollout(110_000)
    for n, (ev, _, h) in enumerate(hooks_cx):
        cmd = (h["commandWindows"] if os.name == "nt" else h["command"]).replace("${PLUGIN_ROOT}", str(PLUGIN))
        sub = alvo(h["command"])[1]
        entrada = dict(CX, hook_event_name=ev, source="startup", transcript_path=str(roll), turn_id="t1",
                       tool_name="Bash", tool_input={"command": "pytest -q"})
        direto = codex(sub, dict(entrada, session_id=f"codex-sh-direto-{n}-{RODADA}"))
        r = subprocess.run([PS, "-NoProfile", "-Command", cmd] if os.name == "nt" else [SH, "-c", cmd], capture_output=True,
                           input=json.dumps(dict(entrada, session_id=f"codex-sh-shell-{n}-{RODADA}")).encode("utf-8"),
                           timeout=60, env={k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")})
        saida = r.stdout.decode("utf-8", errors="replace").strip()
        confere(r.returncode == 0 and not r.stderr.strip() and direto[0] == 0 and (json.loads(saida) if saida else None) == direto[1]
                and (direto[1] is not None or ev in ("PostToolUse", "PreToolUse")),
                f"Codex: o hook {ev} pelo " + ("PowerShell" if os.name == "nt" else "sh") + " dá o mesmo que a chamada direta")
skc = (PLUGIN / "codex" / "skills" / "passar-a-limpo" / "SKILL.md").read_text(encoding="utf-8")
fm = re.match(r"^---\n(.*?)\n---\n", skc, re.S)
campos = dict(re.findall(r"^([\w-]+): (.*)$", fm.group(1), re.M)) if fm else {}
confere(set(campos) == {"name", "description"} and campos["name"] == "passar-a-limpo"
        and len(campos["description"]) <= 1024 and not re.search(r"[<>]", campos["description"])
        and re.search(r"\. Saves .* Use when", campos["description"]),
        "Codex: skill passar-a-limpo com frontmatter válido para o Codex (só name e description bilíngue, sem < >, até 1024)")
confere(".codex/passagem.md" in skc and "/clear" in skc and not re.search(r"Claude|CLAUDE_|\.claude/|subagent|advisor", skc),
        "Codex: a skill grava em .codex/passagem.md, sem nada do Claude")
mka = json.loads((RAIZ / ".agents" / "plugins" / "marketplace.json").read_text(encoding="utf-8"))
ent = (mka.get("plugins") or [{}])[0]
confere(mka.get("name") == "limit-stretch" and mka.get("interface", {}).get("displayName") == "LimitStretch"
        and len(mka["plugins"]) == 1 and ent.get("name") == cpj["name"]
        and ent.get("source") == {"source": "local", "path": "./plugins/limit-stretch"}
        and (RAIZ / ent["source"]["path"] / ".codex-plugin" / "plugin.json").is_file()
        and ent.get("policy") == {"installation": "AVAILABLE", "authentication": "ON_INSTALL"} and ent.get("category") == "Productivity",
        "Codex: marketplace em .agents/plugins com a fonte local do plugin, policy e categoria")

print("FALHAS:", falhas or "nenhuma")
sys.exit(1 if falhas else 0)
