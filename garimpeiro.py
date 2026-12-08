"""
Garimpeiro de promoções
-----------------------
Lê feeds RSS de promoções, filtra por palavra-chave/preço e
compartilha as ofertas no Telegram e no WhatsApp.

Uso:
  python garimpeiro.py            -> roda normal (envia mensagens)
  python garimpeiro.py --teste    -> só mostra no terminal o que encontraria, não envia nada
"""

import html
import json
import os
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import quote

import feedparser
import requests
import yaml

PASTA = Path(__file__).parent
ARQ_CONFIG = PASTA / "config.yaml"
ARQ_VISTOS = PASTA / "vistos.json"
LIMITE_VISTOS = 3000
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36", "Accept": "application/rss+xml, application/xml;q=0.9, */*;q=0.5", "Accept-Language": "pt-BR,pt;q=0.9"}


# ---------------------------------------------------------------- utilidades

def normalizar(txt: str) -> str:
    """minúsculas e sem acento, pra comparar palavras."""
    txt = unicodedata.normalize("NFKD", txt or "")
    return "".join(c for c in txt if not unicodedata.combining(c)).lower()


def extrair_preco(txt: str):
    """Acha o primeiro 'R$ 1.234,56' no texto e devolve 1234.56."""
    m = re.search(r"R\$\s*([\d.]+(?:,\d{1,2})?)", txt or "")
    if not m:
        return None
    try:
        return float(m.group(1).replace(".", "").replace(",", "."))
    except ValueError:
        return None


def extrair_imagem(txt: str):
    m = re.search(r'<img[^>]+src="([^"]+)"', txt or "")
    return m.group(1) if m else None


def formatar_preco(v):
    if v is None:
        return None
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def carregar_vistos():
    if ARQ_VISTOS.exists():
        return json.loads(ARQ_VISTOS.read_text(encoding="utf-8"))
    return None  # primeira execução


def salvar_vistos(lista):
    ARQ_VISTOS.write_text(json.dumps(lista[-LIMITE_VISTOS:], ensure_ascii=False, indent=0), encoding="utf-8")


# ---------------------------------------------------------------- garimpo

def ler_feeds(config):
    ofertas = []
    for feed in config.get("feeds", []):
        try:
            r = requests.get(feed["url"], headers=UA, timeout=20)
            r.raise_for_status()
            dados = feedparser.parse(r.content)
        except Exception as e:
            print(f"[aviso] falha ao ler {feed['nome']}: {e}")
            continue
        for item in dados.entries:
            desc = item.get("summary", "") or item.get("description", "")
            titulo = html.unescape(item.get("title", "")).strip()
            ofertas.append({
                "id": item.get("id") or item.get("link"),
                "titulo": titulo,
                "link": item.get("link"),
                "preco": extrair_preco(titulo) or extrair_preco(desc),
                "imagem": extrair_imagem(desc),
                "loja": feed["nome"],
            })
    return ofertas


def tem_palavra(palavra, texto_normalizado):
    """Palavra inteira: 'ssd' não bate dentro de 'assdf', 'kit' não bate em 'kitchen'."""
    return re.search(r"\b" + re.escape(normalizar(palavra)) + r"\b", texto_normalizado) is not None


def combina(oferta, config):
    """Devolve a palavra do filtro que bateu (ou None)."""
    t = normalizar(oferta["titulo"])
    if any(tem_palavra(x, t) for x in config.get("excluir", [])):
        return None
    for f in config.get("filtros", []):
        palavra = next((p for p in f["palavras"] if tem_palavra(p, t)), None)
        if not palavra:
            continue
        teto = f.get("preco_max")
        if teto and oferta["preco"] and oferta["preco"] > teto:
            continue
        return palavra
    return None


# ---------------------------------------------------------------- envio

def texto_oferta(o, palavra):
    preco = formatar_preco(o["preco"])
    linhas = [f"🔥 {o['titulo']}"]
    if preco:
        linhas.append(f"💰 {preco}")
    linhas.append(f"🔎 #{palavra.replace(' ', '_')}")
    linhas.append(f"🛒 {o['link']}")
    return "\n".join(linhas)


def enviar_telegram(o, palavra):
    token = os.getenv("TELEGRAM_TOKEN")
    chats = [c.strip() for c in os.getenv("TELEGRAM_CHAT_IDS", "").split(",") if c.strip()]
    if not token or not chats:
        return
    preco = formatar_preco(o["preco"])
    legenda = f"🔥 <b>{html.escape(o['titulo'])}</b>"
    if preco:
        legenda += f"\n💰 <b>{preco}</b>"
    legenda += f"\n🔎 #{html.escape(palavra.replace(' ', '_'))}"
    botoes = {"inline_keyboard": [[
        {"text": "🛒 Ver oferta", "url": o["link"]},
        {"text": "📲 Mandar no WhatsApp", "url": "https://wa.me/?text=" + quote(texto_oferta(o, palavra))},
    ]]}
    base = f"https://api.telegram.org/bot{token}"
    for chat in chats:
        dados = {"chat_id": chat, "parse_mode": "HTML", "reply_markup": json.dumps(botoes)}
        if o["imagem"]:
            r = requests.post(f"{base}/sendPhoto", data={**dados, "photo": o["imagem"], "caption": legenda}, timeout=20)
            if r.ok:
                continue  # se a foto falhar, cai pro texto puro abaixo
        r = requests.post(f"{base}/sendMessage", data={**dados, "text": legenda}, timeout=20)
        if not r.ok:
            print(f"[erro] Telegram ({chat}): {r.text[:200]}")


def enviar_whatsapp(o, palavra):
    texto = texto_oferta(o, palavra)

    # Opção A: CallMeBot (grátis, manda só pro SEU número)
    fone, chave = os.getenv("CALLMEBOT_PHONE"), os.getenv("CALLMEBOT_APIKEY")
    if fone and chave:
        r = requests.get("https://api.callmebot.com/whatsapp.php",
                         params={"phone": fone, "text": texto, "apikey": chave}, timeout=30)
        if not r.ok:
            print(f"[erro] CallMeBot: {r.text[:200]}")

    # Opção B: Whapi.cloud (posta em GRUPOS e números; tem plano grátis de teste)
    token, destinos = os.getenv("WHAPI_TOKEN"), os.getenv("WHAPI_TO", "")
    for para in [d.strip() for d in destinos.split(",") if d.strip()]:
        if not token:
            break
        corpo = {"to": para, "caption": texto, "media": o["imagem"]} if o["imagem"] else {"to": para, "body": texto}
        rota = "image" if o["imagem"] else "text"
        r = requests.post(f"https://gate.whapi.cloud/messages/{rota}", json=corpo,
                          headers={"Authorization": f"Bearer {token}"}, timeout=30)
        if not r.ok:
            print(f"[erro] Whapi ({para}): {r.text[:200]}")

    # Opção C: Evolution API (gratuita, você hospeda; posta em grupos)
    url, chave, inst = os.getenv("EVOLUTION_URL"), os.getenv("EVOLUTION_APIKEY"), os.getenv("EVOLUTION_INSTANCE")
    for para in [d.strip() for d in os.getenv("EVOLUTION_TO", "").split(",") if d.strip()]:
        if not (url and chave and inst):
            break
        r = requests.post(f"{url.rstrip('/')}/message/sendText/{inst}", json={"number": para, "text": texto},
                          headers={"apikey": chave}, timeout=30)
        if not r.ok:
            print(f"[erro] Evolution ({para}): {r.text[:200]}")


# ---------------------------------------------------------------- principal

def main():
    teste = "--teste" in sys.argv
    config = yaml.safe_load(ARQ_CONFIG.read_text(encoding="utf-8"))
    vistos = carregar_vistos()
    primeira_vez = not vistos
    vistos = vistos or []
    ja_vi = set(vistos)

    ofertas = ler_feeds(config)
    novas = [o for o in ofertas if o["id"] and o["id"] not in ja_vi]
    print(f"{len(ofertas)} ofertas lidas, {len(novas)} novas")

    achados = [(o, p) for o in novas if (p := combina(o, config))]

    if primeira_vez and not teste:
        print("Primeira execução: só memorizando as ofertas atuais (sem enviar) pra não fazer flood.")
        achados = []

    limite = config.get("max_por_rodada", 15)
    for o, palavra in reversed(achados[:limite]):  # mais antiga primeiro, pra ler em ordem no chat
        print(f"  ✔ [{palavra}] {o['titulo']} - {formatar_preco(o['preco'])}")
        if not teste:
            enviar_telegram(o, palavra)
            enviar_whatsapp(o, palavra)

    if not achados:
        print("Nenhuma oferta nova bateu com os filtros.")

    if not teste:
        salvar_vistos(vistos + [o["id"] for o in novas])


if __name__ == "__main__":
    main()
