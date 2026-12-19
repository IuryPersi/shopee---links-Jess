# Auditoria externa (Codex) — histórico

Auditor: Codex CLI (OpenAI), em modo somente leitura, adversarial. Mais 4 analistas
(engenharia, curadoria, jurídico e produto) na 1ª rodada, em 17/10/2026.

**Resultado:**

- **Curadoria, preço e mensagem:** **APROVADO** na 32ª rodada (17/10/2026).
- **Conferência dos links e agendador** (novos em 19/10): **RESSALVAS sem nenhum
  problema novo** na 37ª e na 38ª rodadas (19/10/2026). Nas palavras do auditor,
  "não identifiquei caminho concreto de bloqueio". As ressalvas dependem de
  coisas fora do código (ver *Riscos aceitos*).
- **Conferir links** (novo em 20/10): **RESSALVAS sem nenhum problema novo** na
  42ª rodada (20/10/2026). O auditor diz que não identificou "novo caminho
  concreto de selo indevido, SSRF, falha no painel ou regressão da rodada".
  Ressalvas: a suíte não foi executada pelo auditor, e falta o teste real com
  links da conta da afiliada (é para isso que a ferramenta existe).

## Por fase

| Rodadas | Tema | O que mudou |
|---|---|---|
| 1–6 | Detector de desconto falso | Preço por dia, promoção vigente fora da referência, cobertura real, piso = 2º menor preço diário, menor leitura da rodada conta. **Lógica de preço fechada na 7ª.** |
| 7–24 | Alegações no título do vendedor ("70% OFF", "19 no crédito"...) | Listas de proibidos, NFKC, texto compacto, analisador de números. Cada rodada achava uma grafia nova. |
| 25–26 | Garantia estrutural | Nenhum número do vendedor no nome publicado; numeral = qualquer caractere numérico do Unicode. |
| 27–28 | Vocabulário de PERMITIDOS | O nome publicado só usa palavras de `robo/vocabulario.py` e das tags. Fechou por construção o que 27 rodadas de lista de proibidos não fecharam. |
| 29 | Painel local | **RESSALVAS** (garantia "se sustenta"): Referer por prefixo, clickjacking e corrida na reserva. Corrigido. |
| 30–31 | Tela única do dia a dia | Preço de produto com variações ("a partir de", "opção mais barata") e avisos de conferência no card. |
| 32 | — | **APROVADO**, sem bloqueio nem regressão. |
| 33 | Conferência dos links + agendador (novos, 19/10) | **REPROVADO** (7): ID por trecho de número, selo antes de o destino abrir, endereço malformado derrubava, "error" em qualquer caminho, HTTPS/porta nos saltos, agendador apagava antes de validar, diagnóstico dizia "TUDO CERTO" sem conferir. Corrigido. |
| 34 | Mesma área | **REPROVADO** (4): selo vinha de endereço do meio do caminho, `?itemid=` em qualquer página, ID "²"/4.301 dígitos derrubava a rodada, marca do agendador lida como curinga do `-like`. Corrigido: vale a página FINAL (outro produto = fora), só caminho de página de produto, IDs ASCII limitados, conferência nunca levanta exceção, prazo total por link, comparação literal da marca, horários com vírgula e colisão de nome checada antes. `tests/test_agendar.py` roda o script de verdade com as tarefas do Windows simuladas. |
| 35 | Mesma área | **REPROVADO** (3): link inicial com `\` ganhava selo (no navegador vira `/`), "à" recusado (o byte A0 do UTF-8 parecia espaço), agendador sem volta atrás se falhasse no meio; risco: diagnóstico sem prazo duro. Corrigido: todo endereço avaliado tem de ser ASCII visível sem `\`, checagem nos bytes, nome do produto só com caracteres de caminho (sem `%2F`/`%5C`), agendador com cópia XML e devolução, diagnóstico com prazo duro e conferência que pausa se a Shopee parar de responder. |
| 36 | Mesma área | **REPROVADO** (2): `Location: ///product/...` o Python juntava no host atual e o navegador lê o host `product` (selo falso); volta atrás do agendador dizia "nada mudou" mesmo quando a remoção compensatória falhava. Corrigido: só duas formas aceitas, as que os dois leem igual (absoluta limpa `https://host[:443]/...` e caminho com uma barra no começo), sem `.`/`..` (nem `%2e`) no caminho; cada passo da volta atrás é conferido e a mensagem diz o que ficou. |
| 37 | Mesma área | **RESSALVAS**, nenhum problema novo. Riscos: suíte não executada pelo auditor, compatibilidade real com a Shopee, linha presa. |
| 38 | Mesma área, com o ensaio real abaixo | **RESSALVAS**, nenhum problema novo: "o ensaio relatado reduz o risco de incompatibilidade". Falta só o link de produto da conta da afiliada. |
| 39 | "Conferir links" (novo, 20/10): links gerados à mão no painel de afiliados | **REPROVADO** (1): endereço de produto inventado com `utm_medium=affiliates&utm_source=an_1` escrito à mão ganhava ✓ e "Abre [nome]". Corrigido: só conta a marcação que a **Shopee** põe depois de redirecionar (marcação escrita no link colado = aviso); textos dizem "endereço do produto" e "nome no endereço", nunca existência nem comissão; prazo por conexão no painel. |
| 40 | Mesma área | **REPROVADO** (1): resultado salvo pela versão anterior (sem os campos novos) ainda ganhava ✓ na tela. Corrigido: `conferencia.json` tem versão e a tela só mostra a atual; o ✓ exige TODAS as provas explícitas (redirecionou, sem marcação escrita, ID `an_<dígitos>` válido); prazo TOTAL para o formulário chegar. |
| 41 | Mesma área | **REPROVADO** (1): na página que não é de produto, a frase "A Shopee pôs a marcação de afiliado" aceitava `utm_medium=affiliates` sem o ID. Corrigido: toda frase que afirma a marcação passa pela mesma prova (`_marcacao_da_shopee`), checada por um teste que cruza todas as combinações de campos; teste de envio "pingado" prova o prazo total. |
| 42 | Mesma área | **RESSALVAS**, nenhum problema novo. Riscos: suíte e teste pingado não executados pelo auditor (sem Python no ambiente dele); falta o link de produto real da conta. |
| 43 | Abertura do painel (PAINEL.bat, 20/10) | **APROVADO**, nenhum problema novo. Navegador só abre com o painel escutando; porta exclusiva no Windows (o padrão deixava dois painéis na mesma porta); segundo clique só reabre a tela. Riscos aceitos: o "painel já aberto" é reconhecido pelo texto da página (só importa se outro programa ocupar a porta 8031 deste computador). |

## Montar postagem (26/10/2026) — rodadas 44 a 61

Modo manual enquanto a Open API não é liberada: a pessoa cola o link gerado no
Link personalizado e o preço, e o robô monta a mensagem conferida.

| Rodadas | O que o auditor achou | O que mudou |
|---|---|---|
| 44–47 | NBCAL escapava por corte do nome, palavra grudada, diminutivo ("Chupetinha"), plural grudado ("bicoslatex") | bloqueio lê o nome inteiro, em pedaços (separa maiúscula e número, singular), radical dos termos, registro salvo assinado (HMAC local) |
| 48–53 | títulos REAIS de loja escapavam (Avent, Lillo, NUK, protetor de seios, copo/caneca de treinamento) ou eram barrados à toa (bico de pato, porta-mamadeira, roupa) | regras por combinação (bico/protetor/copo + contexto, com exceções), trava por raiz e por marca no manual, confirmação humana obrigatória |
| 54 | copo de transição real sem palavra de bebê passava na tag cozinha | **confirmação obrigatória em toda tag** |
| 55–61 | **nenhum problema bloqueante** (7 rodadas seguidas); só casos de fronteira de escova de mamadeira na rodada automática | política explícita **"na dúvida, barrar"** nos acessórios |

**Lição registrada (de novo):** nenhuma lista de palavras cobre todo título da
Shopee. O que fechou foi a combinação: travas automáticas no máximo do possível,
mais a **confirmação humana** em toda postagem manual, que nunca libera o que as
travas barraram.

**Riscos aceitos:** algumas escovas e acessórios legítimos de mamadeira ficam de
fora da rodada automática (lado seguro). A confirmação é uma declaração da pessoa,
não uma prova do conteúdo do produto. O "link conferido" prova o redirecionamento
e a marcação de afiliado, não a existência do produto.

## Montar postagens em lote + De/Por pelas anotações (23/11/2026) — rodadas 62 a 66

Ainda sem a Open API: vários produtos de uma vez (até 10, um por linha), preço de
cada um anotado numa tabela própria (`precos_anotados`) e "De R$ X por R$ Y" quando
as anotações comprovam a queda com o mesmo detector da rodada automática. Mais o
botão **Copiar as N mensagens de hoje**.

| Rodada | O que o auditor achou | O que mudou |
|---|---|---|
| 62 | **REPROVADO** (5): separador escondido (tabulação vertical, U+2028) cortava "Kit Mamadeira" em duas linhas; número antes do link virava preço; mudar a data no arquivo punha postagem antiga na lista do dia; queda de 70,001% passava arredondada; preço com 4.301 dígitos derrubava o lote | só `\n` separa produtos e o resto vira espaço (invisíveis somem); antes do link só numeração; `quando` e `ordem` assinados (lista `assinados`); limite de 70% com os mesmos valores da mensagem; preço acima de 40 caracteres recusado |
| 63 | **REPROVADO** (2): corrigir um preço perto da meia-noite contava o dia que a própria correção apagava; "R$ 1 299,90" virava R$ 1,00 | histórico lido sem as anotações que a de agora substitui, no mesmo instante; número logo depois do preço = erro |
| 64 | **REPROVADO** (2): "R$ 1 299,90," (com vírgula) escapava; ID de produto acima de 2^63 derrubava o lote no SQLite | qualquer coisa que comece por número depois do preço = erro; ID fora da faixa recusado e falha de um produto vira erro só da linha |
| 65 | **REPROVADO** (1): "R$ 1 . 299,90" (ponto solto) escapava | o resto inteiro da linha depois do preço é conferido |
| 66 | **APROVADO**, nenhum problema novo | — |

**Riscos aceitos:** o "De" vem dos preços que a própria afiliada digitou (com link
conferido); o robô aplica as regras rígidas do detector e recusa queda acima de 70%,
mas não prova que ela digitou certo. Por isso a tela pede para conferir o preço no
app. Nome de produto que comece por número logo depois do preço é recusado (lado seguro).

## Modo manual usável: importar o arquivo da Shopee, conta dela e demonstração fora da tela (27/11/2026) — rodadas 67 a 75

O dono perguntou se dava para rodar, como pegar os links, de quanto em quanto tempo e se as
ofertas eram válidas. Achado na revisão: a tela abria por padrão a **demonstração**, com 11
produtos inventados e botões "Copiar mensagem" de links falsos. Mudou:

- **Modo manual** como tela padrão sem a API: guia "Como pegar os links e escolher bons
  produtos" e Montar postagens. A demonstração só aparece quando pedida, com faixa de aviso e
  **nada copiável** (tela, vitrine, mensagens, legendas e planilha da demo).
- **Importar o arquivo da Shopee** (Oferta de produto → Obter link, `.csv`): colunas
  reconhecidas em inglês/português ou o link curto pelo conteúdo; o mesmo padrão da busca
  automática (vendas, nota, faixa de preço, comissão) com os dados do arquivo; NBCAL em todo o
  texto da linha; aprovados (os mais vendidos primeiro) vão para a caixa, 10 por leva.
- **Conta dela** (`dados/conta.json`, fora do Git): link com a marcação de outra conta é recusado,
  inclusive postagens salvas antes de configurar.

| Rodada | O que o auditor achou | O que mudou |
|---|---|---|
| 67 | **REPROVADO** (7): célula cortada antes do NBCAL; vitrine antiga da demo copiável; "0,5" em coluna (%) virava 50%; máximo ilegível ignorado; preço negativo aceito; aba antiga marcava a leva de outra; relatório malformado derrubava a tela | sem corte (linha gigante recusada); demo sem nada copiável em todas as saídas; unidade da coluna; gramática exata de preço; importação com `id` + leva; relatório normalizado |
| 68 | **REPROVADO** (4): comissão 0 "ambígua"; faixa no máximo; descartar sem conferir a leva; inteiro gigante no JSON | zero é zero; máximo é um valor; descartar exige id + leva; `numero_seguro` |
| 69 | **REPROVADO** (3): segunda coluna de nome/preço ignorada; "(%)" não reconhecido; "0.499k" virava 499 mil | todas as colunas de cada campo; "%" é unidade; vendas com multiplicador em decimal |
| 70 | **REPROVADO** (3): texto junto do link escapava do NBCAL; duas colunas de link sem cabeçalho; relatório salvo limpava o nome antes do NBCAL | célula de link = só o link; todas as colunas candidatas; relatório **assinado** (HMAC local) + NBCAL de novo no nome inteiro |
| 71 | **REPROVADO** (2): coluna de máximo sem coluna de preço; postagem antiga de outra conta copiável | máximo conferido sempre; conta conferida também nas postagens salvas |
| 72 | **REPROVADO** (3): contexto NBCAL entre colunas; ID do arquivo não comparado ao produto do link; revalidação com nome cortado | NBCAL no conjunto da linha; `--esperados` (link → ID) recusa outro produto; textos inteiros guardados |
| 73 | **REPROVADO** (1): aba antiga montava sem conferir o produto esperado | vínculo de importação que não confere recusa o lote |
| 74 | **APROVADO COM RESSALVAS**, nenhum achado novo (ressalva: o auditor não tem Python) | — |
| 75 | **APROVADO COM RESSALVAS** numa leitura nova e completa: "não identifiquei caminho concreto que viole as decisões do dono" | — |

**Validação real (27/11/2026):** numa cópia isolada (sem os dados dela), um navegador real
importou o arquivo pelo botão (UTF-8 e Windows-1252), mostrou o relatório, montou e conferiu os
links na Shopee real (o link da loja dela foi recusado por não ser de produto, com a marcação
an_ dela reconhecida). Celular: a tela cabe em 390 px.

**Riscos aceitos:** as colunas do arquivo do Brasil não estão documentadas (só "Offer Link"); a
leitura é tolerante e mostra o que entendeu, e o que faltar vira aviso. O primeiro arquivo real
dela confirma os nomes. Produto com variações de preço fica de fora da importação (monta à mão).

## Pronto para rodar todo dia (30/11/2026) — rodadas 76 a 81

Revisão do caminho do dia a dia para deixar o robô pronto e completo: link curto, conta
informada pela tela, Python em outros computadores e guia de uma página (`GUIA_RAPIDO.md`).

| Rodada | O que o auditor achou | O que mudou |
|---|---|---|
| 76 | **REPROVADO** (1): extrair o ID de um link colado por expressão regular aceitava fragmento (`#…an_222`) e texto solto | o link é lido como endereço: consulta com um único `utm_source=an_<número>` |
| 77 | **REPROVADO** (1): `https://example.com\@shopee.com.br/…` passava como Shopee | `endereco_seguro` (o mesmo dos links) antes de ler a consulta |
| 78 | **REPROVADO** (1): trocar a conta no meio de uma montagem deixava a mensagem da conta anterior copiável no registro técnico | troca bloqueada com ação rodando; o texto da mensagem só vai para um terminal de verdade |
| 79 | **REPROVADO** (2): sem conta, qualquer afiliado gerava mensagem; aba antiga copiava mensagem que deixou de valer | montar exige a conta (anotar continua livre); os botões pedem o texto ao robô no clique, que revalida assinatura, regras e conta |
| 80 | **APROVADO COM RESSALVAS**, nenhum achado novo | — |
| 81 | **APROVADO COM RESSALVAS** numa leitura nova e completa: nenhum novo defeito com caminho concreto | — |

Também nesta etapa: **link longo** no arquivo da Shopee é recusado já na importação, com o que
fazer (antes, um arquivo inteiro de links longos passaria e falharia todo na montagem);
`PAINEL.bat`/`RODAR.bat` acham o Python 3.12 ou 3.11 (ou explicam como instalar). A suíte passa
em 3.12 e 3.11. Na tela real (`PAINEL.bat` deste computador): modo manual, conta reconhecida,
nenhum produto fictício. Num navegador real: o botão copia a mensagem certa, e a aba velha
(depois de trocar a conta) não copia, avisa e recarrega.

## Primeiro uso real: formato novo do link curto (30/11/2026) — rodada 82

O dono pediu que os links fossem gerados por nós, não pela afiliada. Com o OK dele, os 10 primeiros
(5 de enxoval de bebê, 5 de maternidade) foram gerados no painel de afiliados **dela** (Oferta de
produto → Obter link), escolhidos por nota 4,8+, vendas, faixa de preço e comissão. O robô recusou
**todos**: o link curto passou a terminar em `https://shopee.com.br/opaanlp/<loja>/<item>` (com a
marcação de afiliado certa), um endereço que ele não conhecia. Num navegador real, essa página vai
sozinha para `/product/<loja>/<item>` do mesmo produto. Mudou: `/opaanlp/<loja>/<item>` é o terceiro
formato de página de produto, com as mesmas regras (só o caminho, IDs exatos). Depois do conserto, os
10 montaram, cada um com o ID do produto escolhido (`--esperados`) e a marcação da conta dela.

| Rodada | O que o auditor achou | O que mudou |
|---|---|---|
| 82 | **APROVADO**: nenhum defeito nem trava enfraquecida; sugeriu casos de teste a mais para o formato novo (escapes, ID zero, limite de 20 dígitos, item esperado diferente, marcação escrita no link colado, sem a confirmação) | os casos sugeridos viraram teste |

## Nomes de cozinha que perdiam a palavra principal (11/12/2026) — rodadas 83 a 85

Numa seleção real de cozinha, três nomes perderam a palavra principal porque ela não estava no
vocabulário permitido. O suporte de ovos só passava como "Organizador para Geladeira". "Escorredor de
Louça" virava "Produto", porque sobrava uma palavra só. "Tábua de Corte" virava "Tábua de Aço Inox".

Mudou:
- **"ovo"** entrou no vocabulário e vale sempre.
- **"louca" e "corte"** também entraram, mas têm duplo sentido. Sem acento, "louça" e "louca" (gíria:
  "promoção louca") são a mesma forma, e "corte" também é "corte de preço". Por isso ficam em
  `SO_DEPOIS_DE`: só saem no nome como palavra sozinha, sem hífen nem barra, logo depois de
  "<produto> de" ("Escorredor de Louça", "Tábua de Corte"). Soltas, saem do nome.

| Rodada | O que o auditor achou | O que mudou |
|---|---|---|
| 83 | **REPROVADO**: hífen e barra contornavam a regra ("Kit Potes-louca" publicava "Potes-louca"); faltavam testes de compostos, pontuação, Unicode, outros conectores, repetição e um teste de propriedade do contexto | a checagem passou a olhar cada parte do token; testes desses casos e teste de propriedade com 3.000 títulos ao acaso |
| 84 | **REPROVADO**: separador numa ponta ainda escapava ("/louca", "louca-", "/cortes/" contavam como uma parte só), e o teste de propriedade tinha a mesma lacuna | qualquer hífen ou barra no token tira a palavra de duplo sentido; o teste de propriedade exige direto que ela saia sem hífen nem barra |
| 85 | **APROVADO**: sem achados; os escapes das rodadas 83 e 84 estão fechados e cobertos por teste, sem regressão nos compostos comuns nem na garantia de pertença | — |

## Termômetro de tendência (11/12/2026) — rodadas 86 e 87

A dona do perfil pediu que o robô passe a achar o que está subindo agora, e não só o que já vendeu muito. Ficou
assim:
- **Foto diária:** o robô guarda uma foto por dia das vendas de cada produto acompanhado, numa tabela nova
  (`vendas_anotadas`): vendas do último mês, vendas totais, avaliações e nota.
- **Comando `tendencia`:** anota a foto de hoje e mostra um relatório. O relatório traz a parte das vendas que
  caiu no último mês, a comparação com 1, 7 e 30 dias antes e um rótulo: em alta, estável, caindo, em alta (só
  pela parte do mês) ou sem histórico.
- **Números aproximados:** sem a API, o painel de afiliados mostra faixas ("8 mil+"), e o robô guarda o piso de
  cada uma. Nada é estimado nem tirado de fora, e anotar não abre link.

| Rodada | O que o auditor achou | O que mudou |
|---|---|---|
| 86 | **REPROVADO** com 4 achados médios e 1 baixo: `--itens` aceitava ID além do inteiro do SQLite (quebrava a consulta); Unicode virava número pela normalização ("８mil", "²mil"); o relatório dizia "7 dias" quando a foto comparada era de 12; a evolução das vendas totais não aparecia; "mes=8 mil+" (com espaço) era recusado | ID conferido com `item_valido`; o texto original só pode ter algarismos e letras ASCII (e o til de milhão), conferido antes de normalizar; o relatório mostra a data e os dias reais e o total; a linha é lida por "chave=valor até a próxima chave"; testes de cada caso |
| 87 | **APROVADO**: os cinco achados da 86 resolvidos, sem efeito colateral; sugeriu testar chave repetida com outra caixa, lixo entre dois campos e "=" depois de um valor | os casos sugeridos viraram teste |

## Preço corrigido troca a mensagem antiga (11/12/2026) — rodadas 88 e 89

Num uso real, uma mensagem saiu com o preço de outra opção do mesmo anúncio. Montar o produto de novo com o
preço certo não bastava: a mensagem errada continuava no painel, e o botão **Copiar as N mensagens de hoje**
levava as duas.

Agora, de cada produto, manda a mensagem **mais nova** (pela ordem assinada, não pela posição no arquivo):
- sai a antiga que diz **outra coisa** (preço, "De" ou nome), de hoje ou de outro dia, com qualquer link;
- sai a antiga com o **mesmo link** de uma mais nova (foi refeita);
- quando a **única diferença é o link**, as duas valem (um link para cada canal);
- só uma mensagem pronta e conferida troca outra. Registro alterado, de outra conta, que falhou ou que só
  anotou o preço não tira nenhuma.

A antiga fica no painel como "Trocada pela mensagem de…", sem botão de copiar. Se as duas são do mesmo dia e o
preço mudou, o cartão lembra de corrigir o que já foi postado. Uma aba antiga também não copia mais a errada.

| Rodada | O que o auditor achou | O que mudou |
|---|---|---|
| 88 | **APROVADO COM RESSALVAS**: nenhuma regressão na regra nova. Um `postagens.json` estragado (número ou texto no lugar de lista) derrubava a página e os botões de copiar, e isso já era assim antes; faltavam testes de registros antigos entre si, de empate na ordem e de produto sem ID | campo que não é lista vira lista vazia na tela e na gravação (a leva nova não se perde); testes de cada caso; um ID de produto grande demais para o banco continua identificando o produto |
| 89 | **APROVADO COM RESSALVAS**: as duas ressalvas da 88 resolvidas, sem regressão na troca. Um caso antigo a mais no arquivo estragado: meio caractere (`"\ud800"`), que o UTF-8 recusa, derrubava a página e a gravação | a tela e a gravação trocam esse caractere por "?"; teste dos dois casos |

## Nomes da primeira busca pela API (12/12/2026) — rodada 90

Na primeira busca automática pela Open API (11/12), 3 dos 18 achados saíram com o nome ruim:
- dois viraram só "Produto";
- um sutiã virou "Sutia e Liso de Alta Confortavel": o conector costurava pedaços distantes do título.

Mudou:
- **Conector:** só fica se a palavra logo depois dele no título também ficou, e se já há palavra antes. Antes
  bastava haver palavra permitida dos dois lados depois do filtro. Exemplo fictício: "Bolsa Pequena de Zork
  Impermeável" virava "Bolsa Pequena de Impermeável" e agora vira "Bolsa Pequena Impermeável".
- **Vocabulário:** entraram palavras descritivas que faltavam (atividades, musical, piano, ginásio, bojo, aro, ombro,
  tiracolo, robe, detergente, utilidades domésticas...) e o conector "que", para "Tomara que Caia".
- **Corte no limite:** o nome cortado em 70 caracteres nunca termina em conector ("...Interativo e…").
- **Nome que vira "Produto":** a oferta não é escolhida, e a reserva da tag entra no lugar. Em 4.150 títulos reais
  da busca, 417 ainda viram "Produto" (eram 450), quase todos porque o detector de alegação corta o título no
  primeiro número com vírgula ou "x" ("Tapete 2,00 x 1,50..."). O detector não foi mexido.
- **Preço com opções:** "A partir de R$ X" em vez de "Por a partir de R$ X".

O Codex rodou com o modelo `gpt-5.6-sol` e com o diff colado no pedido. O sandbox dele no Windows não roda comandos
nesta máquina, e o modelo do config pede uma versão mais nova do Codex.

| Rodada | O que o auditor achou | O que mudou |
|---|---|---|
| 90 | **APROVADO COM RESSALVAS**, sem regressão nas garantias (conector só entre palavras permitidas, nunca duas seguidas nem na ponta; "louça"/"corte" mantidos; "que" e as palavras novas sem caminho para preço ou promessa). Faltava teste da rodada inteira com o nome virando "Produto" só na reconferência; com limite pequeno, tirar o conector final podia deixar uma palavra só | teste da rodada com troca de título na reconferência (motivo contado e reserva no lugar); depois do corte, menos de 2 palavras dá "Produto" |
| 91 | **APROVADO COM RESSALVAS**: as duas da 90 resolvidas. Borda exata: o corte jogava fora a palavra inteira quando o limite caía bem no fim dela ("Tapete Infantil Musical", limite 15, dava "Produto") | se o caractere depois do limite é espaço, a palavra fica; testes de borda (limites 20, 15 e 14). Entraram também palavras de cozinha: seladora, selador, embalagem(ns), bacia, legume(s), modulares |
| 92 | **APROVADO**: borda resolvida sem efeito colateral (sem espaço nem conector no fim, sem nome vazio); palavras novas só descritivas | — |

## Vocabulário e filtros da curadoria da Jess (13 a 19/12/2026) — rodadas 93 e 94

Entraram depois da rodada 92, com as entregas diárias para a dona do perfil:
- **Vocabulário:** palavras descritivas de cozinha, moda, beleza e decoração (torneira, balança, pantalona, canelado, labial,
  espelhado, cushion, sérum, iluminador, pó, carimbo, olhos, natal, guirlanda...). Nenhuma promete preço, grátis ou resultado.
- **Inicial maiúscula acentuada:** "Óleo Capilar" virava "Produto", porque a letra acentuada era comparada sem passar para
  minúscula.
- **Filtros (`config/nicho.json`):** o pedido dela de 15/12 — desconto 40%+, nota 4,7+, 1.000+ vendidos.

| Rodada | O que o auditor achou | O que mudou |
|---|---|---|
| 93 | **REPROVADO**: "pó" entrou sem trava e "Pó Branco" seria publicado (duplo sentido). Marca de acento solta (texto "zalgo") ainda passava por `unicodedata.combining`; faltavam testes negativos; o comentário do `nicho.json` ainda falava em 30%/4,8/500 | "pó" só vale logo antes de "facial"/"compacto(a)" (`SO_ANTES_DE`), nunca em composto, e o corte no limite também tira "Pó" do fim; "pós" segue sendo palavra própria ("Pós-Parto"); marca de acento solta é recusada; comentário atualizado; teste da rodada |
| 94 | **APROVADO**: os três pontos resolvidos sem regressão; NFKC/NFC recompõe entrada decomposta e o português continua valendo. Detalhe editorial: a data de revisão do comentário | data de revisão atualizada |

## Validação real na Shopee (19/10/2026)

Feita com o próprio código do robô (`robo/links.py`), sem a conta da afiliada:

| Endereço | O que a Shopee fez | Veredito do robô |
|---|---|---|
| link curto público de cupons (`s.shopee.com.br/…`) | 301 na forma absoluta `https://shopee.com.br/m/…` e 200 | aceito; página de campanha = sem selo |
| link curto inexistente | 301 para `https://shope.ee/error_page`, que responde 200 | quebrado (fica de fora) |
| `https://shopee.com.br/product/1/1`, item 1 | 200 | ok (selo) |
| `https://shopee.com.br/product/1/2`, item 1 | 200 | quebrado: abre outro produto |
| `https://shopee.com.br/` | 200 | sem selo |

API da Shopee (`open-api.affiliate.shopee.com.br/graphql`): com credencial falsa
respondeu o erro 10035 ("sem acesso"), o que confirma o endereço, o formato da
assinatura e a leitura dos erros.

**Validado em 30/11/2026 (modo manual):** 10 links de afiliado de produto da conta
dela, gerados no painel de afiliados, levam ao produto certo com a marcação dela
(ver a rodada 82). **Ainda não validado:** a Open API, que segue sem liberação. O
primeiro "Testar conexão" faz essa prova: busca 3 produtos, gera 1 link de afiliado
e confere se ele abre a página do produto; só diz **TUDO CERTO** se abrir.

## Lição registrada

Para texto livre (título de vendedor), lista de **proibidos** nunca fecha: sempre
existe uma grafia nova. O que fecha é lista de **permitidos** (vocabulário) mais
uma garantia simples de verificar (nenhum número do vendedor). Os testes de
propriedade (3.000 títulos hostis aleatórios) checam essa garantia, não casos
isolados.

## Riscos aceitos (não bloqueiam)

- **Corte excessivo:** o nome publicado perde números e palavras fora do
  vocabulário. Exemplo: "Kit 6 Caixas" vira "Kit Caixas". O card mostra o
  título original para conferência.
- **Fase 1 não publica nada sozinha:** a dona do perfil revisa cada card antes de
  copiar a mensagem.
- **Suíte não executada pelo auditor:** o sandbox dele não tem Python. A suíte
  (212 testes) roda localmente antes de cada commit, travada pelo gancho
  `pre-commit`.
- **Selo dos links ≠ produto existe:** para um robô, qualquer página de produto
  da Shopee responde 200 (é um app de página única), até a de produto que não
  existe (teste real de 19/10). O selo afirma só que o link leva à página do
  produto certo; a existência quem confirma é a API, na mesma rodada.
- **Linha presa na conferência:** o prazo duro libera a rodada, mas não mata a
  linha que ficou esperando a rede. Ela é *daemon*: morre quando o processo da
  rodada termina, e cada rodada é um processo próprio (painel e Agendador
  chamam `python -m robo rodar`). Só um servidor que mande bytes devagar, sem
  parar, a mantém viva até lá; depois de 3 falhas seguidas a conferência pausa.
- **Forma de endereço estranha = quebrado:** se a Shopee um dia redirecionar com
  uma forma fora das duas aceitas, os links somem da tela em vez de ganhar selo.
  O "Testar conexão" mostra isso no passo 6, com o caminho do link.
- **Página de produto em formato novo = sem selo:** o selo vale para três formatos
  de página de produto (`/product/<loja>/<item>`, `…-i.<loja>.<item>` e, desde
  30/11/2026, `/opaanlp/<loja>/<item>`). Se a Shopee levar o link a outro formato,
  ele fica sem selo e o robô não monta a mensagem; o "Montar postagens" diz em que
  endereço o link chegou. Foi assim que o `/opaanlp/` apareceu.
