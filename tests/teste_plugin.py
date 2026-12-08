# Testa as pecas do promocao-limite: os hooks com entradas de exemplo, a linha de status, o raio-x, o instalador num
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
PLUGIN = RAIZ / "plugins" / "promocao-limite"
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
confere(mk["plugins"][0]["name"] == pj["name"] == "promocao-limite" and (RAIZ / mk["plugins"][0]["source"]).is_dir(),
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

# regras.py
c, o = hook("regras.py", {"hook_event_name": "SessionStart", "source": "startup"})
confere(c == 0 and "promocao-limite:explorador" in o["hookSpecificOutput"]["additionalContext"], "SessionStart devolve as regras")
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
        and "promocao-limite:etapa" in o["hookSpecificOutput"]["additionalContext"],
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
linhas5 = [pedido("v0", 0, 0, 60_000)] + resultado("ta", "Read", "x" * 40_000)           # 10 mil tokens, cedo
linhas5 += [pedido(f"v{i}", i, 70_000, 0) for i in range(1, 21)]                         # fica 20 pedidos
linhas5 += [fronteira(trigger="auto", preTokens=70_000)] + [pedido(f"w{i}", 30 + i, 50_000, 0) for i in range(5)]
linhas5 += resultado("tb", "Bash", "y" * 400_000) + [pedido("w5", 40, 150_000, 0)]         # 100 mil, tarde, 1 pedido
linhas5 += [pedido(f"z{i}", 41 + i, 40_000, 0) for i in range(4)]                         # caiu sem a marca: saiu
(falso5 / "D--v" / "s5.jsonl").write_text("\n".join(linhas5) + "\n", encoding="utf-8")
sub5 = [pedido("s0", 0, 0, 30_000)]
for i in range(20):
    sub5 += resultado(f"si{i}", "Read", [img])
(falso5 / "D--v" / "s5" / "subagents" / "a.jsonl").write_text("\n".join(sub5) + "\n", encoding="utf-8")
r = subprocess.run([sys.executable, str(SCRIPTS / "raio_x.py"), "--dias", "3"], capture_output=True, text=True, encoding="utf-8",
                   timeout=120, env=dict(sem_ajuste, PROMOCAO_PROJETOS=str(falso5)))
trouxe, pesou = r.stdout.partition("## Ferramentas que mais pesaram")[::2]
confere(r.returncode == 0 and 0 <= trouxe.find("- Bash: 100 mil") < trouxe.find("- Read: 10 mil") and 0 <= pesou.find("- Read:") < pesou.find("- Bash:"),
        "raio-x: permanência inverte a ordem (resultado pequeno que fica muito pesa mais que um grande no fim)")
confere("- Read: 200 mil tokens relidos (" in pesou and "- Bash: 100 mil tokens relidos (" in pesou,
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
confere("- Read: 40 mil tokens relidos (" in r.stdout and "| 76 mil tokens |" in r.stdout,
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
for i in range(50):  # 50 saídas de 200 tokens que ficam até o fim
    miudos += resultado(f"k{i}", "Bash", "z" * 800) + [pedido(f"kp{i}", 1 + i, 25_000, 0)]
s = raio_de("base7", miudos)
confere("50 chamadas com média de 200 tokens" in s and "Cada resultado já é pequeno" in s and "Trazer só o trecho" not in s,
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
regras_json = json.dumps({"hookSpecificOutput": {"additionalContext": "O usuário instalou o plugin promocao-limite para o limite"}})
negado = "PreToolUse:Read hook error: Arquivo grande (1300 linhas, 40 KB). Lido inteiro, ele fica no contexto e é relido"
s = raio_de("base13", [anexo("hook_success", None, content=regras_json, stdout=regras_json),  # antes do período
                       anexo("hook_success", 0, content="", stdout=regras_json, hookEvent="SessionStart"),
                       anexo("hook_additional_context", 0, hookEvent="SessionStart",  # o mesmo começo, segunda linha
                             content=["O usuário instalou o plugin promocao-limite para o limite"]),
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
confere(raio_x.resumo_mensagem("a" * 100).endswith("…") and len(raio_x.resumo_mensagem("a" * 100)) == 70
        and raio_x.resumo_mensagem("  vê\n o\tlog  ") == "vê o log", "raio-x: a mensagem vira uma linha curta")
linhas22 = [pedido("t0", 0, 0, 60_000), diga("trabalha sozinho até 70%")] + [pedido(f"t{i}", i, 200_000, 0) for i in range(1, 101)]
linhas22 += [diga("oi"), pedido("u1", 150, 200_000, 0)]
s = raio_de("base22", linhas22)
confere("1 mensagem(ns) viraram turnos de 100 ou mais pedidos e levaram 90% do custo, com contexto médio de 200 mil tokens" in s
        and "subagente" in s, "raio-x: turno longo que pesa vira recomendação (começar limpo e itens em subagentes)")
_m = re.search(r"promocao-limite:etapa.*Simulado nesses turnos, com um item a cada 40 pedidos: uns (\d+)% a menos", s)
confere(_m and 50 <= int(_m.group(1)) <= 90, "raio-x: o turno longo aponta o subagente etapa e mostra a economia simulada")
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
confere("## Plugins ligados sem uso nos 3 dias" in s and "- parado: uns 123 tokens por pedido (mais as ferramentas do servidor MCP dele)" in s
        and all(f"- {n}:" not in s for n in ("usado", "comhook", "digitado", "mcpusado", "desligado", "sumiu")),
        "raio-x: plugin parado aparece; usado por skill, comando ou MCP, com hooks, desligado ou sem pasta não")
confere("Plugins ligados e sem uso nos 3 dias (parado) põem uns 123 tokens em cada pedido" in s and "mais as ferramentas MCP" in s,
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
confere(s["extraKnownMarketplaces"]["promocao-limite"]["source"] == {"source": "directory", "path": str(RAIZ)}
        and s["enabledPlugins"] == {"outro@loja": True, "promocao-limite@promocao-limite": True}
        and "statusline.py" in s["statusLine"]["command"] and s["hooks"] == {"Stop": []}, "instala sem estragar o resto")
confere(len(list(TMP.glob("settings.json.antes-promocao-*"))) == 1, "guarda cópia antes de mexer")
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
confere(r.returncode == 0 and json.loads(cfg.read_text(encoding="utf-8")).get("enabledPlugins", {}).get("promocao-limite@promocao-limite") is True,
        "instala num settings.json com BOM")
for ruim in ("[]", '{"env": ["x"]}', '{"statusLine": "py x.py"}', "{quebrado"):
    cfg.write_text(ruim, encoding="utf-8")
    copias = len(list(TMP.glob("settings.json.antes-promocao-*")))
    r1, r2 = inst(entrada="s\ns\n"), inst("--remover")
    confere(r1.returncode != 0 and r2.returncode != 0 and "nada foi alterado" in r1.stderr and "Traceback" not in r1.stderr + r2.stderr
            and cfg.read_text(encoding="utf-8") == ruim and len(list(TMP.glob("settings.json.antes-promocao-*"))) == copias,
            f"settings.json estranho ({ruim[:20]}): avisa sem traceback e não grava nada")
cfg.write_text(json.dumps({"env": None, "hooks": {}}), encoding="utf-8")
r = inst("--remover")
confere(r.returncode == 0 and "não estava instalado" in r.stdout, "remover sem nada instalado (e env nulo) não muda nada")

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
    confere(g("log", "--format=%s").stdout.split("\n")[:3] == ["promocao-limite: liga o plugin",
            "settings.json: estado antes do instalador do promocao-limite", "inicial"]
            and not g("status", "--porcelain").stdout.strip() and not list(rep.glob("settings.json.antes-promocao-*"))
            and "Commit no git" in r.stdout, "settings.json no git: commit antes e depois, e nenhuma cópia")
    ig("--remover")
    confere(g("log", "-1", "--format=%s").stdout.strip() == "promocao-limite: desliga o plugin"
            and json.loads(cg.read_text(encoding="utf-8")) == {"hooks": {}, "outra": 1}
            and not list(rep.glob("settings.json.antes-promocao-*")), "remover também commita, sem cópia")
    # Commit que falha (outro git segurando o índice; sem nome e e-mail dá no mesmo): o instalador volta para a cópia
    (rep / ".git" / "index.lock").write_text("", encoding="utf-8")
    cg.write_text(json.dumps({"hooks": {}, "terceira": 1}), encoding="utf-8")
    r = ig()
    (rep / ".git" / "index.lock").unlink()
    confere(len(list(rep.glob("settings.json.antes-promocao-*"))) == 1 and "Cópia do anterior" in r.stdout
            and "promocao-limite@promocao-limite" in cg.read_text(encoding="utf-8"), "commit que falha: cai na cópia e instala igual")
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
confere(c == 0 and ctx.startswith("The user installed the promocao-limite plugin") and "promocao-limite:explorador" in ctx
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
        and "promocao-limite:etapa subagent" in o["hookSpecificOutput"]["additionalContext"], "em inglês: aviso no meio do turno longo")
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
    confere(ge("log", "--format=%s").stdout.split("\n")[:2] == ["promocao-limite: turn the plugin on",
            "settings.json: state before the promocao-limite installer"] and "Commit in git at" in r.stdout,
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
print("FALHAS:", falhas or "nenhuma")
sys.exit(1 if falhas else 0)
