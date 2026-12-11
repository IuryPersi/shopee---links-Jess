# Guia rápido: Achadinhos de hoje

O robô confere os links da Shopee, separa os produtos bons e monta as mensagens
prontas para postar. Hoje ele funciona no **modo manual**: você escolhe os produtos
na Shopee e ele faz o resto. A busca 100% automática começa quando a Shopee
liberar a API da conta.

## Todo dia (uns 10 minutos)

1. **Abra o robô:** dois cliques em `PAINEL.bat`. Abre a tela *Achadinhos de hoje*
   no navegador. Deixe a janela preta aberta enquanto usa (fechar desliga o robô).
2. **Escolha os produtos na Shopee (no computador):** entre no
   [painel de afiliados](https://affiliate.shopee.com.br/) → **Oferta** →
   **Oferta de produto**. Escolha a categoria (ex.: Mãe e Bebê) e prefira os mais
   vendidos.
3. **Baixe os links:** marque os produtos, escolha o link **curto** e clique em
   **Obter link**. A Shopee baixa um arquivo `.csv`.
4. **Importe no robô:** clique em **📄 Importar arquivo da Shopee** e escolha esse
   arquivo. O robô mostra quantos ficaram **dentro do padrão** e põe esses na
   caixa (os mais vendidos primeiro, 10 por vez).
5. **Monte:** confira a caixa, marque a confirmação (nada de mamadeira, bico,
   chupeta, protetor de mamilo, copo de transição nem fórmula) e clique em
   **Montar postagens**. Espere o robô conferir os links (uns segundos por produto).
6. **Poste:** em cada resultado com ✓, **Copiar mensagem**. Com duas ou mais,
   **Copiar as N mensagens de hoje** copia todas.

**Errou o preço?** Monte o produto de novo com o preço certo: a mensagem nova troca a
antiga, e só ela pode ser copiada.

**Postar pelo celular:** cole as mensagens numa conversa sua no WhatsApp Web (ou
Telegram) e, no celular, copie de lá. No Instagram, marque **"parceria paga"**.
Antes de postar, confira o preço no app: pode ter mudado.

## Um produto avulso, achado no app

Copie o link do produto, gere o seu link em **Oferta → Link personalizado** e cole
na caixa do robô com o preço que está vendo:

```
https://s.shopee.com.br/AbC123 29,90
```

## O que o robô garante

- **Produto bom:** com os dados do arquivo da Shopee, só passa produto com 500 ou
  mais vendidos, nota 4,8 ou mais, preço de R$ 12 a R$ 300 e comissão de 3% ou
  mais. O que fica de fora aparece com o motivo.
- **Link certo e seu:** cada link é aberto na Shopee e tem de levar à página do
  produto com a **sua** marcação de afiliado. Link de outra pessoa é recusado.
- **NBCAL:** mamadeira, bico, chupeta, protetor de mamilo, copo de transição e
  fórmula são barrados.
- **Desconto de verdade:** o "De R$ X por R$ Y" só aparece quando o robô já viu o
  preço daquele produto em 3 dias diferentes (ao longo de 4 dias ou mais) e ele
  caiu de verdade. Na primeira semana, quase tudo sai só com "Por R$ Y": é normal.
  O "de" que a loja mostra nunca é usado.

## Quando aparecer um aviso

| Aviso | O que fazer |
|---|---|
| "link longo" | Na Shopee, escolha o link **curto** antes de **Obter link** e baixe de novo. |
| "não traz o preço" | Na caixa, troque **PREÇO** pelo preço de cada produto. |
| "tem variações de preço" | Monte esse à mão, com o preço da opção que for divulgar. |
| "é de outra conta de afiliado" | Gere o link na sua conta e monte de novo. |
| "Recarregue a página" | O arquivo mudou em outra aba: aperte F5 e confira a caixa. |
| "Falta dizer qual é a sua conta" / "informe a sua conta" | Cole um link seu (ou o número depois de `an_`) no campo do guia e salve. Sem isso o robô só anota preços. |
| "Trocada pela mensagem de…" | Você montou esse produto de novo: vale a mais nova. Se já postou a antiga com o preço errado, corrija o post. |
| "Esta mensagem não vale mais" | A página recarrega sozinha: monte de novo se for preciso. |

Se algo travar, feche a janela preta e abra o `PAINEL.bat` de novo.
