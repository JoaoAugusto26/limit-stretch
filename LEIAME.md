# LimitStretch

Antes se chamava promocao-limite.

Um plugin do Claude Code que faz o limite de uso render mais **sem baixar o modelo nem o esforço**.

![O aviso de contexto, a guarda de leitura e a linha de status do LimitStretch no Claude Code](docs/demo.pt-BR.svg)

> Resumo: [README.pt-BR.md](README.pt-BR.md). In English: [README.md](README.md).

## O que ele faz e o que não faz

- **Não aumenta o limite do plano.** Nada consegue isso, e burlar o limite (com várias contas, por exemplo) viola os
  termos de uso.
- **Diminui o gasto de cada tarefa.** Ele corta o que consome o limite sem melhorar a resposta.

## Para onde vai o seu limite hoje

No uso do autor, o raio-x de uma semana (28/11 a 04/12/2026, contando só os pedidos do período) mostrou:

| | |
|---|---|
| Pedidos ao modelo | 2.296, em 7 sessões; **cerca de 24 pedidos para cada mensagem digitada** |
| Contexto relido | **616 milhões de tokens**, uma média de **268 mil por pedido** |
| Texto gerado (inclusive o pensamento) | 1,9 milhão de tokens |
| Imagens nos resultados de ferramenta | 175 |
| Pedidos no Opus | 100% |

Pesando cada tipo de token pelo preço da API (no Opus 5.5, ler do cache custa 0,05× a entrada, escrever no cache por
1 h custa 2× e a saída custa 5×), o custo da semana se divide assim:

| | |
|---|---|
| Cache lido (reler a conversa a cada pedido) | **52%** |
| Cache escrito | **24%**. O cache reescrito inteiro (21 vezes: 13 na volta de uma pausa de mais de 1 h, 7 depois de compactar) foi 7% do total |
| Saída | 16% |
| Advisor (outro modelo, que lê a conversa inteira sem cache) | **8%**: 10 chamadas, cada uma como uns 21 pedidos comuns |
| Piso fixo por pedido (sistema, ferramentas, skills) | uns 79 mil tokens, 29% do contexto relido |

**A compactação em 40% funcionou.** Desde 29/11, todas as compactações por tamanho foram perto de 392 mil tokens, e
o contexto médio por pedido caiu de 547 mil (21 a 27/11) para 268 mil (28/11 a 04/12): 51% a menos. O custo estimado
por mensagem digitada caiu 74%. Da versão 2.1.334 em diante,
o próprio Claude Code compacta perto de 367 mil por padrão, e o ajuste de 40% deixou de ser preciso (agora ele
atrasa a compactação: veja o ponto da compactação, abaixo).

**Cada pedido reenvia a conversa inteira.** A parte que se repete vem do cache e custa menos, mas ainda conta.
Sessões que vão até 500 mil ou 1 milhão de tokens de contexto, com milhares de pedidos, gastam muito mais relendo do
que pensando.

**O esforço máximo não é o problema.** O que pesa é o tamanho da sessão e o número de idas e voltas.

## O que tem no plugin

| Parte | O que faz |
|---|---|
| Regras no começo da sessão (hook `SessionStart`) | Umas 400 palavras com as preferências de economia: juntar chamadas independentes, ler só o necessário, delegar leitura ampla, não invalidar o cache, sugerir `/clear` quando o assunto mudar. Volta depois de `/clear` e `/compact`. |
| Subagente `explorador` (Haiku) | Faz a busca e a leitura pesada (muitos arquivos, logs, documentação) e devolve só o resumo. A leitura não passa pelo contexto do Opus. |
| Subagente `operario` (Sonnet) | Executa tarefa mecânica já decidida (renomear em lote, gerar arquivos repetitivos). Numa troca simples, com o dado já conferido, `model: haiku` na chamada fez igual por umas 14 vezes menos. |
| Subagente `etapa` (mesmo modelo) | Faz um item independente de uma tarefa longa com o contexto pequeno (uns 16 mil tokens no começo, contra uns 49 mil do general-purpose) e devolve só o resumo. Escreve só o código que o item pede, o que cortou 31% do custo dele num teste pequeno. |
| Guarda de leitura (hook no `Read`) | Segura a leitura inteira de arquivo com mais de 1.200 linhas ou 120 KB e sugere Grep com offset/limit. Repetir o mesmo Read libera. |
| Saída de teste encurtada (hook no `Bash`) | A bateria de testes (pytest, npm test, mvn test, gradle, go, cargo, dotnet) devolve só as últimas 150 linhas, onde estão as falhas e o resumo. O código de saída continua o dos testes. É uma rede de segurança: só mexe em comando simples, sem `\|`, `;` ou `&&`. Na semana de 28/11 o Claude já cortou a saída sozinho em 3.081 das 3.443 execuções de teste, e só 6 passaram de 150 linhas. |
| Screenshot em meia escala (hook no navegador do app) | Screenshot pedido sem escala sai em 0,5: um quarto dos pixels, perto de um quarto dos tokens, e a imagem é relida em todos os pedidos seguintes. Zoom e escala explícita ficam como estão. |
| Aviso de contexto (hooks `UserPromptSubmit` e `PostToolUse`) | No meio de um turno longo (a partir da 20ª chamada de ferramenta), também avisa uma vez por faixa e sugere mandar o que for independente para subagentes: de 1 a 7/12, 6 turnos de trabalho sozinho com 100 ou mais pedidos levaram 49% do custo, e o aviso da mensagem só falou 1 vez dentro deles. Ao passar de 150 mil tokens (e de 300 e 500 mil numa janela de compactação de 1 milhão), avisa uma vez em cada faixa e diz onde o Claude Code compacta sozinho (perto de 367 mil no padrão): assunto novo pede `/clear`, e antes de parar por mais de 1 h vale passar a limpo. A última faixa é o aviso de **compactação próxima**, em 80% desse ponto (293 mil no padrão; 774 mil numa janela de 1 milhão): se a tarefa continua, passar a limpo e dar `/clear` recomeça pequeno, sem esperar o resumo automático. As faixas a menos de 50 mil dele saem (no padrão, ficam 150 e 293 mil). Também avisa do **cache frio**: voltar depois de mais de 1 hora a uma conversa grande reescreve o cache inteiro, a 2× o preço da entrada, a não ser que o Claude Code compacte sozinho com o resumo feito enquanto você estava fora (`idleCompaction`, ligado por padrão; medido em 28/11, 17 de 49 voltas a conversas grandes desde a versão 2.1.321). Como o hook roda antes dessa compactação, na volta da pausa ele só dá o aviso do cache, e o da faixa fica para a mensagem seguinte, com o tamanho de depois. |
| Ponto da compactação (`scripts/compactacao.py`) | Da versão 2.1.334 em diante, o Claude Code compacta sozinho perto de 400 mil tokens nos modelos de 1 milhão (em uns 367 mil), pela documentação (Default auto-compact thresholds). O plugin calcula onde a sua sessão compacta para o aviso de contexto, a linha de status e o raio-x: a variável `CLAUDE_CODE_AUTO_COMPACT_WINDOW`, a janela salva pelo `/autocompact` ou no `autoCompactWindow` (settings.json local, do projeto e do usuário), o `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE` e a versão do Claude Code. Versões antigas do instalador punham `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=40`: com o padrão perto de 967 mil, compactava perto de 392 mil (medido: todas as compactações por tamanho de 29/11 a 05/12 ficaram entre 392 e 396 mil). Da 2.1.334 em diante, esse ajuste volta a janela para 1 milhão e compacta depois do padrão; o instalador agora oferece tirar. |
| Passar a limpo (skill `passar-a-limpo` + o hook do começo da sessão) | Grava o estado da tarefa em `.claude/passagem.md` (até 40 linhas). Numa sessão aberta por outra, que só compartilha a pasta, o `.claude` é protegido: a passagem vai para a pasta de dados do plugin (`CLAUDE_PLUGIN_DATA`), com uma linha `Pasta:` que o hook usa para achá-la. Depois do `/clear`, a sessão nova é avisada e lê a passagem. Troca o `/compact`, que relê a conversa inteira, pelo `/clear`, que é de graça. |
| Linha de status | Mostra o modelo e o esforço, o uso de 5 h (com a hora em que zera), o da semana, o tamanho do contexto junto do ponto em que a conversa compacta sozinha ("contexto 120/367 mil", com a cor subindo perto dele) e se o cache está quente. |
| Skill `render-mais` | O raio-x do consumo (`scripts/raio_x.py`, que conta só os pedidos do período, pela hora de cada um) e o guia completo. O raio-x mostra o peso de cada tipo de token, de onde vem o piso fixo (ferramentas, servidores MCP, skills, subagentes, CLAUDE.md e hooks, com os que mais pesam), o que rodou sem você digitar (avisos de tarefa, rotinas, outras sessões), o custo de cada subagente por modelo e do advisor chamado dentro deles, as vezes que o cache foi reescrito inteiro e por quê, as compactações (por tamanho, na volta de uma pausa e pedidas, com o tamanho mediano e o `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE`; separa o antes e o depois do ajuste e compara o contexto médio por pedido), o que cada ferramenta pesou ao ficar no contexto (tokens do resultado vezes os pedidos seguintes até a compactação), as imagens dos subagentes, o custo do advisor, a busca longa feita na conversa principal (que o explorador faria com o contexto pequeno), quanto compactar mais cedo teria economizado e o que o próprio plugin fez no período (regras postas, avisos dados, leituras seguradas, testes encurtados, screenshots reduzidos), as mensagens suas que mais custaram (cada uma com os pedidos da resposta a ela; ideia do `session-report` oficial) e os plugins ligados que ficaram sem uso e sem hooks, com quantos tokens as skills, os subagentes e os comandos deles põem em cada pedido (ideia do `toolprune` do TokenEconomizer, aqui só como recomendação). Com `--comparar`, põe lado a lado o período de mesmo tamanho logo antes (contexto médio, custo por mensagem). Peça "por que meu limite acaba rápido?" ou "raio-x do consumo". |

As decisões vêm da documentação oficial do Claude Code (Manage costs, Prompt caching, Status line, Subagents e
Hooks, em code.claude.com/docs) e do que foi medido nas transcrições salvas pelo próprio Claude Code.

## Requisitos

- Claude Code.
- Python 3.9 ou mais novo (testado no 3.12 e no 3.14). Os scripts só usam a biblioteca padrão.
- Windows: o lançador `py` (vem com o Python do python.org) e o Git Bash (vem com o Git for Windows), que é onde o
  Claude Code roda os hooks.
- Mac e Linux: o `python3` no `PATH`. Os hooks usam o `py` quando ele existe e, se não, o `python3`.

## Instalar

Pelo GitHub, no Claude Code: `/plugin marketplace add JoaoAugusto26/limit-stretch` e depois
`/plugin install limit-stretch@limit-stretch` (atualizar, desinstalar e a linha de status: veja o
[README.pt-BR.md](README.pt-BR.md#instalar)).

Por um clone, dentro da pasta do repositório (no Mac e no Linux, use `python3` no lugar de `py -3`, aqui e nos
comandos abaixo):

```
py -3 instalar.py
```

O instalador:
- registra esta pasta como loja de plugins no `~/.claude/settings.json`;
- liga o plugin;
- pergunta se você quer a linha de status;
- se uma versão antiga dele pôs o `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=40`, oferece tirar (agora ele atrasa a compactação);
- guarda o `settings.json` de antes: se a pasta `~/.claude` for um repositório git que acompanha o arquivo, com um
  commit antes e outro depois; senão, numa cópia `settings.json.antes-limit-stretch-<data>`.

Vale a partir da próxima sessão (ou de `/reload-plugins`). Para desfazer: `py -3 instalar.py --remover`.

Use um caminho ou o outro: os dois registram um marketplace chamado `limit-stretch`.

## No Codex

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
codex plugin marketplace add JoaoAugusto26/limit-stretch
codex plugin add limit-stretch@limit-stretch
```

Depois abra o `codex`, digite `/hooks` e aprove os hooks do plugin: o Codex não roda hooks de plugin sem essa
aprovação. Precisa do Python 3.9 ou mais novo (`py` no Windows, `python3` no Mac e no Linux).

## Ajustes

| Variável de ambiente | Padrão | O que muda |
|---|---|---|
| `PROMOCAO_LEITURA_MAX_LINHAS` | 1200 | Linhas a partir das quais o Read inteiro é segurado |
| `PROMOCAO_LEITURA_MAX_KB` | 120 | O mesmo, em KB |
| `PROMOCAO_TESTES_LINHAS` | 150 | Linhas guardadas da saída dos testes |
| `PROMOCAO_SCREENSHOT_ESCALA` | 0.5 | Escala do screenshot do navegador do app (1 desliga) |
| `PROMOCAO_CACHE_MIN` | 60 | Minutos depois dos quais vale o aviso de cache frio |
| `PROMOCAO_IDIOMA` | língua do sistema | Língua das mensagens do plugin: `pt` ou `en` (inglês). Sem ela, vale o locale (`LC_ALL`, `LC_MESSAGES`, `LANG`) e, no Windows, a língua da interface |

## O hábito que mais economiza (o plugin só lembra)

Uma sessão por assunto. Terminou uma tarefa e a próxima é de outro assunto? Use `/clear` (é de graça) ou abra uma
sessão nova. Uma sessão longa chega a milhares de pedidos com meio milhão de tokens de contexto cada. Dividir é a
mudança que mais faz o limite render.

## Testes

```
py -3 tests/teste_plugin.py
```

São mais de 300 verificações: os manifestos, cada hook com entradas de exemplo (inclusive caminho com acento) e com entradas
estranhas (JSON em lista, campo nulo ou de outro tipo, variável de ambiente inválida: nenhum hook pode virar erro na
tela), cada hook rodando pelo shell com o `py` e só com o `python3` (como no Mac e no Linux), a linha de status (também com campos faltando ou em outro formato), o raio-x nas conversas reais e em
transcrições falsas (peso dos tokens, cache reescrito, compactações, simulação de compactar, o que o plugin fez, mensagens que mais custaram, plugins parados) e o instalador num
`settings.json` de teste (inclusive com BOM, quebrado ou com chave de outro tipo, que ele recusa sem gravar nada).

A bateria também roda no GitHub Actions, num Linux, num Mac e num Windows (e no Python 3.9 no Linux), a cada envio
e pull request: [`.github/workflows/testes.yml`](.github/workflows/testes.yml).

## Licença

MIT: pode usar, copiar, modificar e distribuir à vontade, desde que o aviso de copyright vá junto. Veja o
[LICENSE](LICENSE).

## Autor

João Augusto.
