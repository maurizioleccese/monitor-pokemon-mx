import json
import os
import time
from pathlib import Path
from urllib.parse import quote_plus
import requests

# ==========================================
# 1. CONFIGURACIÓN PRINCIPAL
# ==========================================
DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "PEGA_AQUI_TU_WEBHOOK_DE_DISCORD")

STORES = [
    # --- Locales Zapopan / Guadalajara ---
    {"name": "Mutio Store (Zapopan)", "url": "https://www.mutio.store"},
    {"name": "Urban Utility (Zapopan)", "url": "https://urbanutility.mx"},
    {"name": "Heavencards (Zapopan)", "url": "https://heaven.cards"},
    {"name": "Kauyumari Games (Zapopan)", "url": "https://kaugames.net"},
    {"name": "Mandrake Juegos (GDL)", "url": "https://mandrakejuegos.com"},
    {"name": "La TCGeria (Zapopan)", "url": "https://latcgeria.com"},
    # --- Nacionales con envío a todo México ---
    {"name": "Colecciona MX", "url": "https://colecciona.mx"},
    {"name": "Evolution Coapa (CDMX)", "url": "https://www.evolutioncoapa.com"},
    {"name": "TCG Shop México", "url": "https://tcgshopmexico.com"},
]

SEARCH_QUERIES = [
    "30th",
    "black bolt",
    "white flare",
    "unova",
    "destined rivals",
    "prismatic evolutions",
    "ascended heroes",
    "journey together",
    "pokemon 151",
    "pitch black booster bundle",
    "delta reign booster bundle",
    "preventa pokemon",
]

# Definición de formatos (ordenados de más específico a más general)
PRODUCT_TYPES = [
    {
        "key": "upc_spc",
        "label": "Ultra / Super-Premium Collection",
        "packs": 16,
        "keywords": ["ultra premium", "ultra-premium", "upc", "super premium", "super-premium", "spc"],
    },
    {
        "key": "booster_box",
        "label": "Booster Box (36)",
        "packs": 36,
        "keywords": ["booster box", "booster display"],
    },
    {
        "key": "etb",
        "label": "Elite Trainer Box (9)",
        "packs": 9,
        "keywords": ["elite trainer box", "trainer box", "etb"],
    },
    {
        "key": "bundle",
        "label": "Booster Bundle (6)",
        "packs": 6,
        "keywords": ["booster bundle"],
    },
    {
        "key": "collection_mid",
        "label": "Binder / Figure / Surprise / Premium Col.",
        "packs": 5,
        "keywords": [
            "binder collection",
            "figure collection",
            "ditto premium",
            "victini illustration",
            "illustration collection",
            "premium collection",
            "special collection",
            "surprise box",
            "collector chest",
        ],
    },
    {
        "key": "mini_tin",
        "label": "Mini Tin (2)",
        "packs": 2,
        "keywords": ["mini tin"],
    },
    {
        "key": "tin_box_4",
        "label": "ex Tin / ex Box / Collection Box (4)",
        "packs": 4,
        "keywords": [
            "ex tin", "ex box", "ex collection", "collection box",
            "sylveon ex", "greninja ex", "poke ball tin", "pokeball tin",
        ],
    },
    {
        "key": "blister_3",
        "label": "Poster / Tech Sticker / Blister 3p",
        "packs": 3,
        "keywords": ["poster collection", "tech sticker", "3-pack", "3 pack", "blister"],
    },
]

# ==========================================
# 2. MATRIZ DE PRECIOS POR EXPANSIÓN Y PRODUCTO
# Formato de cada precio: (TECHO_MSRP_PING, TECHO_OFERTA_MERCADO)
# - Si pones None en el 2do valor, solo avisa debajo del 1er techo.
# - Si un producto NO aparece listado en esa expansión, se IGNORA.
# - webhook_env (opcional): permite mandar esa expansión a otro canal de Discord.
# ==========================================
EXPANSIONS_CONFIG = {
    "30th_celebration": {
        "name": "30th Celebration",
        "keywords": ["30th anniversary", "30th celebration"],
        "is_easy": False,
        "webhook_env": "DISCORD_WEBHOOK_30TH",
        "prices": {
            "bundle": (720, 820),
            "etb": (1400, 1550),
            "upc_spc": (3900, 4400),
            "collection_mid": (850, 1000),
            "tin_box_4": (550, 620),
            "blister_3": (350, 400),
            "mini_tin": (260, 300),
        },
    },
    "unova_bw": {
        "name": "Black Bolt / White Flare (Unova)",
        "keywords": ["black bolt", "white flare", "black & white", "black and white", "unova"],
        "is_easy": False,
        "webhook_env": "DISCORD_WEBHOOK_UNOVA",
        "prices": {
            "bundle": (720, 880),
            "etb": (1400, 1650),
            "collection_mid": (850, 1050),
            "tin_box_4": (550, 650),
            "blister_3": (350, 420),
            "mini_tin": (260, 320),
        },
    },
    "destined_rivals": {
        "name": "Destined Rivals",
        "keywords": ["destined rivals"],
        "is_easy": False,
        "webhook_env": "DISCORD_WEBHOOK_DESTINED",
        "prices": {
            "bundle": (700, 850),
            "etb": (1350, 1550),
            "booster_box": (3500, 4200),
            "collection_mid": (800, 1000),
            "tin_box_4": (550, 650),
            "blister_3": (340, 400),
        },
    },
    "prismatic_evolutions": {
        "name": "Prismatic Evolutions",
        "keywords": ["prismatic evolutions"],
        "is_easy": False,
        "webhook_env": "DISCORD_WEBHOOK_RESTOCKS",
        "prices": {
            "bundle": (720, 880),
            "etb": (1400, 1650),
            "upc_spc": (3800, 4400),
            "collection_mid": (800, 1050),
            "blister_3": (350, 420),
            "mini_tin": (260, 320),
        },
    },
    "ascended_heroes": {
        "name": "Ascended Heroes",
        "keywords": ["ascended heroes"],
        "is_easy": False,
        "webhook_env": "DISCORD_WEBHOOK_RESTOCKS",
        "prices": {
            "bundle": (720, 850),
            "etb": (1400, 1600),
            "collection_mid": (800, 1000),
            "tin_box_4": (550, 650),
            "blister_3": (350, 410),
            "mini_tin": (260, 310),
        },
    },
    "journey_together": {
        "name": "Journey Together",
        "keywords": ["journey together"],
        "is_easy": False,
        "webhook_env": "DISCORD_WEBHOOK_RESTOCKS",
        "prices": {
            "bundle": (680, 780),
            "etb": (1300, 1500),
            "booster_box": (3400, 3900),
            "blister_3": (330, 380),
        },
    },
    "sv_151": {
        "name": "Scarlet & Violet 151",
        "keywords": ["scarlet & violet 151", "pokemon 151", "151 booster", "151 elite", "151 ultra", "151 mini tin"],
        "is_easy": False,
        "webhook_env": "DISCORD_WEBHOOK_RESTOCKS",
        "prices": {
            "bundle": (720, 900),
            "etb": (1400, 1700),
            "upc_spc": (3600, 4200),
            "collection_mid": (750, 950),
            "tin_box_4": (550, 680),
            "blister_3": (350, 430),
            "mini_tin": (260, 330),
        },
    },
    # --- SETS FÁCILES: SOLO BOOSTER BUNDLE A PRECIO PISO ---
    "pitch_black": {
        "name": "Pitch Black",
        "keywords": ["pitch black"],
        "is_easy": True,
        "webhook_env": "DISCORD_WEBHOOK_GANGAS",
        "prices": {
            "bundle": (590, None),
        },
    },
    "delta_reign": {
        "name": "Delta Reign",
        "keywords": ["delta reign"],
        "is_easy": True,
        "webhook_env": "DISCORD_WEBHOOK_GANGAS",
        "prices": {
            "bundle": (590, None),
        },
    },
}

# Preventas de sets NUEVOS que todavía no están en EXPANSIONS_CONFIG (autofinanciamiento)
PREORDER_KEYWORDS = ["preventa", "preorder", "pre-order", "pre venta"]
GENERIC_PREORDER_PRICES = {
    "bundle": 650,
    "etb": 1300,
    "booster_box": 3300,
    "upc_spc": 3800,
}

# Exclusiones: otros idiomas, mazos fijos y accesorios/cajas vacías
EXCLUDED_WORDS = [
    "español", "espanol", "esp", "castellano",
    "japonés", "japones", "jpn", "japanese",
    "coreano", "korean", "chino", "chinese",
    "battle deck", "combat deck", "knock out",
    "mayoreo", "apartado", "case x",
    "acrílico", "acrilico", "acrylic", "protector",
    "vacía", "vacia", "empty", "sin sobres",
    "funda", "fundas", "sleeves", "playmat", "tapete",
    "código", "codigo", "code card",
]

MIN_PRICE_FLOOR = 150
SEEN_FILE = Path("seen_products.json")
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}


# ==========================================
# 3. FUNCIONES DE APOYO
# ==========================================
def load_seen() -> dict:
    if SEEN_FILE.exists():
        try:
            return json.loads(SEEN_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def save_seen(seen: dict) -> None:
    SEEN_FILE.write_text(json.dumps(seen, indent=2), encoding="utf-8")


def parse_price(raw_price) -> float:
    try:
        cleaned = str(raw_price).replace(",", "").replace("$", "").strip()
        return float(cleaned)
    except (ValueError, TypeError):
        return 0.0


def detect_product_type(title_lower: str):
    for ptype in PRODUCT_TYPES:
        if any(kw in title_lower for kw in ptype["keywords"]):
            return ptype
    return None


def detect_expansion(title_lower: str):
    for exp_cfg in EXPANSIONS_CONFIG.values():
        if any(kw in title_lower for kw in exp_cfg["keywords"]):
            return exp_cfg
    return None


def matches_filters(title: str, price: float):
    if price < MIN_PRICE_FLOOR:
        return None

    t = title.lower()
    if any(word in t for word in EXCLUDED_WORDS):
        return None

    prod = detect_product_type(t)
    if not prod:
        return None

    exp_cfg = detect_expansion(t)

    # Caso 1: Pertenece a una expansión configurada en la matriz
    if exp_cfg:
        limits = exp_cfg["prices"].get(prod["key"])
        if not limits:
            # Formato no trackeado para esta expansión (ej. ETB de Pitch Black) -> ignorar
            return None

        msrp_max, deal_max = limits
        webhook_url = os.getenv(exp_cfg.get("webhook_env", ""), "").strip() or DISCORD_WEBHOOK_URL

        if price <= msrp_max:
            priority = "EASY_STEAL" if exp_cfg.get("is_easy") else "SCARCE_MSRP"
            return {
                "expansion": exp_cfg["name"],
                "product_type": prod["label"],
                "max_price": msrp_max,
                "cost_per_pack": round(price / prod["packs"], 2),
                "priority": priority,
                "webhook_url": webhook_url,
            }

        if deal_max and price <= deal_max:
            return {
                "expansion": exp_cfg["name"],
                "product_type": prod["label"],
                "max_price": deal_max,
                "cost_per_pack": round(price / prod["packs"], 2),
                "priority": "SCARCE_DEAL",
                "webhook_url": webhook_url,
            }

        return None

    # Caso 2: Preventa de una expansión NUEVA no listada todavía
    is_preorder = any(kw in t for kw in PREORDER_KEYWORDS) and ("pokemon" in t or "pokémon" in t)
    if is_preorder:
        preorder_max = GENERIC_PREORDER_PRICES.get(prod["key"])
        if preorder_max and price <= preorder_max:
            webhook_url = os.getenv("DISCORD_WEBHOOK_PREORDERS", "").strip() or DISCORD_WEBHOOK_URL
            return {
                "expansion": "Set Nuevo / Preventa",
                "product_type": prod["label"],
                "max_price": preorder_max,
                "cost_per_pack": round(price / prod["packs"], 2),
                "priority": "PREORDER",
                "webhook_url": webhook_url,
            }

    return None


def fetch_store_candidates(store_url: str):
    base = store_url.rstrip("/")
    found = {}
    any_success = False

    for q in SEARCH_QUERIES:
        endpoint = (
            f"{base}/search/suggest.json?q={quote_plus(q)}"
            "&resources[type]=product&resources[limit]=10"
        )
        try:
            resp = requests.get(endpoint, headers=HEADERS, timeout=12)
            if resp.status_code != 200:
                continue
            any_success = True
            data = resp.json()
            products = data.get("resources", {}).get("results", {}).get("products", [])
            for p in products:
                pid = str(p.get("id", ""))
                if not pid or not p.get("available"):
                    continue
                rel_url = p.get("url", "")
                full_url = rel_url if rel_url.startswith("http") else f"{base}{rel_url}"
                img = p.get("image") or (p.get("featured_image") or {}).get("url")
                if img and img.startswith("//"):
                    img = f"https:{img}"
                found[pid] = {
                    "id": pid,
                    "title": p.get("title", ""),
                    "price": parse_price(p.get("price")),
                    "url": full_url,
                    "image": img,
                }
        except Exception:
            continue
        time.sleep(0.25)

    if not found:
        try:
            resp = requests.get(f"{base}/products.json?limit=250", headers=HEADERS, timeout=15)
            if resp.status_code == 200:
                any_success = True
                for p in resp.json().get("products", []):
                    handle = p.get("handle", "")
                    img = p["images"][0]["src"] if p.get("images") else None
                    for v in p.get("variants", []):
                        if not v.get("available"):
                            continue
                        vid = str(v.get("id", ""))
                        found[vid] = {
                            "id": vid,
                            "title": p.get("title", ""),
                            "price": parse_price(v.get("price")),
                            "url": f"{base}/products/{handle}",
                            "image": img,
                        }
        except Exception:
            pass

    return list(found.values()), any_success


def send_discord_alert(store_name: str, item: dict, match_info: dict):
    p = match_info["priority"]

    if p == "SCARCE_MSRP":
        content = f"@everyone 🔥 **MSRP REAL — {match_info['expansion']}**"
        color = 0xE74C3C  # Rojo
        prefix = "🔥 MSRP"
    elif p == "SCARCE_DEAL":
        content = ""
        color = 0x3498DB  # Azul
        prefix = "💎 OFERTA"
    elif p == "EASY_STEAL":
        content = ""
        color = 0x2ECC71  # Verde
        prefix = "🏷️ PISO MX"
    else:
        content = ""
        color = 0x9B59B6  # Morado
        prefix = "🔮 PREVENTA"

    embed = {
        "title": f"{prefix} [{match_info['expansion']}]: {item['title']}",
        "url": item["url"],
        "color": color,
        "fields": [
            {"name": "🏪 Tienda", "value": store_name, "inline": True},
            {"name": "💰 Precio", "value": f"${item['price']:,.2f} MXN", "inline": True},
            {"name": "🎯 Techo alerta", "value": f"${match_info['max_price']:,.0f} MXN", "inline": True},
            {"name": "📦 Formato", "value": match_info["product_type"], "inline": True},
            {"name": "🃏 Costo aprox./sobre", "value": f"~${match_info['cost_per_pack']:,.2f} MXN", "inline": True},
            {"name": "🗂️ Expansión", "value": match_info["expansion"], "inline": True},
        ],
        "footer": {"text": "Monitor Pokémon TCG MX • Verifica idioma Inglés antes de pagar"},
    }
    if item.get("image"):
        embed["thumbnail"] = {"url": item["image"]}

    payload = {"embeds": [embed]}
    if content:
        payload["content"] = content

    resp = requests.post(match_info["webhook_url"], json=payload, timeout=10)
    resp.raise_for_status()


# ==========================================
# 4. ESCANEO Y MEMORIA DE RESTOCKS
# ==========================================
def check_stores():
    if "PEGA_AQUI" in DISCORD_WEBHOOK_URL:
        print("❌ Configura DISCORD_WEBHOOK_URL en GitHub Secrets antes de ejecutar.")
        return

    seen = load_seen()
    alerts_sent = 0

    for store in STORES:
        store_name = store["name"]
        candidates, success = fetch_store_candidates(store["url"])
        print(f"🔎 {store_name}: {len(candidates)} productos en stock revisados (ok={success})")

        if not success:
            continue

        current_active_keys = set()

        for item in candidates:
            price = item["price"]
            if price <= 0:
                continue

            match_info = matches_filters(item["title"], price)
            if not match_info:
                continue

            key = f"{store_name}_{item['id']}"
            current_active_keys.add(key)

            if seen.get(key) == price:
                continue

            try:
                send_discord_alert(store_name, item, match_info)
                seen[key] = price
                alerts_sent += 1
                print(
                    f"✅ Alerta [{match_info['priority']} | {match_info['expansion']}]: "
                    f"{item['title']} (${price} MXN) en {store_name}"
                )
                time.sleep(1)
            except Exception as e:
                print(f"⚠️ Error enviando a Discord: {e}")

        store_prefix = f"{store_name}_"
        expired_keys = [
            k for k in list(seen.keys())
            if k.startswith(store_prefix) and k not in current_active_keys
        ]
        for k in expired_keys:
            del seen[k]
            print(f"♻️ Agotado (listo para detectar futuro restock): {k}")

        time.sleep(1)

    save_seen(seen)
    print(f"Escaneo terminado. Alertas nuevas enviadas: {alerts_sent}")


if __name__ == "__main__":
    check_stores()

