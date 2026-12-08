---
name: passar-a-limpo
description: Grava o estado da tarefa num arquivo curto (.codex/passagem.md) para continuar depois de um /clear com o contexto pequeno, em vez de esperar a compactação automática. Use quando o aviso de contexto do plugin aparecer, no meio de uma tarefa longa, antes de uma pausa longa, ou quando o usuário pedir "passa a limpo", "prepara para o /clear" ou "salva onde paramos". Saves the task state to a short file (.codex/passagem.md) to continue after a /clear with a small context, instead of waiting for automatic compaction. Use when the plugin's context warning appears, in the middle of a long task, before a long break, or when the user says "write a handoff", "get ready for /clear" or "save where we left off".
---

# Passar a limpo

Cada pedido ao modelo relê a conversa inteira, e a compactação automática resume tudo perdendo detalhe. O `/clear`
recomeça com o contexto pequeno, mas apaga tudo. Esta skill fica no meio: grava só o que a próxima sessão precisa, e o
hook de começo de sessão do plugin manda ela ler.

## Passos
1. Escreva `.codex/passagem.md` na pasta do projeto, com **no máximo 40 linhas**:
   ```
   # Passagem (data e hora)
   Pedido: <o pedido do usuário, com as palavras dele>
   Feito: <itens prontos, com o teste que conferiu>
   Estado exato: <o arquivo e a função em que parou; o que está pela metade>
   Próximo passo: <a primeira ação da próxima sessão, concreta>
   Arquivos que importam: <caminhos, com a linha se ajudar>
   Decisões tomadas: <o que foi escolhido e por quê, para não rediscutir>
   Não tocar: <regras do projeto e o que o usuário proibiu>
   ```
   Nada de colar código ou saída de comando: aponte o arquivo e a linha.
2. Diga ao usuário, em uma linha: "Passagem gravada. Rode /clear e mande 'continua'."

## Na sessão nova
Depois do `/clear`, o hook põe no contexto o caminho da passagem da pasta (se ela tiver menos de 48 horas). Leia o
arquivo, confira o estado exato no código (ele pode ter mudado) e siga do próximo passo. Não releia o projeto inteiro.

O arquivo fica na pasta `.codex/` do projeto: não commite.
