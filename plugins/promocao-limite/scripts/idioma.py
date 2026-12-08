"""
idioma.py - Escolhe a língua das mensagens do plugin: português ou inglês.

Ordem: a variável PROMOCAO_IDIOMA (pt ou en); as variáveis de locale LC_ALL, LC_MESSAGES e LANG; no Windows, a
língua da interface (o Git Bash, onde o Claude Code roda os hooks, costuma deixar o LANG vazio); por fim o locale do
Python. Português (pt*, Portuguese*) dá "pt"; qualquer outra língua dá "en".

Uso nos scripts:  from idioma import tr  ...  tr("texto em português", "text in English")
"""
import functools
import locale
import os
import sys


def _de(valor):
    """'pt' ou 'en' para um nome de locale (pt_BR.UTF-8, Portuguese_Brazil, en-US...); None se não diz nada."""
    v = (valor or "").strip().lower()
    if not v or v in ("c", "posix") or v.startswith(("c.", "posix.")):
        return None
    return "pt" if v.startswith(("pt", "portuguese", "português", "portugues")) else "en"


def _windows():
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        lang = ctypes.windll.kernel32.GetUserDefaultUILanguage()
    except (AttributeError, OSError, ImportError):
        return None
    return "pt" if lang & 0x3FF == 0x16 else "en"  # 0x16: língua primária portuguesa (0x416 pt-BR, 0x816 pt-PT)


@functools.lru_cache(maxsize=None)
def idioma():
    escolhido = os.environ.get("PROMOCAO_IDIOMA", "").strip().lower()
    if escolhido in ("pt", "en"):
        return escolhido
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        achado = _de(os.environ.get(var))
        if achado:
            return achado
    achado = _windows()
    if achado:
        return achado
    try:
        achado = _de(locale.getlocale()[0])
    except (ValueError, TypeError):
        achado = None
    return achado or "en"


def tr(pt, en):
    """O texto na língua escolhida."""
    return pt if idioma() == "pt" else en
