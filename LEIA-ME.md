# 🪙 Garimpeiro de Promoções

O bot lê feeds de promoções a cada 10 minutos, filtra pelas palavras que você escolheu
e manda as ofertas no **Telegram** e no **WhatsApp**. Ele roda de graça no GitHub Actions, 24h, com o PC desligado.

```
feeds RSS  ──►  filtro (palavras + preço máx)  ──►  Telegram (com botão "Mandar no WhatsApp")
                                                └─►  WhatsApp (CallMeBot / Whapi / Evolution)
```

---

## 1. Escolher o que garimpar
Edite o [config.yaml](config.yaml): palavras-chave, preço máximo e palavras que você quer bloquear.
Dá pra adicionar outros feeds RSS na lista `feeds`.

Para testar no PC sem enviar nada:
```
pip install -r requirements.txt
python garimpeiro.py --teste
```

## 2. Telegram (grátis, uns 3 minutos)
1. No Telegram, fale com o **@BotFather**, mande `/newbot` e siga os passos. Ele te dá um **token**.
2. Descubra o **chat id**, que é o lugar para onde o bot vai mandar as ofertas:
   - **Pra você:** mande um "oi" pro seu bot e abra `https://api.telegram.org/bot<TOKEN>/getUpdates`. O número em `"chat":{"id":...}` é o chat id.
   - **Grupo:** adicione o bot no grupo, mande uma mensagem lá e use o mesmo link (o id do grupo começa com `-`).
   - **Canal:** coloque o bot como administrador do canal e use `@nomedocanal` como id.
3. Dá pra mandar para vários lugares ao mesmo tempo: separe os ids por vírgula, por exemplo `123456,-100987654,@meucanal`.

Cada oferta chega com foto, preço e dois botões: **🛒 Ver oferta** e **📲 Mandar no WhatsApp**.
O segundo botão abre o WhatsApp com a mensagem pronta, aí é só escolher o grupo.

## 3. WhatsApp: escolha UMA opção (ou nenhuma)
O WhatsApp não tem API grátis e oficial para grupos. Estas são as alternativas:

| Opção | Custo | Manda para | Dificuldade |
|---|---|---|---|
| **A. CallMeBot** | grátis | só o **seu** número | fácil |
| **B. Whapi.cloud** | tem teste grátis, depois é pago | **grupos**, canais e números | fácil |
| **C. Evolution API** | grátis, mas você hospeda num servidor | **grupos** e números | difícil |
| *Botão do Telegram* | grátis | qualquer grupo, com 1 toque seu | nenhuma |

- **A. CallMeBot:** adicione o número que aparece em <https://www.callmebot.com/blog/free-api-whatsapp-messages/> nos contatos e mande a mensagem de ativação que o site indica. Você recebe uma apikey.
  Secrets: `CALLMEBOT_PHONE` (ex.: `5511999998888`) e `CALLMEBOT_APIKEY`.
- **B. Whapi.cloud:** crie a conta, conecte seu WhatsApp pelo QR code e copie o token.
  Secrets: `WHAPI_TOKEN` e `WHAPI_TO` (ex.: `5511999998888` ou o id de um grupo, `120363xxxx@g.us`, que aparece no painel deles).
- **C. Evolution API:** secrets `EVOLUTION_URL`, `EVOLUTION_APIKEY`, `EVOLUTION_INSTANCE` e `EVOLUTION_TO`.

> ⚠️ Use um número secundário para automatizar o WhatsApp. Mandar muita mensagem automática pode fazer o WhatsApp banir o número.

## 4. Colocar para rodar 24h no GitHub
1. Crie uma conta em <https://github.com> e um repositório novo (pode ser **privado**).
2. Envie para ele todos os arquivos desta pasta, **incluindo a pasta `.github`**.
   - Pelo site: **Add file → Upload files**. Arraste tudo. Se a pasta `.github` não for junto, crie o arquivo `.github/workflows/garimpar.yml` pelo botão **Add file → Create new file** e cole o conteúdo.
3. No repositório, vá em **Settings → Secrets and variables → Actions → New repository secret** e crie:
   - `TELEGRAM_TOKEN`
   - `TELEGRAM_CHAT_IDS`
   - e os secrets da opção de WhatsApp que você escolheu
4. Abra a aba **Actions**, clique em **Garimpar promoções** e depois em **Run workflow**.

Na **primeira execução** o bot só memoriza as ofertas que já estão no feed e não manda nada, para não encher seu chat.
A partir daí ele só avisa o que for novo.

## Dicas
- Para mudar as palavras, é só editar o `config.yaml` no próprio site do GitHub (ícone de lápis).
- Para mudar a frequência, edite o `cron` no `garimpar.yml`. O mínimo é 5 minutos, e o GitHub costuma atrasar alguns minutos.
- Se algo der errado, veja o log em **Actions → clique na execução**.
