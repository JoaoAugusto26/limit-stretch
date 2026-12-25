# guarda_leitura.py - hook PreToolUse do Read: segura a leitura INTEIRA de um arquivo grande. Lido inteiro, ele fica
# no contexto e e relido em todo pedido dali para frente. Sugere Grep + Read com offset/limit, ou o subagente explorador.
# Se o Claude repetir o mesmo Read em ate 10 minutos, passa: as vezes o arquivo inteiro e mesmo necessario.
# Limites (variaveis de ambiente): PROMOCAO_LEITURA_MAX_LINHAS (padrao 1200) e PROMOCAO_LEITURA_MAX_KB (padrao 120).
import hashlib
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # o -I tira esta pasta do sys.path
from idioma import tr  # noqa: E402

# Caracteres por token, pela mesma medida do raio-x: em 21 dias (ate 25/12/2026), deu 2,22 nas 242 leituras de arquivo e
# 2,17 nos 1.468 resultados de todas as ferramentas. Com os 4 de antes, o aviso mostrava metade dos tokens.
CHARS_TOKEN = 2.2
LIBERADOS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".pdf", ".ipynb", ".svg"}


def numero(nome, padrao):
    """Inteiro da variavel de ambiente, ou o padrao se ela faltar ou nao for numero."""
    try:
        return int(os.environ.get(nome, padrao))
    except ValueError:
        return padrao


def principal():
    try:
        d = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace") or "{}")
    except ValueError:
        return 0
    if not isinstance(d, dict):
        return 0
    ti = d.get("tool_input")
    ti = ti if isinstance(ti, dict) else {}
    caminho = ti.get("file_path")
    if not caminho or not isinstance(caminho, str) or ti.get("limit") or ti.get("offset") or ti.get("pages"):
        return 0
    if os.path.splitext(caminho)[1].lower() in LIBERADOS:
        return 0
    try:
        tamanho = os.path.getsize(caminho)
    except OSError:
        return 0
    max_linhas, max_kb = numero("PROMOCAO_LEITURA_MAX_LINHAS", 1200), numero("PROMOCAO_LEITURA_MAX_KB", 120)
    if tamanho < 30_000:  # pequeno: nem conta as linhas
        return 0
    try:
        with open(caminho, "rb") as f:
            linhas = sum(bloco.count(b"\n") for bloco in iter(lambda: f.read(1 << 20), b""))
    except OSError:
        return 0
    if linhas <= max_linhas and tamanho <= max_kb * 1024:
        return 0
    marca = os.path.join(tempfile.gettempdir(), "promocao-limite-leitura-" + hashlib.sha1(
        f"{d.get('session_id')}|{os.path.abspath(caminho)}".encode()).hexdigest()[:16])
    if os.path.exists(marca) and time.time() - os.path.getmtime(marca) < 600:
        os.remove(marca)  # segunda tentativa: deixa ler inteiro
        return 0
    with open(marca, "w") as f:
        f.write(str(time.time()))
    tokens = int(tamanho / CHARS_TOKEN)
    motivo = tr(f"Arquivo grande ({linhas} linhas, {tamanho // 1024} KB, uns {tokens // 1000} mil tokens). Lido inteiro, "
                "ele fica no contexto e é relido em todo pedido daqui para frente. Ache o trecho com Grep e leia com "
                "offset/limit, ou peça ao subagente limit-stretch:explorador. Se precisar mesmo dele inteiro, repita "
                "este mesmo Read e ele passa.",
                f"Large file ({linhas} lines, {tamanho // 1024} KB, about {tokens // 1000}k tokens). Read whole, "
                "it stays in context and is reread on every request from here on. Find the section with Grep and "
                "read it with offset/limit, or ask the limit-stretch:explorador subagent. If you really need the "
                "whole file, repeat this same Read and it will go through.")
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": motivo}}))
    return 0


if __name__ == "__main__":
    sys.exit(principal())
