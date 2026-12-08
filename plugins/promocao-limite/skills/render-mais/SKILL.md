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
- os pedidos por mensagem do usuário;
- o peso de cada tipo de token pelo preço da API (cache lido, cache escrito, saída) e o piso fixo por pedido;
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
  rendeu (dos 7 dias até 28/11 para os 7 até 05/12: contexto médio −53%, custo por mensagem −72%);
- as sessões mais caras;
- os maiores resultados de ferramenta e o que cada ferramenta pesou ao ficar no contexto (o resultado é relido em todo
  pedido seguinte, até a compactação): um resultado pequeno que chega cedo pode pesar mais que um grande no fim;
- as imagens, das conversas principais e dos subagentes, com as ferramentas que as trouxeram e o conselho para a
  origem que mais pesou (arquivo do disco, navegador, computer use ou captura de outro MCP);
- os pedidos por modelo;
- a busca longa na conversa principal: sequências de 4 ou mais pedidos só de leitura e quanto do contexto elas
  releram. Só passa a recomendação do explorador quando isso pesa (5% ou mais); na semana de 28/11 a 05/12 foi 1%;
- o que o próprio plugin fez no período: começos de sessão com as regras, avisos de contexto grande e de cache frio,
  avisos para ler a passagem, leituras inteiras de arquivo grande seguradas, baterias de testes encurtadas e
  screenshots do navegador reduzidos;
- as mensagens dele que mais custaram: cada uma soma os pedidos até a próxima (as idas e voltas da resposta).
  Mostra que tipo de pedido pesa (na semana até 07/12, um pedido de trabalho sozinho até um teto de uso levou 17% do
  custo, em 343 pedidos com 259 mil de contexto médio);
- os plugins ligados sem uso no período e sem hooks, com os tokens que as skills, os subagentes e os comandos deles
  põem em cada pedido. Só recomenda desligar quando isso passa de 0,5% do contexto relido ou o plugin tem servidor MCP.
- os turnos longos (100 ou mais pedidos numa resposta): quando passam de 30% do custo, a recomendação é começar a
  tarefa longa numa conversa limpa e mandar cada item independente para um subagente (de 30/11 a 07/12, 6 turnos
  assim levaram 56% do custo, com 256 mil de contexto médio).

No fim vêm recomendações calculadas a partir desses números. Resuma em poucas linhas, com as 2 ou 3 mudanças que mais
economizam para ele.

## 2. O que corta mais (do maior para o menor efeito)
1. **Contexto pequeno.** Assunto novo pede `/clear` (é de graça) ou uma sessão nova. `/compact` num intervalo
   natural, não no meio da tarefa. Sessão com mais de 150 mil tokens de contexto relê tudo isso em cada mensagem.
2. **Menos idas e voltas.** Cada chamada de ferramenta que volta para o modelo é um pedido novo com o contexto
   inteiro. Chamadas independentes vão juntas numa mensagem só, e várias consultas ao mesmo sistema vão num script
   ou comando só. Numa semana medida, 30% das chamadas foram a uma só ferramenta de MCP que roda scripts; o raio-x
   mostra as mais chamadas.
3. **Leitura barata.** Grep e Glob antes de Read; Read com offset e limit; saída de comando com head, tail ou grep.
   A leitura ampla vai para o subagente `promocao-limite:explorador` (Haiku), que devolve só o resumo.
4. **Execução mecânica fora do Opus.** Tarefa já decidida e repetitiva vai para `promocao-limite:operario` (Sonnet).
   Item independente de uma tarefa longa (fila, trabalhar até um teto) vai para `promocao-limite:etapa`: mesmo modelo,
   começa com uns 10 mil tokens (o general-purpose, com todas as ferramentas, começa com uns 49 mil).
5. **Cache preservado.** No meio da tarefa, não trocar de modelo, não ligar fast mode, não ligar ou desligar MCP.
   Mudar o esforço no Opus 5.5 não invalida o cache.
6. **Menos imagens.** Screenshot só quando o visual é o assunto; texto da página no resto.
7. **Gasto de fundo.** `/loop` e tarefas agendadas com intervalo curto releem o contexto a cada disparo. Mensagens de
   outras sessões e verificações de meta também. As sugestões de prompt e o resumo ao voltar à sessão (session
   recap) rodam em segundo plano; a página Manage costs da documentação sugere desligar em `/config` o que não usa.
   Desligue o que não usa.
8. **CLAUDE.md enxuto.** Ele entra em todo pedido. Menos de 200 linhas; instruções de um fluxo específico vão para
   uma skill, que só carrega quando é usada.
9. **Advisor com a conversa pequena.** Cada chamada manda a conversa inteira, sem cache, para o modelo dele. Na semana
   de 28/11 a 05/12 foram 11 chamadas, 9% do custo, cada uma como uns 21 pedidos comuns (média de 188 mil tokens lidos). Ele
   custa menos no começo da tarefa; numa conversa grande, passe a limpo e chame depois do /clear.
10. **Piso fixo.** Em todo pedido entram o sistema, as ferramentas, as skills e o CLAUDE.md: uns 78 mil tokens, 27%
   do contexto relido (raio-x de 14 dias, 07/12). As ferramentas MCP ficam adiadas por padrão (só o nome entra até
   serem usadas), salvo as que o servidor marca para carregar sempre. Numa sessão do app desktop medida em 07/12
   (`/context` ou `get_usage`), as ferramentas MCP carregadas somavam uns 25 mil tokens por pedido sem nada no
   settings.json forçando isso: vinham dos servidores do próprio app, e a documentação não diz como adiá-los.
   O que dá para tirar: plugin parado (o raio-x lista os que ficaram sem uso) e servidor MCP sem uso (`/mcp`). Quando
   houver CLI (gh, git, aws), ela custa menos que um servidor MCP, porque não põe ferramentas no contexto.

## 3. O que o plugin já faz sozinho
- **Começo da sessão:** um hook põe as preferências de economia no contexto (umas 300 palavras).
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
- **Compactar mais cedo:** da versão 2.1.334 em diante, o Claude Code já faz isso sozinho: nos modelos de 1 milhão (Opus 5.5, Fable, Sonnet 5), a janela "auto" é de 400 mil e a conversa compacta perto de 367 mil. `/autocompact` sem valor mostra a janela da sessão; `/autocompact auto` volta ao padrão. Não use o `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE`: ele volta a janela para 1 milhão (com 40, compacta perto de 392 mil, depois do padrão); o `instalar.py` oferece tirar o 40 que versões antigas dele punham. Medido quando o padrão ainda era 1 milhão (raio-x de 14 dias, 05/12): compactar perto de 392 mil baixou o contexto médio por pedido de 440 mil para 249 mil, 43% a menos.
- **Cache frio:** o cache da conversa dura 1 hora (5 minutos nos subagentes). Voltar depois disso a uma conversa grande reescreve o cache inteiro, a 2× o preço da entrada; para assunto novo, /clear ou sessão nova. Na semana de 28/11 a 05/12, isso foi 7% do custo. Às vezes o Claude Code evita a reescrita sozinho: compacta a conversa com um resumo feito enquanto o usuário estava fora (`idleCompaction`, ligado por padrão; medido em 28/11, 17 de 49 voltas a conversas grandes desde a versão 2.1.321). O resumo perde detalhe; a passar-a-limpo continua melhor antes de uma pausa longa no meio de uma tarefa.
