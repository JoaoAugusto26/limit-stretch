---
name: render-mais
description: Faz o limite de uso do Claude render mais sem baixar o modelo nem o esforço. Mostra para onde o consumo foi (raio-x das conversas) e o que mudar. Use quando o usuário perguntar por que o limite acaba rápido, pedir para economizar uso ou tokens, pedir um "raio-x do consumo", ou antes de uma tarefa longa. Makes Claude's usage limit go further without lowering the model or effort, with a usage X-ray of the conversations. Use when the user asks "why does my limit run out so fast", wants to save tokens or usage, asks for a "usage X-ray", or before a long task.
---

# Render mais o limite

O limite do plano não muda. O que este plugin muda é o **gasto por tarefa**. No Claude Code, cada pedido ao modelo
reenvia a conversa inteira (lida do cache, mais barata, mas ainda contada). Por isso o que mais pesa raramente é o
esforço: é contexto grande relido muitas vezes.

## 1. Raio-x do consumo
Quando ele perguntar para onde foi o uso, rode:

```
py -3 "<base desta skill>/../../scripts/raio_x.py" --dias 7
```

(A base da skill aparece quando ela carrega; o script fica em `scripts/` na raiz do plugin. No Mac e no Linux, use
`python3` no lugar de `py -3`.) Ele lê as conversas salvas em `~/.claude/projects` e mostra:
- os tokens relidos;
- a média de contexto por pedido;
- os pedidos por mensagem do usuário, e à parte o que começou sem ele digitar (aviso de tarefa, rotina, mensagem de
  outra sessão), com o custo de cada origem;
- o peso de cada tipo de token pelo preço da API (cache lido, cache escrito, saída) e o piso fixo por pedido;
- de onde vem o piso fixo: ferramentas, servidores MCP, skills, subagentes, CLAUDE.md e hooks, com os que mais pesam em
  cada grupo. CLAUDE.md com mais de 200 linhas e servidor MCP sem uso viram recomendação;
- as vezes que o cache foi reescrito inteiro e por quê (pausa de mais de 1 h, volta do limite de uso, troca de modelo,
  compactação);
- o advisor: quantas chamadas, a parte do custo e o tamanho médio que cada uma leu (ela manda a conversa inteira, sem
  cache, para o modelo dele);
- as compactações: por tamanho, na volta de uma pausa (resumo feito enquanto o usuário estava fora) e pedidas, com o
  tamanho mediano e onde o Claude Code compacta hoje (367 mil no padrão; com o `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE`, a
  porcentagem dele numa janela de 1 milhão). A linha do ajuste mostra a compactação por tamanho mais recente, com data
  e tamanho: se ela é de uma sessão aberta depois do ajuste e passou do ponto, o ajuste não pegou;
- a simulação de compactar ao passar de 400, 300 e 200 mil tokens;
- com `--dias 14`, o antes e o depois do ajuste de compactação (o contexto médio por pedido de cada lado);
- com `--comparar`, o período de mesmo tamanho logo antes, lado a lado: mensagens, pedidos, pedidos por mensagem,
  contexto médio, custo por mensagem e a parte do cache reescrito e do advisor. Serve para ver se o que mudou
  rendeu (da semana de 21 a 27/11 para a de 28/11 a 04/12: contexto médio −51%, custo por mensagem −74%);
- as sessões mais caras;
- os maiores resultados de ferramenta e o que cada ferramenta pesou ao ficar no contexto (o resultado é relido em todo
  pedido seguinte, até a compactação): um resultado pequeno que chega cedo pode pesar mais que um grande no fim;
- as imagens, das conversas principais e dos subagentes, com as ferramentas que as trouxeram e o conselho para a
  origem que mais pesou (arquivo do disco, navegador, computer use ou captura de outro MCP);
- os pedidos por modelo e o custo de cada tipo de subagente por modelo, com a parte do advisor chamado dentro dele;
- a busca longa na conversa principal: sequências de 4 ou mais pedidos só de leitura e quanto do contexto elas
  releram. Só passa a recomendação do explorador quando isso pesa (5% ou mais); na semana de 28/11 a 04/12 foi 1%;
- o que o próprio plugin fez no período: começos de sessão com as regras, avisos de contexto grande e de cache frio,
  avisos para ler a passagem, leituras inteiras de arquivo grande seguradas, baterias de testes encurtadas e
  screenshots do navegador reduzidos;
- as mensagens dele que mais custaram: cada uma soma os pedidos até a próxima dele (as idas e voltas da resposta e o que
  rodou sozinho depois). Mostra que tipo de pedido pesa (de 1 a 7/12, um pedido de trabalho sozinho até um teto de uso
  levou 14% do custo, em 343 pedidos com 259 mil de contexto médio);
- os plugins ligados sem uso no período e sem hooks, com os tokens que as skills, os subagentes e os comandos deles
  põem em cada pedido. Só recomenda desligar quando isso passa de 0,5% do contexto relido ou o plugin tem servidor MCP.
- os turnos longos (100 ou mais pedidos numa resposta): quando passam de 30% do custo, a recomendação é começar a
  tarefa longa numa conversa limpa e mandar cada item independente para um subagente (de 1 a 7/12, 6 turnos
  assim levaram 49% do custo, com 256 mil de contexto médio).

No fim vêm recomendações calculadas a partir desses números. Resuma em poucas linhas, com as 2 ou 3 mudanças que mais
economizam para ele.

## 2. O que corta mais (do maior para o menor efeito)
1. **Contexto pequeno.** Assunto novo pede `/clear` (é de graça) ou uma sessão nova. `/compact` num intervalo
   natural, não no meio da tarefa. Sessão com mais de 150 mil tokens de contexto relê tudo isso em cada mensagem.
   Dúvida rápida no meio da tarefa: `/btw`, que não entra na conversa.
2. **Menos idas e voltas.** Cada chamada de ferramenta que volta para o modelo é um pedido novo com o contexto
   inteiro. Chamadas independentes vão juntas numa mensagem só, e várias consultas ao mesmo sistema vão num script
   ou comando só. Numa semana medida, 30% das chamadas foram a uma só ferramenta de MCP que roda scripts; o raio-x
   mostra as mais chamadas.
3. **Leitura barata.** Grep e Glob antes de Read; Read com offset e limit; saída de comando com head, tail ou grep.
   A leitura ampla vai para o subagente `limit-stretch:explorador` (Haiku), que devolve só o resumo.
4. **Execução mecânica fora do Opus.** Tarefa já decidida e repetitiva vai para `limit-stretch:operario` (Sonnet). Se for
   só uma troca, com o dado já conferido, chame com `model: haiku`: em 24 execuções, fez igual por umas 14 vezes menos,
   mas deixou passar dado errado quando precisava conferir.
   Item independente de uma tarefa longa (fila, trabalhar até um teto) vai para `limit-stretch:etapa`: mesmo modelo,
   começa com uns 16 mil tokens (o general-purpose, com todas as ferramentas, começa com uns 49 mil).
5. **Cache preservado.** No meio da tarefa, não trocar de modelo, não ligar fast mode, não ligar ou desligar MCP.
   Mudar o esforço no Opus 5.5 não invalida o cache. Resposta fraca pede, nesta ordem: conferir o pedido e o contexto,
   subir o esforço e só então trocar de modelo, com `/compact` ou `/clear` antes. O `/model opusplan` (planeja no Opus,
   executa no Sonnet) troca de modelo a cada entrada e saída do modo de plano: planejar uma vez, no começo.
6. **Menos imagens.** Screenshot só quando o visual é o assunto; texto da página no resto.
7. **Gasto de fundo.** `/loop` e tarefas agendadas com intervalo curto releem o contexto a cada disparo. Mensagens de
   outras sessões e verificações de meta também. As sugestões de prompt e o resumo ao voltar à sessão (session
   recap) rodam em segundo plano; a página Manage costs da documentação sugere desligar em `/config` o que não usa.
   Desligue o que não usa.
8. **CLAUDE.md enxuto.** Ele entra em todo pedido. Menos de 200 linhas; instruções de um fluxo específico vão para
   uma skill, que só carrega quando é usada.
9. **Advisor com a conversa pequena.** Cada chamada manda a conversa inteira, sem cache, para o modelo dele. Na semana
   de 28/11 a 04/12 foram 10 chamadas, 8% do custo, cada uma como uns 21 pedidos comuns (média de 192 mil tokens lidos). Ele
   custa menos no começo da tarefa; numa conversa grande, passe a limpo e chame depois do /clear. Os subagentes herdam o
   advisor: de 17 a 24/12, as 180 chamadas dentro deles levaram 32% do custo de tudo. Antes de uma tarefa que abre muitos,
   `/advisor off`. A documentação avisa que ele sai de linha em janeiro de 2027.
10. **Piso fixo.** Em todo pedido entram o sistema, as ferramentas, as skills e o CLAUDE.md: uns 80 mil tokens, 33%
   do contexto relido (raio-x de 7 dias, 24/12). Disso, 30% eram servidores MCP, 26% as ferramentas do Claude Code, 17%
   as instruções dele e 14% a lista de skills; o raio-x mostra a divisão do usuário. As ferramentas MCP ficam adiadas por
   padrão (só o nome entra até serem usadas), salvo as que o servidor marca para carregar sempre, como as do app desktop.
   O que dá para tirar: plugin parado (o raio-x lista os que ficaram sem uso) e servidor MCP sem uso (`/mcp`). Quando
   houver CLI (gh, git, aws), ela custa menos que um servidor MCP, porque não põe ferramentas no contexto.

## 3. O que o plugin já faz sozinho
- **Começo da sessão:** um hook põe as preferências de economia no contexto (umas 400 palavras).
- **Arquivo grande:** a leitura inteira (mais de 1.200 linhas ou 120 KB) é segurada uma vez, com a sugestão de
  Grep, offset e limit. Repetir o mesmo Read libera.
- **Testes:** a bateria (pytest, npm test, mvn test e outras) devolve só as últimas 150 linhas, e o código de saída
  continua o dos testes.
- **Screenshots do navegador do app:** sem escala dada, saem em meia escala (perto de 1/4 dos tokens). Para ler
  texto pequeno, use `zoom` na região em vez de um screenshot cheio.
- **Contexto grande:** ao passar de 150 mil tokens, ele recebe um aviso. Num turno longo (trabalho sozinho, fila de
  itens), o aviso também vem no meio dele, a partir da 20ª chamada de ferramenta, e sugere subagentes para o que
  for independente. O seguinte é o aviso de compactação próxima,
  em 80% do ponto da compactação automática (293 mil no padrão, que compacta perto de 367 mil): se a tarefa continua,
  passar a limpo e dar /clear antes do resumo automático. Com a janela de 1 milhão, as faixas são 150, 300 e 500 mil, e
  o aviso de compactação próxima vem perto de 774 mil.
- **Linha de status** (se ligada pelo `instalar.py`): uso de 5 h e da semana, contexto junto do ponto da compactação automática ("120/367 mil") e cache.

## 4. Para ver o uso a qualquer hora
- `/usage` mostra os limites e uma divisão do que mais gastou, com recomendações. A tecla `f` aplica as que der.
- A linha de status do plugin mostra o mesmo de forma contínua.

## Dois ajustes que mais rendem
- **Compactar mais cedo:** da versão 2.1.334 em diante, o Claude Code já faz isso sozinho: nos modelos de 1 milhão (Opus 5.5, Fable, Sonnet 5), a janela "auto" é de 400 mil e a conversa compacta perto de 367 mil. `/autocompact` sem valor mostra a janela da sessão; `/autocompact auto` volta ao padrão. Não use o `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE`: ele volta a janela para 1 milhão (com 40, compacta perto de 392 mil, depois do padrão); o `instalar.py` oferece tirar o 40 que versões antigas dele punham. Medido quando o padrão ainda era 1 milhão: compactar perto de 392 mil baixou o contexto médio por pedido de 547 mil (21 a 27/11) para 268 mil (28/11 a 04/12), 51% a menos.
- **Cache frio:** o cache da conversa dura 1 hora (5 minutos nos subagentes). Voltar depois disso a uma conversa grande reescreve o cache inteiro, a 2× o preço da entrada; para assunto novo, /clear ou sessão nova. Na semana de 28/11 a 04/12, isso foi 5% do custo. Às vezes o Claude Code evita a reescrita sozinho: compacta a conversa com um resumo feito enquanto o usuário estava fora (`idleCompaction`, ligado por padrão; medido em 28/11, 17 de 49 voltas a conversas grandes desde a versão 2.1.321). O resumo perde detalhe; a passar-a-limpo continua melhor antes de uma pausa longa no meio de uma tarefa.
