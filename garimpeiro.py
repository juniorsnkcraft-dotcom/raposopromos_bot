"""
Garimpeiro de promoções
-----------------------
Busca suas palavras-chave direto na Shopee (API oficial de afiliados),
filtra por desconto/preço e compartilha no Telegram e no WhatsApp
com o SEU link de afiliado.

Uso:
  python garimpeiro.py            -> roda normal (envia mensagens)
  python garimpeiro.py --teste    -> só mostra no terminal o que encontraria, não envia nada
"""

import hashlib
import html
import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path
from urllib.parse import quote

import feedparser
import requests
import yaml

PASTA = Path(__file__).parent
ARQ_CONFIG = PASTA / "config.yaml"
ARQ_VISTOS = PASTA / "vistos.json"
LIMITE_VISTOS = 5000
UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept-Language": "pt-BR,pt;q=0.9",
}


# ---------------------------------------------------------------- utilidades

def normalizar(txt: str) -> str:
    """minúsculas e sem acento, pra comparar palavras."""
    txt = unicodedata.normalize("NFKD", txt or "")
    return "".join(c for c in txt if not unicodedata.combining(c)).lower()


def tem_palavra(palavra, texto_normalizado):
    """Palavra inteira: 'ssd' não bate dentro de 'assdf', 'kit' não bate em 'kitchen'."""
    return re.search(r"\b" + re.escape(normalizar(palavra)) + r"\b", texto_normalizado) is not None


def excluida(titulo, config, filtro=None):
    t = normalizar(titulo)
    proibidas = list(config.get("excluir") or []) + list((filtro or {}).get("excluir") or [])
    return any(tem_palavra(x, t) for x in proibidas)


def extrair_preco(txt: str):
    m = re.search(r"R\$\s*([\d.]+(?:,\d{1,2})?)", txt or "")
    if not m:
        return None
    try:
        return float(m.group(1).replace(".", "").replace(",", "."))
    except ValueError:
        return None


def formatar_preco(v):
    if v is None:
        return None
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def carregar_vistos():
    if ARQ_VISTOS.exists():
        return json.loads(ARQ_VISTOS.read_text(encoding="utf-8"))
    return []


def salvar_vistos(lista):
    ARQ_VISTOS.write_text(json.dumps(lista[-LIMITE_VISTOS:], ensure_ascii=False, indent=0), encoding="utf-8")


# ---------------------------------------------------------------- fonte: Shopee

SHOPEE_URL = "https://open-api.affiliate.shopee.com.br/graphql"
SHOPEE_QUERY = """
query($kw: String, $limit: Int) {
  productOfferV2(keyword: $kw, sortType: 2, page: 1, limit: $limit) {
    nodes {
      itemId productName priceMin priceDiscountRate
      imageUrl offerLink shopName sales ratingStar
    }
  }
}
"""


def shopee_buscar(palavra, limite=20):
    app_id, segredo = os.getenv("SHOPEE_APP_ID"), os.getenv("SHOPEE_SECRET")
    corpo = json.dumps({"query": SHOPEE_QUERY, "variables": {"kw": palavra, "limit": limite}},
                       separators=(",", ":"))
    ts = str(int(time.time()))
    assinatura = hashlib.sha256((app_id + ts + corpo + segredo).encode()).hexdigest()
    r = requests.post(SHOPEE_URL, data=corpo, timeout=30, headers={
        "Content-Type": "application/json",
        "Authorization": f"SHA256 Credential={app_id}, Timestamp={ts}, Signature={assinatura}",
    })
    dados = r.json()
    if dados.get("errors"):
        raise RuntimeError(dados["errors"][0].get("message", dados["errors"]))
    return dados["data"]["productOfferV2"]["nodes"] or []


def garimpar_shopee(config):
    if not (os.getenv("SHOPEE_APP_ID") and os.getenv("SHOPEE_SECRET")):
        print("[shopee] sem SHOPEE_APP_ID/SHOPEE_SECRET, pulando")
        return []
    desconto_padrao = config.get("desconto_min", 20)
    achados = []
    for f in config.get("filtros", []):
        teto = f.get("preco_max")
        piso = f.get("preco_min")
        desc_min = f.get("desconto_min", desconto_padrao)
        nota_min = f.get("nota_min", config.get("nota_min", 0))
        vendas_min = f.get("vendas_min", config.get("vendas_min", 0))
        for palavra in f["palavras"]:
            produtos = None
            for tentativa in range(3):  # a Shopee às vezes devolve "System Error" se pedir rápido demais
                time.sleep(2 + tentativa * 4)
                try:
                    produtos = shopee_buscar(palavra)
                    break
                except Exception as e:
                    print(f"[shopee] erro buscando '{palavra}' (tentativa {tentativa + 1}/3): {e}")
            if produtos is None:
                continue
            for p in produtos:
                titulo = p.get("productName", "")
                preco = float(p.get("priceMin") or 0) or None
                desconto = int(p.get("priceDiscountRate") or 0)
                if not tem_palavra(palavra, normalizar(titulo)) or excluida(titulo, config, f):
                    continue
                if desconto < desc_min or (teto and preco and preco > teto):
                    continue
                if piso and (not preco or preco < piso):  # barato demais = acessório ou golpe
                    continue
                try:
                    nota, vendas = float(p.get("ratingStar") or 0), int(p.get("sales") or 0)
                except (TypeError, ValueError):
                    nota, vendas = 0.0, 0
                if nota < nota_min or vendas < vendas_min:
                    continue
                antigo = round(preco / (1 - desconto / 100), 2) if preco and 0 < desconto < 100 else None
                achados.append({
                    # preço no id: se baixar mais, avisa de novo
                    "id": f"shopee:{p['itemId']}:{preco}",
                    "titulo": titulo,
                    "link": p.get("offerLink"),
                    "preco": preco,
                    "preco_antigo": antigo,
                    "desconto": desconto,
                    "imagem": p.get("imageUrl"),
                    "loja": "Shopee",
                    "palavra": palavra,
                })
    return achados


# ---------------------------------------------------------------- fonte: feeds RSS (opcional)

def garimpar_feeds(config):
    achados = []
    for feed in config.get("feeds") or []:
        try:
            r = requests.get(feed["url"], headers=UA, timeout=20)
            r.raise_for_status()
            dados = feedparser.parse(r.content)
        except Exception as e:
            print(f"[feed] falha ao ler {feed['nome']}: {e}")
            continue
        for item in dados.entries:
            desc = item.get("summary", "") or item.get("description", "")
            titulo = html.unescape(item.get("title", "")).strip()
            t = normalizar(titulo)
            if excluida(titulo, config):
                continue
            preco = extrair_preco(titulo) or extrair_preco(desc)
            for f in config.get("filtros", []):
                palavra = next((p for p in f["palavras"] if tem_palavra(p, t)), None)
                if palavra and not (f.get("preco_max") and preco and preco > f["preco_max"]):
                    img = re.search(r'<img[^>]+src="([^"]+)"', desc)
                    achados.append({
                        "id": item.get("id") or item.get("link"), "titulo": titulo, "link": item.get("link"),
                        "preco": preco, "preco_antigo": None, "desconto": None,
                        "imagem": img.group(1) if img else None, "loja": feed["nome"], "palavra": palavra,
                    })
                    break
    return achados


# ---------------------------------------------------------------- envio

def linha_preco(o, html_mode=False):
    preco = formatar_preco(o["preco"])
    if not preco:
        return None
    if o.get("preco_antigo"):
        antigo = formatar_preco(o["preco_antigo"])
        antigo = f"<s>{antigo}</s>" if html_mode else antigo
        por = f"<b>{preco}</b>" if html_mode else preco
        return f"💰 De {antigo} por {por} (-{o['desconto']}%)"
    return f"💰 <b>{preco}</b>" if html_mode else f"💰 {preco}"


def texto_oferta(o):
    linhas = [f"🔥 {o['titulo']}"]
    if lp := linha_preco(o):
        linhas.append(lp)
    linhas.append(f"🏪 {o['loja']}")
    linhas.append(f"🛒 {o['link']}")
    return "\n".join(linhas)


def enviar_telegram(o):
    token = os.getenv("TELEGRAM_TOKEN")
    chats = [c.strip() for c in os.getenv("TELEGRAM_CHAT_IDS", "").split(",") if c.strip()]
    if not token or not chats:
        return
    legenda = f"🔥 <b>{html.escape(o['titulo'])}</b>"
    if lp := linha_preco(o, html_mode=True):
        legenda += "\n" + lp
    legenda += f"\n🏪 {html.escape(o['loja'])}  🔎 #{html.escape(o['palavra'].replace(' ', '_'))}"
    botoes = {"inline_keyboard": [[
        {"text": "🛒 Ver oferta", "url": o["link"]},
        {"text": "📲 Mandar no WhatsApp", "url": "https://wa.me/?text=" + quote(texto_oferta(o))},
    ]]}
    base = f"https://api.telegram.org/bot{token}"
    for chat in chats:
        dados = {"chat_id": chat, "parse_mode": "HTML", "reply_markup": json.dumps(botoes)}
        if o["imagem"]:
            try:
                # o Telegram baixa a foto da Shopee antes de responder: pode demorar
                r = requests.post(f"{base}/sendPhoto", data={**dados, "photo": o["imagem"], "caption": legenda}, timeout=60)
                if r.ok:
                    continue
                print(f"[aviso] foto recusada pelo Telegram, mandando só texto: {r.text[:150]}")
            except requests.RequestException as e:
                print(f"[aviso] foto demorou demais ({e.__class__.__name__}), mandando só texto")
        try:
            r = requests.post(f"{base}/sendMessage", data={**dados, "text": legenda}, timeout=30)
            if not r.ok:
                print(f"[erro] Telegram ({chat}): {r.text[:200]}")
        except requests.RequestException as e:
            print(f"[erro] Telegram ({chat}): {e}")


def enviar_whatsapp(o):
    texto = texto_oferta(o)

    # Opção A: CallMeBot (grátis, manda só pro SEU número)
    fone, chave = os.getenv("CALLMEBOT_PHONE"), os.getenv("CALLMEBOT_APIKEY")
    if fone and chave:
        r = requests.get("https://api.callmebot.com/whatsapp.php",
                         params={"phone": fone, "text": texto, "apikey": chave}, timeout=30)
        if not r.ok:
            print(f"[erro] CallMeBot: {r.text[:200]}")

    # Opção B: Whapi.cloud (posta em GRUPOS e números; tem teste grátis)
    token = os.getenv("WHAPI_TOKEN")
    for para in [d.strip() for d in os.getenv("WHAPI_TO", "").split(",") if d.strip()]:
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


# ---------------------------------------------------------------- Mercado Livre: modo "cola o link"
# Você manda links do ML pro bot no privado do Telegram; ele põe sua etiqueta de afiliado e posta.

RE_URL = re.compile(r"https?://[^\s<>\"']+")
RE_ML = re.compile(r"(^|\.)(mercadolivre\.com\.br|mercadolivre\.com|mercadolibre\.com|meli\.la)$")
RE_MLB = re.compile(r"MLB-?(\d{6,})", re.I)
PARAMS_LIXO = re.compile(r"^(matt_|utm_|tracking_id$|ref$|forceInApp$|source$|position$|search_layout$|type$|reco_)")


def eh_link_ml(url):
    from urllib.parse import urlsplit
    return bool(RE_ML.search(urlsplit(url).hostname or ""))


def resolver_link_curto(url):
    """meli.la / mercadolivre.com/sec viram o link do produto. Segue só os redirecionamentos, sem abrir a página."""
    for _ in range(5):
        try:
            r = requests.head(url, allow_redirects=False, headers=UA, timeout=10)
        except requests.RequestException:
            break
        destino = r.headers.get("Location")
        if r.status_code not in (301, 302, 303, 307, 308) or not destino:
            break
        url = requests.compat.urljoin(url, destino)
        if RE_MLB.search(url):
            break
    return url


def etiquetar_ml(url, config):
    """Tira rastreios de terceiros e põe SUA etiqueta (matt_word / matt_tool)."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
    ml = config.get("mercadolivre") or {}
    if not (ml.get("matt_word") and ml.get("matt_tool")):
        return url
    p = urlsplit(url)
    if (p.hostname or "").endswith("meli.la"):
        return url  # link curto que não deu pra abrir: deixa como veio
    qs = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not PARAMS_LIXO.match(k)]
    qs += [("matt_word", str(ml["matt_word"])), ("matt_tool", str(ml["matt_tool"]))]
    return urlunsplit((p.scheme, p.netloc, p.path, urlencode(qs), ""))


def dados_pagina_ml(url):
    """Tenta pegar título/foto/preço da página. O ML costuma bloquear o GitHub: aí volta vazio."""
    try:
        r = requests.get(url, headers=UA, timeout=10)
        if not r.ok:
            return {}
    except requests.RequestException:
        return {}
    def meta(prop):
        m = re.search(rf'<meta[^>]+(?:property|name)="{prop}"[^>]+content="([^"]+)"', r.text)
        return html.unescape(m.group(1)).strip() if m else None
    preco = meta("product:price:amount")
    try:
        preco = float(preco) if preco else None
    except ValueError:
        preco = None
    titulo = meta("og:title")
    if titulo:
        titulo = re.sub(r"\s*\|\s*Mercado Livre.*$", "", titulo)
    return {"titulo": titulo, "imagem": meta("og:image"), "preco": preco}


def admins_telegram():
    """Quem pode mandar link pro bot: os chats privados (IDs positivos) do TELEGRAM_CHAT_IDS."""
    extra = os.getenv("TELEGRAM_ADMIN_IDS", "")
    ids = [c.strip() for c in (os.getenv("TELEGRAM_CHAT_IDS", "") + "," + extra).split(",") if c.strip()]
    return {c for c in ids if c.lstrip("-").isdigit() and not c.startswith("-")}


def responder_telegram(chat, texto):
    token = os.getenv("TELEGRAM_TOKEN")
    try:
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      data={"chat_id": chat, "text": texto, "disable_web_page_preview": "true"}, timeout=20)
    except requests.RequestException:
        pass


def ofertas_coladas(texto, config):
    """Transforma uma mensagem sua em ofertas do ML. O texto que vier junto vira a descrição."""
    links = [u.rstrip(").,;!") for u in RE_URL.findall(texto)]
    links = [u for u in links if eh_link_ml(u)]
    descricao = RE_URL.sub("", texto).strip()
    linhas = [l.strip() for l in descricao.splitlines() if l.strip()]
    preco_txt = extrair_preco(descricao)
    titulo_txt = next((l for l in linhas if not extrair_preco(l)), None) or (linhas[0] if linhas else None)
    ofertas = []
    for url in links:
        final = resolver_link_curto(url)
        pagina = dados_pagina_ml(final) if not titulo_txt or not preco_txt else {}
        mlb = RE_MLB.search(final)
        ofertas.append({
            "id": f"ml:{mlb.group(1)}" if mlb else f"ml:{final}",
            "titulo": titulo_txt or pagina.get("titulo") or "Oferta no Mercado Livre",
            "link": etiquetar_ml(final, config),
            "preco": preco_txt or pagina.get("preco"),
            "preco_antigo": None,
            "desconto": None,
            "imagem": pagina.get("imagem"),
            "loja": "Mercado Livre",
            "palavra": "mercadolivre",
        })
    return ofertas


def processar_links_ml(config, teste=False):
    token = os.getenv("TELEGRAM_TOKEN")
    if not token:
        return
    base = f"https://api.telegram.org/bot{token}"
    try:
        r = requests.get(f"{base}/getUpdates", params={"timeout": 0, "allowed_updates": '["message"]'}, timeout=20)
        updates = r.json().get("result", [])
    except Exception as e:
        print(f"[ml] não consegui ler as mensagens do Telegram: {e}")
        return
    if not updates:
        return
    admins = admins_telegram()
    for u in updates:
        msg = u.get("message") or {}
        chat = str((msg.get("chat") or {}).get("id", ""))
        texto = msg.get("text") or msg.get("caption") or ""
        if chat not in admins or not texto:
            continue  # ignora estranhos e grupos
        ofertas = ofertas_coladas(texto, config)
        if not ofertas:
            if "http" in texto:
                responder_telegram(chat, "Esse link não é do Mercado Livre. Manda um link do app ou do site do ML.")
            continue
        for o in ofertas:
            print(f"  ✔ [ML colado] {o['titulo'][:60]} -> {o['link'][:90]}")
            if teste:
                continue
            for envio in (enviar_telegram, enviar_whatsapp):
                try:
                    envio(o)
                except Exception as e:
                    print(f"[erro] {envio.__name__}: {e}")
            etiquetado = "com sua etiqueta" if "matt_word=" in o["link"] else "como veio (link curto)"
            responder_telegram(chat, f"✅ Postado {etiquetado}:\n{o['titulo']}\n{o['link']}")
    if not teste:
        # confirma pro Telegram que já li até aqui (senão ele manda as mesmas mensagens de novo)
        try:
            requests.get(f"{base}/getUpdates", params={"offset": updates[-1]["update_id"] + 1, "timeout": 0}, timeout=20)
        except requests.RequestException:
            pass


# ---------------------------------------------------------------- principal

def main():
    teste = "--teste" in sys.argv
    config = yaml.safe_load(ARQ_CONFIG.read_text(encoding="utf-8"))
    vistos = carregar_vistos()
    ja_vi = set(vistos)

    processar_links_ml(config, teste)  # links do ML que você mandou pro bot vão primeiro

    todos = garimpar_shopee(config) + garimpar_feeds(config)

    # tira repetidos (o mesmo produto pode aparecer em duas palavras)
    unicos = {}
    for o in todos:
        if o["id"] and o["link"]:
            unicos.setdefault(o["id"], o)
    novos = [o for o in unicos.values() if o["id"] not in ja_vi]
    novos.sort(key=lambda o: o.get("desconto") or 0, reverse=True)  # maiores descontos primeiro
    print(f"{len(unicos)} ofertas boas encontradas, {len(novos)} novas")

    if not vistos and not teste:
        print("Primeira execução: só memorizando as ofertas atuais (sem enviar) pra não fazer flood.")
        enviar = []
    else:
        enviar = novos[: config.get("max_por_rodada", 10)]

    for o in enviar:
        print(f"  ✔ [{o['loja']}] {o['titulo'][:70]} - {formatar_preco(o['preco'])} (-{o.get('desconto') or 0}%)")
        if not teste:
            for envio in (enviar_telegram, enviar_whatsapp):
                try:
                    envio(o)
                except Exception as e:  # uma oferta com problema não derruba as outras
                    print(f"[erro] {envio.__name__}: {e}")
            time.sleep(1)  # não estourar o limite do Telegram

    if not enviar:
        print("Nada novo pra enviar.")

    if not teste:
        # só marca como visto o que foi enviado (ou tudo, na 1ª vez); o resto fica pra próxima rodada
        marcar = novos if not vistos else enviar
        salvar_vistos(vistos + [o["id"] for o in marcar])


if __name__ == "__main__":
    main()
