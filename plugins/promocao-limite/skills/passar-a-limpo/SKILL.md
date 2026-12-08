---
name: passar-a-limpo
description: Grava o estado da tarefa num arquivo curto (.claude/passagem.md) para continuar depois de um /clear, em vez de pagar um /compact. Use quando o contexto passar de uns 300 mil tokens no meio de uma tarefa, quando o aviso de contexto do plugin aparecer, antes de uma pausa longa, ou quando o usuário pedir "passa a limpo", "prepara para o /clear" ou "salva onde paramos". Saves the task state to a short file to continue after a /clear instead of a /compact. Use when the context passes about 300k tokens mid-task, when the plugin's context warning appears, before a long break, or when the user says "write a handoff", "get ready for /clear" or "save where we left off".
---

# Passar a limpo

O `/compact` é um pedido grande: relê a conversa inteira para resumir. O `/clear` é de graça, mas apaga tudo. Esta
skill fica no meio: grava só o que a próxima sessão precisa, e o hook de começo de sessão do plugin manda ela ler.

## Passos
1. Escreva `.claude/passagem.md` na pasta do projeto, com **no máximo 40 linhas**:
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

   Se a gravação em `.claude/` for barrada (acontece numa sessão aberta por outra, que só compartilha a pasta), grave
   em `${CLAUDE_PLUGIN_DATA}/passagens/AAAA-MM-DD-HHMM.md` (data e hora no nome), com esta primeira linha a mais:
   ```
   Pasta: <caminho absoluto da pasta do projeto>
   ```
   O hook acha a passagem por essa linha. Não tente contornar a trava por outro caminho.
2. Se houver um registro de trabalho (`.claude/trabalho-sozinho.md`), ele vale mais: a passagem só aponta para ele.
3. Diga ao usuário, em uma linha: "Passagem gravada. Rode /clear e mande 'continua'."

## Na sessão nova
O hook põe no contexto o caminho da passagem mais recente da pasta, em `.claude/` ou na pasta de dados do plugin (se
ela tiver menos de 48 horas). Leia o arquivo, confira o estado
exato no código (ele pode ter mudado) e siga do próximo passo. Não releia o projeto inteiro.

O arquivo fica na pasta `.claude/` do projeto (não commite) ou, no caso acima, na pasta de dados do plugin, fora do
projeto.
