# 🪙 Garimpeiro de Promoções

A cada 10 minutos, o bot pesquisa as suas palavras-chave **direto na Shopee**, pela API oficial de afiliados.
Ele separa as ofertas com bom desconto e manda no **Telegram** e no **WhatsApp**, sempre com o **seu link de afiliado**:
quem comprar por ele gera comissão para você. Roda de graça no GitHub Actions, 24h.

```
Shopee (API de afiliados) ──► filtro (desconto mín. + preço máx.) ──► Telegram (+ botão "Mandar no WhatsApp")
                                                                   └─► WhatsApp (opcional)
```

---

## 1. Escolher o que garimpar
Edite o [config.yaml](config.yaml): palavras-chave, desconto mínimo, preço máximo e palavras bloqueadas.

## 2. Liberar a API de afiliados da Shopee
1. Entre no painel de afiliados: <https://affiliate.shopee.com.br>.
2. Procure a seção **Open API**. Normalmente fica no menu lateral ou no seu perfil.
3. Peça o acesso. A Shopee analisa o pedido, e isso pode levar alguns dias.
4. Depois de aprovado, copie o **App ID** e o **Secret** (ou "Senha").

## 3. Cadastrar os Secrets no GitHub
No repositório, vá em **Settings → Secrets and variables → Actions → New repository secret**:

| Name | Valor |
|---|---|
| `TELEGRAM_TOKEN` | token do @BotFather ✅ (já cadastrado) |
| `TELEGRAM_CHAT_IDS` | seu chat id ✅ (já cadastrado) |
| `SHOPEE_APP_ID` | App ID da Open API da Shopee |
| `SHOPEE_SECRET` | Secret da Open API da Shopee |

## 4. Rodar
Vá em **Actions → Garimpar promoções → Run workflow**.
Na primeira execução com a Shopee ligada, o bot só memoriza as ofertas atuais, para não encher seu chat.
Depois disso, ele manda só o que for novo, com os maiores descontos primeiro.
Se um produto que ele já mandou baixar mais de preço, ele avisa de novo.

---

## WhatsApp (opcional)
Cada mensagem no Telegram tem o botão **📲 Mandar no WhatsApp**, que abre o WhatsApp com a oferta pronta para encaminhar a um grupo.
Se quiser postar no WhatsApp de forma automática, cadastre os secrets de uma destas opções:
- **CallMeBot** (grátis, manda só para o seu número): `CALLMEBOT_PHONE` e `CALLMEBOT_APIKEY`
- **Whapi.cloud** (posta em grupos, tem teste grátis): `WHAPI_TOKEN` e `WHAPI_TO`
- **Evolution API** (você hospeda): `EVOLUTION_URL`, `EVOLUTION_APIKEY`, `EVOLUTION_INSTANCE` e `EVOLUTION_TO`

> ⚠️ Use um número secundário para automatizar o WhatsApp. Mandar muita mensagem automática pode fazer o WhatsApp banir o número.

## Testar no PC
```
pip install -r requirements.txt
python garimpeiro.py --teste
```
No PC, o bot lê as chaves das variáveis de ambiente `SHOPEE_APP_ID` e `SHOPEE_SECRET`.
