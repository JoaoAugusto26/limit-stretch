# promocao-limite

[![testes](https://github.com/JoaoAugusto26/promocao-limite/actions/workflows/testes.yml/badge.svg)](https://github.com/JoaoAugusto26/promocao-limite/actions/workflows/testes.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)

[English](README.md) | **Português**

Um plugin do Claude Code que faz o seu limite de uso render mais **sem baixar o modelo nem o nível de esforço**. Ele
corta o que gasta o limite sem melhorar a resposta: contexto inchado, saídas enormes de ferramentas, idas e voltas
desnecessárias e leitura cara feita pelo modelo caro.

![O aviso de contexto, a guarda de leitura e a linha de status do promocao-limite no Claude Code](docs/demo.pt-BR.svg)

> Medições completas e detalhes: [LEIAME.md](LEIAME.md).
> Também funciona no Codex CLI, da OpenAI, com menos recursos: veja [Codex](#codex).
> Projeto independente. Sem vínculo com a Anthropic nem com a OpenAI, nem endosso delas.

## O que ele faz e o que não faz

- **Não aumenta o limite do plano.** Nada consegue isso, e burlar o limite (com várias contas, por exemplo) viola os
  termos de uso.
- **Diminui o custo de cada tarefa.** No Claude Code, cada pedido reenvia a conversa inteira (lida do cache, mais
  barata, mas ainda contada). O que mais pesa raramente é o nível de esforço: é um contexto grande relido muitas vezes.

## Resultados (no uso do autor)

Medidos com o próprio `raio_x.py` do plugin nas transcrições que o Claude Code salva no computador. Os custos são
estimados pelos preços da API, a melhor referência disponível, já que a conta do limite do plano não é pública.

| | Antes | Depois |
|---|---|---|
| Contexto médio por pedido (14 dias, em volta da ativação da compactação antecipada) | 440 mil tokens | 249 mil tokens (−43%) |
| Contexto médio por pedido (uma semana contra a anterior) | 551 mil tokens | 261 mil tokens (−53%) |
| Custo estimado por mensagem do usuário (uma semana contra a anterior) | | −72% |
| Pedidos por mensagem do usuário (uma semana contra a anterior) | 39 | 22 |

Esses números são de antes da versão 2.1.334 do Claude Code, quando o padrão compactava perto de 967 mil tokens e o
instalador do plugin punha a compactação perto de 392 mil. Da 2.1.334 em diante, o próprio Claude Code compacta perto
de 367 mil por padrão nos modelos de 1 milhão.

## O que tem dentro

| Parte | O que faz |
|---|---|
| Regras da sessão (hook `SessionStart`) | Umas 300 palavras de preferências de economia: juntar chamadas de ferramenta independentes, ler só o necessário, delegar buscas amplas, não invalidar o cache, sugerir `/clear` quando o assunto muda. Voltam depois de `/clear` e `/compact`. |
| Subagente `explorador` (Haiku) | Faz as buscas e leituras pesadas e devolve só um resumo, então a leitura nunca entra no contexto do modelo principal. |
| Subagente `operario` (Sonnet) | Executa tarefas mecânicas já decididas (renomear em lote, arquivos repetitivos). |
| Subagente `etapa` (mesmo modelo) | Faz um item independente de uma tarefa longa com o contexto pequeno (uns 10 mil tokens no começo, contra uns 49 mil do general-purpose) e devolve só um resumo. |
| Trava de leitura (`PreToolUse` no `Read`) | Segura uma vez a leitura inteira de um arquivo com mais de 1.200 linhas ou 120 KB e sugere Grep com offset/limit. Repetir o mesmo Read deixa passar. |
| Saída de teste mais curta (`PreToolUse` no `Bash`) | Uma rodada de testes (pytest, npm test, mvn test, gradle, go, cargo, dotnet) devolve só as últimas 150 linhas; o código de saída continua o dos testes. Só mexe em comandos simples. |
| Screenshots em meia escala (navegador do app) | Um screenshot pedido sem escala sai em 0,5: mais ou menos um quarto dos tokens, e cada pedido seguinte relê a imagem. Zoom e escalas explícitas ficam como estão. |
| Avisos de contexto (`UserPromptSubmit` e `PostToolUse`) | Também avisa no meio de um turno longo (a partir da 20ª chamada de ferramenta), uma vez por faixa, sugerindo mandar o que for independente para subagentes. Avisa uma vez por faixa (150 mil tokens, e também 300 e 500 mil numa janela de compactação de 1 milhão) e, perto da compactação automática (80% do ponto onde o Claude Code compacta sozinho: uns 293 mil no padrão), sugere gravar o estado e dar `/clear` em vez de esperar o resumo automático, que perde detalhe. Também avisa do **cache frio**: voltar a uma conversa grande depois de mais de 1 hora reescreve o cache inteiro a 2× o preço da entrada. |
| Ponto da compactação (`compactacao.py`) | Da versão 2.1.334 em diante, o Claude Code compacta sozinho perto de 400 mil tokens nos modelos de 1 milhão (em uns 367 mil). O plugin calcula onde a sua sessão compacta (`CLAUDE_CODE_AUTO_COMPACT_WINDOW`, `/autocompact` e `autoCompactWindow`, `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE`, a versão do Claude Code) para os avisos, a linha de status e o raio-x. Versões antigas do instalador punham `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=40`, que compactava perto de 392 mil quando o padrão era perto de 967 mil; da 2.1.334 em diante ele atrasa a compactação, e o instalador agora oferece tirar. |
| Passagem (skill `passar-a-limpo` + hook de sessão) | Grava o estado da tarefa em `.claude/passagem.md` (até 40 linhas); depois do `/clear`, a sessão nova é avisada para ler. Troca o `/compact`, que é caro, pelo `/clear`, que é de graça. Numa sessão que só compartilha a pasta, a nota vai para a pasta de dados do plugin (`CLAUDE_PLUGIN_DATA`). |
| Linha de status | Modelo e esforço, uso de 5 horas e da semana (com a hora em que zera), tamanho do contexto ao lado do ponto de compactação automática ("contexto 120/367 mil") e se o cache está quente. |
| Skill `render-mais` e `raio_x.py` | Um raio-x do uso nas suas próprias transcrições: custo por tipo de token, cache reescrito inteiro e por quê, compactações, quanto cada ferramenta pesou enquanto ficou no contexto, imagens, custo do advisor, buscas longas na conversa principal, uma simulação de compactar antes, o que o próprio plugin fez, as mensagens suas que mais custaram, os plugins ligados que ficaram sem uso e, com `--comparar`, uma comparação lado a lado com o período anterior. Termina com recomendações calculadas a partir desses números. |

## Requisitos

- Claude Code.
- Python 3.9 ou mais novo (testado no 3.12 e no 3.14). Os scripts só usam a biblioteca padrão.
- Windows: o lançador `py` (vem com o Python do python.org) e o Git Bash (vem com o Git for Windows), que é onde o
  Claude Code roda os hooks.
- Mac e Linux: o `python3` no `PATH`. Os hooks usam o `py` quando ele existe e, se não, o `python3`.

## Instalar

### Pelo GitHub

No Claude Code:

```
/plugin marketplace add JoaoAugusto26/promocao-limite
/plugin install promocao-limite@promocao-limite
```

Ou no terminal:

```
claude plugin marketplace add JoaoAugusto26/promocao-limite
claude plugin install promocao-limite@promocao-limite
```

Vale a partir da próxima sessão (ou depois de `/reload-plugins`). Esse caminho não põe a linha de status: veja
[Linha de status](#linha-de-status), abaixo.

Para atualizar (em marketplace de terceiros, a atualização automática vem desligada):

```
claude plugin marketplace update promocao-limite
claude plugin update promocao-limite@promocao-limite
```

Para desinstalar:

```
claude plugin uninstall promocao-limite@promocao-limite
claude plugin marketplace remove promocao-limite
```

### Por um clone, com o instalador

Clone o repositório e, dentro da pasta dele (no Mac e no Linux, use `python3` no lugar de `py -3`, aqui e nos
comandos abaixo):

```
py -3 instalar.py
```

O instalador registra a pasta como marketplace de plugins em `~/.claude/settings.json`, ativa o plugin,
oferece a linha de status (e tirar o antigo `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=40`, se uma versão anterior o pôs) e
guarda o `settings.json` de antes: com um commit antes e outro depois, se a sua pasta `~/.claude` for um repositório git
que acompanha o arquivo, ou numa cópia com a data ao lado dele. Vale a partir da próxima
sessão (ou depois de `/reload-plugins`). O plugin roda do próprio clone, então um `git pull` o atualiza. Para
desfazer: `py -3 instalar.py --remover`.

Use um caminho ou o outro: os dois registram um marketplace chamado `promocao-limite`.

### Linha de status

O instalador oferece. Pelo caminho do GitHub, ponha você mesmo no `~/.claude/settings.json`, apontando para o
`statusline.py` de um clone deste repositório (no Windows, `py -3` no lugar de `python3`):

```json
"statusLine": {
  "type": "command",
  "command": "python3 -I -S \"/caminho/para/promocao-limite/plugins/promocao-limite/scripts/statusline.py\""
}
```

## Raio-x do uso

```
py -3 plugins/promocao-limite/scripts/raio_x.py --dias 7 --comparar
```

Ou pergunte ao Claude "por que meu limite acaba tão rápido?": a skill `render-mais` roda o raio-x e resume.

## Codex

O mesmo plugin também instala no Codex CLI, da OpenAI (testado com o Codex 0.160.1 no Windows). Lá ele faz menos,
porque o Codex não oferece tudo o que o Claude Code oferece:

- **Regras da sessão** escritas para o Codex: comandos independentes juntos, arquivo grande em trechos, `/clear` para
  assunto novo.
- **Aviso de contexto** em 40%, 60% e 80% da janela do modelo, também no meio de um turno longo, pela contagem de
  tokens que o Codex grava.
- **Saída de testes encurtada** no Mac e no Linux. No Windows, o Codex roda os comandos no PowerShell, e ela fica
  desligada.
- **A skill passar-a-limpo**, que grava a passagem em `.codex/passagem.md`; depois do `/clear`, a sessão nova é
  avisada dela.

Fica de fora no Codex: a linha de status, a guarda de leitura (o Codex não tem ferramenta de ler arquivo), o hook do
screenshot do navegador, o raio-x e os subagentes.

```bash
codex plugin marketplace add JoaoAugusto26/promocao-limite
codex plugin add promocao-limite@promocao-limite
```

Depois abra o `codex`, digite `/hooks` e aprove os hooks do plugin: o Codex não roda hooks de plugin sem essa
aprovação. Precisa do Python 3.9 ou mais novo (`py` no Windows, `python3` no Mac e no Linux).

## Ajustes

| Variável de ambiente | Padrão | O que muda |
|---|---|---|
| `PROMOCAO_LEITURA_MAX_LINHAS` | 1200 | Linhas acima das quais a leitura do arquivo inteiro é segurada |
| `PROMOCAO_LEITURA_MAX_KB` | 120 | O mesmo, em KB |
| `PROMOCAO_TESTES_LINHAS` | 150 | Linhas que ficam da saída dos testes |
| `PROMOCAO_SCREENSHOT_ESCALA` | 0.5 | Escala do screenshot do navegador do app (1 desliga) |
| `PROMOCAO_CACHE_MIN` | 60 | Minutos depois dos quais vale o aviso de cache frio |
| `PROMOCAO_IDIOMA` | língua do sistema | Língua das mensagens do plugin: `pt` ou `en` (inglês) |

## Testes

```
py -3 tests/teste_plugin.py
```

São mais de 200 verificações: os manifestos, cada hook com entrada de exemplo e com entrada malformada (nenhum hook pode
mostrar erro), cada hook rodando pelo shell com o `py` e só com o `python3` (como no Mac e no Linux), a linha de
status, o raio-x em transcrições reais e sintéticas, o instalador num `settings.json` de
teste e os textos em português e em inglês.

A bateria também roda no GitHub Actions, num Linux, num Mac e num Windows (e no Python 3.9 no Linux), a cada envio
e pull request: [`.github/workflows/testes.yml`](.github/workflows/testes.yml).

## Contribuir

Issues e pull requests são bem-vindos. Rode a bateria de testes antes de abrir um pull request: ela tem de terminar
com `FALHAS: nenhuma`. A cada versão, suba o `version` do `plugin.json` e escreva a entrada no
[CHANGELOG.md](CHANGELOG.md): o Claude Code só entrega a atualização quando a versão muda.

## Licença

MIT: pode usar, copiar, modificar e distribuir à vontade, desde que o aviso de copyright vá junto. Veja o
[LICENSE](LICENSE).

## Autor

João Augusto.
