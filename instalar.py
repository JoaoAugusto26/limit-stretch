"""
instalar.py - Liga o plugin promocao-limite no Claude Code deste PC, sem precisar do comando `claude`.

Uso, dentro da pasta do repositório (no Mac e no Linux, python3 no lugar de py -3):
  py -3 instalar.py               registra esta pasta como loja de plugins, liga o plugin e oferece a linha de status
  py -3 instalar.py --remover     desfaz tudo o que o instalador pôs (a linha de status só se for a dele)

O que muda: o ~/.claude/settings.json (no Windows, %USERPROFILE%\\.claude\\settings.json) ganha a loja "promocao-limite" em extraKnownMarketplaces (fonte
"directory" apontando para esta pasta), o "promocao-limite@promocao-limite": true em enabledPlugins e, se você
aceitar, o statusLine. Antes de mexer, guarda o estado anterior: se o settings.json estiver num repositório git que
já acompanha o arquivo, com um commit antes e outro depois; senão, numa cópia settings.json.antes-promocao-<data>.
Vale a partir da próxima sessão (ou de /reload-plugins).
Opção de teste: --settings ARQUIVO (no lugar do settings.json de verdade).
"""
import argparse
import datetime
import json
import shutil
import subprocess
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
NOME = "promocao-limite"
ID = f"{NOME}@{NOME}"
# A linha de status roda no shell do Claude Code. No Windows, o py acha o Python instalado (o python3 de la costuma ser
# o atalho que abre a Microsoft Store); no Mac e no Linux, o py quase nunca existe e o Python e o python3.
LINHA = (AQUI / "plugins" / NOME / "scripts" / "statusline.py").as_posix()
FORMAS = {f'{py} -I -S "{LINHA}"' for py in ("py -3", "python3")}  # as duas que este instalador pode ter posto
STATUS = f'{"py -3" if shutil.which("py") else "python3"} -I -S "{LINHA}"'


# Versões antigas deste instalador ofereciam CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=40 (compactar perto de 392 mil, quando o
# padrão era perto de 967 mil). Da versão 2.1.334 do Claude Code em diante, o padrão compacta perto de 367 mil, e o
# ajuste volta a janela para 1 milhão: agora ele atrasa. O instalador oferece tirar, e o --remover tira.
COMPACTAR = "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"
COMPACTAR_PCT = 40


def pergunta(texto, padrao=True):
    try:
        r = input(texto + (" [S/n] " if padrao else " [s/N] ")).strip().lower()
    except EOFError:
        r = ""
    return padrao if not r else r.startswith("s")


def ler(caminho):
    if not caminho.exists():
        return {}
    try:
        s = json.loads(caminho.read_text(encoding="utf-8-sig"))  # -sig: aceita o BOM que o PowerShell 5.1 grava
    except ValueError:
        sys.exit(f"{caminho} não é um JSON válido. Conserte o arquivo antes (nada foi alterado).")
    if not isinstance(s, dict):
        sys.exit(f"{caminho} não é um objeto JSON (entre chaves). Conserte o arquivo antes (nada foi alterado).")
    for chave in ("extraKnownMarketplaces", "enabledPlugins", "env", "statusLine"):
        if chave in s and s[chave] is None:
            s.pop(chave)  # nulo conta como ausente
        elif chave in s and not isinstance(s[chave], dict):
            sys.exit(f'Em {caminho}, "{chave}" não é um objeto. Conserte o arquivo antes (nada foi alterado).')
    return s


def git_do_settings(caminho):
    """O git, se o settings.json estiver num repositório git que já acompanha o arquivo; senão None. Quem guarda a
    pasta do Claude Code no git ganha commits no lugar da cópia settings.json.antes-promocao-<data>."""
    git = shutil.which("git")
    if not git or not caminho.exists():
        return None
    try:
        r = subprocess.run([git, "-C", str(caminho.parent), "ls-files", "--error-unmatch", "--", caminho.name],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return git if r.returncode == 0 else None


def commit(git, caminho, mensagem):
    """Commita só o settings.json, se ele mudou. Devolve o hash curto, "" se não havia o que commitar e None se o git
    falhou (sem nome e e-mail configurados, no meio de um merge...)."""
    base = [git, "-C", str(caminho.parent)]
    rodar = lambda *a: subprocess.run(base + list(a), capture_output=True, text=True, encoding="utf-8",
                                      errors="replace", timeout=60)
    try:
        mudou = rodar("status", "--porcelain", "--", caminho.name)
        if mudou.returncode != 0:
            return None
        if not mudou.stdout.strip():
            return ""
        if rodar("commit", "-q", "-m", mensagem, "--", caminho.name).returncode != 0:
            return None
        return rodar("rev-parse", "--short", "HEAD").stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def gravar(caminho, dados, motivo):
    git = git_do_settings(caminho)
    if git and commit(git, caminho, "settings.json: estado antes do instalador do promocao-limite") is None:
        git = None  # o git falhou: o estado anterior vai para a cópia, como sem git
    if caminho.exists() and not git:
        copia = caminho.with_name(f"{caminho.name}.antes-promocao-{datetime.datetime.now():%Y%m%d-%H%M%S}")
        shutil.copy2(caminho, copia)
        print(f"Cópia do anterior: {copia}")
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.with_suffix(".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(caminho)
    if git:
        h = commit(git, caminho, f"promocao-limite: {motivo}")
        if h:
            print(f"Commit no git de {caminho.parent}: {h} (o estado anterior fica no histórico).")
        else:
            print(f"Aviso: o commit no git de {caminho.parent} falhou. O settings.json mudou; o estado anterior está no "
                  "último commit.")


def instalar(caminho):
    s = ler(caminho)
    antes = json.dumps(s, sort_keys=True)
    s.setdefault("extraKnownMarketplaces", {})[NOME] = {"source": {"source": "directory", "path": str(AQUI)}}
    s.setdefault("enabledPlugins", {})[ID] = True
    atual = (s.get("statusLine") or {}).get("command")
    if atual in FORMAS:
        print("A linha de status do plugin já está ligada.")
    elif atual:
        if pergunta(f"Você já tem uma linha de status ({atual[:60]}...). Trocar pela do plugin?", False):
            s["statusLine"] = {"type": "command", "command": STATUS}
    elif pergunta("Ligar a linha de status (uso de 5 h e da semana, contexto e cache)?"):
        s["statusLine"] = {"type": "command", "command": STATUS}
    if (s.get("env") or {}).get(COMPACTAR) == str(COMPACTAR_PCT) and pergunta(
            f"O {COMPACTAR}={COMPACTAR_PCT}, que versões antigas deste instalador punham, agora atrasa a compactação: da "
            "versão 2.1.334 em diante, o Claude Code compacta perto de 367 mil tokens sozinho, e o ajuste volta a janela "
            "para 1 milhão (compacta perto de 392 mil). Tirar o ajuste?"):
        s["env"].pop(COMPACTAR)
        if not s["env"]:
            s.pop("env")
    if json.dumps(s, sort_keys=True) == antes:
        print("Já estava instalado. Nada mudou.")
        return 0
    gravar(caminho, s, "liga o plugin")
    print(f"Pronto: o plugin {ID} está ligado. Vale a partir da próxima sessão (ou rode /reload-plugins).")
    return 0


def remover(caminho):
    s = ler(caminho)
    antes = json.dumps(s, sort_keys=True)
    (s.get("extraKnownMarketplaces") or {}).pop(NOME, None)
    (s.get("enabledPlugins") or {}).pop(ID, None)
    if (s.get("statusLine") or {}).get("command") in FORMAS:
        s.pop("statusLine")
    if (s.get("env") or {}).get(COMPACTAR) == str(COMPACTAR_PCT):  # só o valor que este instalador pôs
        s["env"].pop(COMPACTAR)
    for chave in ("extraKnownMarketplaces", "enabledPlugins", "env"):
        if chave in s and not s[chave]:
            s.pop(chave)
    if json.dumps(s, sort_keys=True) == antes:
        print("O plugin não estava instalado. Nada mudou.")
        return 0
    gravar(caminho, s, "desliga o plugin")
    print("Removido. Vale a partir da próxima sessão.")
    return 0


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")  # o aviso do sys.exit tambem (pipe no Windows e cp1252)
    except AttributeError:
        pass
    p = argparse.ArgumentParser(description="Liga ou desliga o plugin promocao-limite.")
    p.add_argument("--remover", action="store_true")
    p.add_argument("--settings", help="settings.json a usar (padrão: ~/.claude/settings.json)")
    a = p.parse_args()
    caminho = Path(a.settings) if a.settings else Path.home() / ".claude" / "settings.json"
    if not (AQUI / ".claude-plugin" / "marketplace.json").exists():
        sys.exit("Rode o instalar.py de dentro da pasta do repositório promocao-limite.")
    return remover(caminho) if a.remover else instalar(caminho)


if __name__ == "__main__":
    sys.exit(main())
