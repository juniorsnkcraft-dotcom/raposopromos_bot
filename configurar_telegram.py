"""
Assistente do Telegram: confere o token, descobre o chat id e manda uma mensagem de teste.
Rode no terminal:  python configurar_telegram.py
"""

import getpass
import sys

import requests


def api(token, metodo, **params):
    r = requests.post(f"https://api.telegram.org/bot{token}/{metodo}", data=params, timeout=20)
    return r.json()


def main():
    print("=== Assistente do Telegram ===\n")
    token = getpass.getpass("Cole o token do @BotFather (não vai aparecer na tela) e aperte Enter: ").strip()

    eu = api(token, "getMe")
    if not eu.get("ok"):
        print("\n❌ Token inválido. Copie de novo do @BotFather (é algo como 123456:ABC-xyz...).")
        sys.exit(1)
    nome = eu["result"]["username"]
    print(f"\n✅ Token certo! Seu bot é o @{nome}")
    print(f"   Link dele: https://t.me/{nome}\n")

    print("Agora, no Telegram:")
    print(f"  • pra receber no privado: abra https://t.me/{nome}, toque em INICIAR e mande 'oi'")
    print("  • pra um grupo: adicione o bot no grupo e mande uma mensagem lá")
    print("  • pra um canal: coloque o bot como ADMIN do canal e poste algo lá")
    input("\nFez isso? Aperte Enter...")

    upd = api(token, "getUpdates")
    chats = {}
    for u in upd.get("result", []):
        msg = u.get("message") or u.get("channel_post") or u.get("my_chat_member") or {}
        chat = msg.get("chat")
        if chat:
            titulo = chat.get("title") or chat.get("first_name") or chat.get("username") or "?"
            chats[chat["id"]] = f"{titulo} ({chat['type']})"

    if not chats:
        print("\n⚠️  Não achei nenhuma mensagem. Mande um 'oi' pro bot e rode este script de novo.")
        sys.exit(1)

    print("\nChats encontrados:")
    for cid, desc in chats.items():
        print(f"  {cid}  →  {desc}")

    for cid, desc in chats.items():
        r = api(token, "sendMessage", chat_id=cid,
                text="🪙 Garimpeiro conectado! As promoções vão chegar aqui.")
        print(f"  {'✅ teste enviado' if r.get('ok') else '❌ falhou: ' + r.get('description', '')} → {desc}")

    print("\n=== Coloque isto nos Secrets do GitHub ===")
    print("  TELEGRAM_TOKEN     = (o token que você colou)")
    print(f"  TELEGRAM_CHAT_IDS  = {','.join(str(c) for c in chats)}")
    print("\n(Se não quiser mandar pra todos os chats acima, deixe só os ids que quiser, separados por vírgula.)")


if __name__ == "__main__":
    main()
