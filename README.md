# Robô de Achadinhos Shopee

Acha as melhores ofertas da Shopee nas tags do perfil (casa, maternidade, bebê,
feminino, cozinha, limpeza), **desmascara desconto falso** e entrega cada produto
com a mensagem pronta para colar: nome, **De R$ X por R$ Y**, nota, vendidos e o
link de afiliado.

Funciona de dois jeitos:

- **Modo manual (o de hoje, sem a Open API):** ela escolhe os produtos no painel
  de afiliados da Shopee, baixa o arquivo de links e o robô separa os bons,
  confere cada link e monta as mensagens.
- **Busca automática (quando a Shopee liberar a Open API da conta):** o robô
  busca, filtra e monta tudo sozinho.

## Uso do dia a dia (modo manual)

1. Dois cliques em `PAINEL.bat`. O navegador abre sozinho em
   **http://127.0.0.1:8031**, a tela **Achadinhos de hoje**. Uma janela preta
   fica aberta: **é o painel**. Deixe essa janela aberta enquanto usa, porque
   fechá-la desliga o painel.
2. No computador, abra o [painel de afiliados](https://affiliate.shopee.com.br/),
   vá em **Oferta → Oferta de produto**, escolha a categoria (ex.: Mãe e Bebê),
   prefira os mais vendidos, **marque os produtos**, escolha o link **curto** e
   clique em **Obter link**. A Shopee baixa um arquivo `.csv` com os links da conta.
3. Na tela do robô, clique em **📄 Importar arquivo da Shopee** e escolha esse
   arquivo. O robô separa os produtos dentro do padrão (veja abaixo) e põe na
   caixa, os mais vendidos primeiro, 10 por leva.
4. Revise a caixa, marque a confirmação de NBCAL e clique em **Montar
   postagens**. Em cada resultado, **Copiar mensagem** e cole no WhatsApp,
   story ou Telegram (ou **Copiar as N mensagens de hoje**). Confira o preço no
   app antes de postar.

Achou um produto avulso no app? Gere o link em **Oferta → Link personalizado**
e cole na caixa com o preço: `https://s.shopee.com.br/… 29,90`.

**De quanto em quanto tempo?** Sem a Open API nada chega sozinho: faça uma leva
quando quiser (por exemplo, de manhã e à noite). Cada preço fica anotado, e o
"De R$ X" aparece quando o mesmo produto cai de verdade.

**Para postar pelo celular:** clique em **Copiar as N mensagens de hoje** e cole
numa conversa sua no WhatsApp Web (ou no Telegram). No celular, copie cada
mensagem de lá e poste. No Instagram, marque **"parceria paga"**.

### O arquivo da Shopee (Importar)

É o arquivo que a própria Shopee baixa em **Oferta de produto → Obter link**
(Central de Ajuda: "Saiba Como Obter Link em Massa"). As colunas do arquivo do
Brasil não estão documentadas (só a "Offer Link"), então o robô lê com
tolerância e **mostra o que entendeu** ("Colunas que o robô leu no arquivo"):

- reconhece link, nome, preço, vendas, comissão, nota, ID e loja pelos nomes
  em inglês ou português; sem cabeçalho conhecido, acha a coluna de links
  curtos da Shopee pelo conteúdo;
- com os dados que o arquivo trouxer, aplica o mesmo padrão da busca
  automática (`config/nicho.json`): **500+ vendidos, nota 4,8+, preço de R$ 12
  a R$ 300, comissão 3%+**, e barra NBCAL pelo nome inteiro. O que faltar no
  arquivo vira aviso ("confira no app"), nunca um valor inventado;
- preço com faixa (produto com variações de preço) vai para "fora do padrão":
  monte esse à mão, com o preço da opção que for divulgar;
- a coluna de preço "original"/"de" é **ignorada de propósito**: o "De R$ X" só
  vem do histórico do robô;
- só vale **link curto** (`s.shopee.com.br/…`). O link longo já traz a marcação de
  afiliado escrita no endereço, que o robô não aceita como prova; o relatório
  avisa para baixar o arquivo de novo com o link curto.

Os produtos fora do padrão aparecem com o motivo ("Fora do padrão: por quê").

### A conta dela

O robô guarda o ID de afiliado da conta (o número depois de `an_` nos links) em
`dados/conta.json`, fora do Git. Com ele, link com a marcação de **outra** conta
é recusado: a comissão iria para outra pessoa. **Sem a conta, o robô não monta
mensagens** (só anota preços). Para informar ou trocar, use o campo da própria
tela (no guia, ou em **Mais opções**): dá para digitar o número ou colar um link
dela inteiro. A troca não acontece no meio de uma montagem.

Os botões de copiar pedem o texto ao robô na hora do clique: ele confere de novo a
assinatura, as regras e a conta. Uma aba antiga, aberta antes de trocar a conta,
não copia nada que deixou de valer.

### Instalar em outro computador

1. Instale o Python 3.11 ou mais novo em
   [python.org/downloads](https://www.python.org/downloads/). Na instalação,
   marque **"Add python.exe to PATH"**.
2. Baixe o robô do GitHub (botão verde **Code → Download ZIP**) e extraia numa
   pasta, por exemplo `C:\Robo Shopee`.
3. Dois cliques em `PAINEL.bat`. Ele acha o Python sozinho; se não achar, diz o
   que instalar.
4. Na tela, informe a conta de afiliado (veja acima).

O histórico de preços, as postagens e a conta ficam só no computador onde foram
feitos (pastas `dados/` e `saida/`, fora do Git).

### Demonstração

Em **Mais opções** dá para ver a demonstração da busca automática. Ela usa
produtos, preços e links **inventados**, aparece só quando pedida, com faixa de
aviso, e não tem botão de copiar.

## Busca automática (com a Open API)

1. Quando a Shopee liberar a API (veja **Primeira vez**), clique em
   **Atualizar achados** e espere uns minutos.
2. Em cada card, **Copiar mensagem** e cole no WhatsApp, story ou Telegram.
   **Link** copia só o link; **Feed** copia a versão sem link, para o feed.

A mensagem sai assim:

```
#publi · link de afiliado
🍳 Jogo de Espátulas de Silicone Antiaderente
De R$ 74,90 por R$ 42,90 (-43%)
⭐ 4,9 · 9,8 mil vendidos
👉 https://s.shopee.com.br/…
Preço pode mudar a qualquer momento.
```

O painel só funciona neste computador (não aparece na rede) e só aceita pedidos
vindos dele mesmo. Ao postar no Instagram, marque **"parceria paga"**.

**Os links são conferidos:** antes de ir para a tela, cada link de afiliado é
aberto, sem baixar a página, e seguido até a página onde a pessoa chega. Fica
de fora o link que cai na página de erro da Shopee, abre **outro** produto ou
sai da Shopee. O selo **"✓ link conferido"** aparece quando a página final é a
página daquele produto (o ID exato no endereço). Sem o selo, o link abriu na
Shopee, mas não deu para confirmar o produto (por exemplo, a Shopee pediu
login ao robô). A existência do produto quem confirma é a própria API, na
mesma atualização. Se a Shopee parar de responder à conferência (3 vezes
seguidas), o robô para de conferir naquela atualização e os links seguintes
vão sem o selo; o log avisa quantos ficaram assim.

## Montar postagens: detalhes

A caixa recebe a leva do arquivo importado ou produtos colados à mão:

1. Ache as promoções na Shopee (Oferta de produto, Ofertas Relâmpago, Mãe e Bebê).
2. Importe o arquivo ou gere os links no
   [painel de afiliados](https://affiliate.shopee.com.br/) → **Link personalizado**.
3. Na tela, em **Montar postagens**, a caixa tem **um produto por linha** (até 10):
   o link, o **preço que está vendo** e, se o endereço não trouxer o nome, o nome.

   ```
   https://s.shopee.com.br/AbC123 29,90
   https://s.shopee.com.br/XyZ789 R$ 54,90 Almofada de Amamentação
   ```

   Escolha a tag (já vem em maternidade) e marque a caixa (obrigatória)
   confirmando que nenhum dos produtos é mamadeira, bico, chupeta, protetor de
   mamilo, copo/caneca de transição nem alimento ou leite infantil. Clique em
   **Montar postagens**.
4. Para cada linha, o robô:
   - confere o link (precisa dar ✓: endereço de produto com a marcação de
     afiliado da Shopee e, com `dados/conta.json`, da conta dela);
   - barra mamadeira, bico, chupeta, protetor de mamilo, copo de transição e
     fórmula (NBCAL), inclusive pelas marcas e palavras típicas desses produtos
     em qualquer tag, além de falsificação e proibidos. Nenhuma lista cobre todo
     título da Shopee: por isso a confirmação acima é obrigatória;
   - limpa o nome (sem números nem promessas do vendedor);
   - anota o preço (veja abaixo) e monta a mensagem.
5. **Copiar mensagem** (ou **Feed**) e poste. Com duas ou mais mensagens prontas
   no dia, o botão **Copiar as N mensagens de hoje** copia todas de uma vez, na
   ordem em que foram montadas. Confira o preço no app antes.

**Montou com o preço errado?** Monte o produto de novo com o preço certo: a mensagem
nova troca a antiga, que aparece como "Trocada pela mensagem de…" e não pode mais ser
copiada. Vale também para corrigir o nome e para o produto que volta outro dia com outro
preço. Duas mensagens do mesmo produto só valem juntas quando a **única diferença é o
link** (um link para cada canal).

**De/Por comprovado pelas suas anotações:** cada preço digitado com o link
conferido fica anotado para aquele produto. Quando o mesmo produto já tiver
preço anotado em **3 dias diferentes, ao longo de 4 dias ou mais**, e o preço
de hoje cair de verdade, a mensagem sai com **"De R$ X por R$ Y (-N%)"**. As
regras são as mesmas do detector de desconto falso da rodada automática:
gangorra, "subiu antes de baixar" e preço de sempre não viram "De". Queda acima
de 70% também não, porque o mais provável é preço digitado errado. Para
acompanhar um produto sem postar, cole e clique em **Só anotar os preços**. Errou
o preço? Anote de novo em até 30 minutos: vale o mais novo.

As anotações ficam numa tabela própria do banco local, separada das leituras da
Open API.

Pelo terminal:
`py -3.12 -m robo lote --texto "https://s.shopee.com.br/… 29,90" [--modo postar|anotar] [--tag maternidade] [--confirmo nao-e-nbcal]`,
ou um produto por vez:
`py -3.12 -m robo postagem --link https://s.shopee.com.br/… --preco 29,90 [--nome …] [--tag maternidade]`.

## Conferir links gerados à mão

Serve enquanto a Open API não é liberada, ou para conferir um link antes de
postar. Não usa a API nem o `.env`.

1. No [painel de afiliados](https://affiliate.shopee.com.br/), gere o link em
   **Link personalizado**.
2. Na tela, abra **Conferir links**, cole os links (até 20, um por linha) e
   clique em **Conferir links**.
3. Para cada link, o robô abre na Shopee e mostra um destes resultados:
   - **✓** a Shopee leva o link ao endereço de um produto e põe a **marcação de
     afiliado** no caminho (`an_…`, o ID de afiliado). O robô mostra o ID e o
     nome que estão no endereço;
   - **⚠** abre, mas falta algo. Pode ser endereço de produto **sem** a
     marcação de afiliado (link direto do produto não é link de afiliado),
     marcação escrita à mão no próprio link, ou página que não é de produto;
   - **✗** não abre: link inexistente, expirado ou fora da Shopee;
   - **…** a Shopee não respondeu agora.

**O que a conferência não prova:** se o produto existe e está à venda. Para um
robô, a Shopee responde a qualquer endereço de produto, até de produto que não
existe. Toque em **Abrir** para ver. Ela também não prova a comissão: a
marcação mostra para qual ID de afiliado o link aponta, mas cliques e pedidos
só o relatório do painel de afiliados mostra.

Pelo terminal: `py -3.12 -m robo conferir https://s.shopee.com.br/…`.

## Primeira vez

1. No computador, abra **https://affiliate.shopee.com.br/open_api** com a conta
   de afiliada. Se o botão laranja **"Aplicar"** aparecer, clique: a tela mostra
   o **ID** e a **senha (token)**.
   - Se o botão não aparecer, a API ainda não foi liberada para a conta. Peça
     (é grátis) no formulário
     https://help.shopee.com.br/portal/webform/bbce78695c364ba18c9cbceb74ec9091
     e aguarde o e-mail da Shopee.
2. Preencha o arquivo `.env`, que já está criado na pasta, com
   `SHOPEE_APP_ID=` (o ID) e `SHOPEE_SECRET=` (a senha/token). O `.env` nunca
   vai para o Git.
3. Na tela, abra **Mais opções** → **Testar conexão com a Shopee**. O teste é
   uma lista de verificação: credencial, acesso, campos, geração do link e o
   link abrindo o produto. Se terminar em **TUDO CERTO**, use **Atualizar
   achados**.
4. Opcional (recomendado na 1ª semana): agende 3 atualizações por dia, sem
   janela:
   `powershell -NoProfile -ExecutionPolicy Bypass -File "W:\Robo Shopee\agendar.ps1"`
   (`-Horarios 07:30,12:30,20:00` muda os horários; `-Remover` desfaz). O
   script só mexe nas tarefas que ele mesmo criou e para antes de mexer em
   qualquer coisa se já existir outra tarefa com o mesmo nome. Se falhar no
   meio, devolve as tarefas antigas como estavam.

Sem credencial, o botão gera uma **demonstração** com produtos fictícios.

## O "De" só aparece quando é verdade

Decisão do dono (17/10/2026): o **De R$ X** sai **somente** quando o histórico do
próprio robô comprova a queda. O preço "de" informado pela Shopee nunca é usado,
porque muitas lojas inflam esse valor.

- **Desconto comprovado:** o robô já acompanhou o preço e viu a queda. A mensagem
  traz De/Por e o card mostra o -%.
- **Novidades:** produto bom, mas ainda sem histórico. A mensagem traz só o preço
  de agora.

**Na primeira semana** quase tudo cai em Novidades. O detector precisa de pelo
menos 3 dias distintos de preço, espalhados por alguns dias. Atualize **umas 3
vezes por dia** nessa semana; a partir da segunda, o "De/Por" passa a dominar.

## Só produtos muito bons

Para entrar, o produto precisa de:

- queda real ≥ 30% (ou desconto anunciado ≥ 30% enquanto não há histórico);
- nota ≥ 4,8 e ≥ 500 vendidos;
- preço entre R$ 12 e R$ 300 e comissão ≥ 3%;
- no máximo 5 por tag e 2 por loja, sem produtos repetidos.

Também ficam de fora:

- **desconto de vitrine:** preço de sempre, gangorra, "subiu antes de baixar",
  variação-isca;
- **NBCAL** (mamadeira, bico, chupeta, fórmula/leite infantil, papinha),
  falsificação e produtos proibidos;
- o que já foi sugerido nos últimos 5 dias, salvo se o preço cair mais 5%
  (selo **BAIXOU DE NOVO**).

Antes de gerar o link, o robô reconfere o preço na Shopee.

## Termômetro de tendência

O que mais vende não é o mesmo que o que está subindo agora. O robô guarda uma
**foto por dia** das vendas de cada produto acompanhado e compara:

- **parte do último mês:** vendas do último mês ÷ vendas totais. Parte alta
  indica produto novo ou acelerando;
- **1, 7 e 30 dias antes:** vendas do mês, vendas totais e avaliações por dia;
- **rótulo:**
  - **em alta:** vendas do mês 20% ou mais acima da foto de 7 dias antes;
  - **caindo:** 20% ou mais abaixo;
  - **estável:** entre um e outro;
  - **em alta (só pela parte do mês):** ainda sem a foto de 7 dias, mas com 40% ou mais
    das vendas no último mês;
  - **sem histórico:** nenhum dos casos acima.

Sem a API, os números vêm do painel de afiliados em faixas ("8 mil+"). O robô
guarda o piso de cada faixa, então tudo é aproximado e só compara o que foi
anotado; nada é estimado. Anotar não abre link nenhum, então não vira clique
no relatório dela.

```
py -3.12 -m robo tendencia --texto "item=ID mes=8mil+ total=10mil+ nota=4,9 avaliacoes=1,2mil"
py -3.12 -m robo tendencia               (relatório: do mais em alta ao que está caindo)
py -3.12 -m robo tendencia --itens ID,ID (só esses)
```

Uma linha por produto. `mes` são as vendas do último mês (cartão da busca),
`total` as vendas totais (detalhe da oferta). Anotar de novo no mesmo dia troca
a foto do dia.

## O nome do produto na mensagem

O título do vendedor vem cheio de "70% OFF", "frete grátis" e números. O nome
na mensagem usa **só palavras de um vocabulário do robô** (`robo/vocabulario.py`:
produtos, materiais, cores, características) e as palavras das tags. Número,
moeda e promessa do vendedor nunca entram. O card mostra o título original
completo, para conferência.

## Por linha de comando (opcional)

```
py -3.12 -m robo rodar        # atualiza com a conta (o mesmo que o botão)
py -3.12 -m robo diagnostico  # testa a conexão
py -3.12 -m robo demo         # demonstração com produtos fictícios
py -3.12 -m robo conferir LINK [LINK...]  # confere links gerados à mão (sem API)
```

Saídas em `saida/ultima/`: `achados.json`, `mensagens.txt`, `vitrine.html`,
`ofertas.csv`.

| Código de saída | O que aconteceu |
|---|---|
| 0 | tudo certo |
| 2 | problema de conta ou credencial (a mensagem diz qual) |
| 3 | a coleta falhou (rede ou Shopee fora); os achados anteriores foram mantidos |
| 4 | já havia outra atualização em andamento |
| 5 | `saida/ultima` ficou incompleta (arquivo aberto); a pasta datada está completa |

Detalhes em `saida/robo.log`.

## Ajustar o nicho

Tudo em `config/nicho.json`: termos de busca, palavras de cada tag, exclusões,
filtros e bloqueios.

## Testes e auditoria

```
py -3.12 -m unittest discover -s tests
```

Os 392 testes rodam sem internet. No computador de desenvolvimento, um gancho
`pre-commit` roda a suíte e barra commit com teste falhando. O histórico da auditoria externa
(Codex), a validação real na Shopee e os riscos aceitos estão em
[`docs/AUDITORIA.md`](docs/AUDITORIA.md).
