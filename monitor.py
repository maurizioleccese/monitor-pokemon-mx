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

# Búsquedas enfocadas en sets escasos + restocks + preventas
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

# TIER 1: Sets prioritarios y difíciles (trackea TODOS los formatos sellados)
SCARCE_SETS = [
    "30th anniversary",
    "30th celebration",
    "black bolt",
    "white flare",
    "black & white",
    "black and white",
    "unova",
    "destined rivals",
    "prismatic evolutions",
    "ascended heroes",
    "journey together",
    "scarlet & violet 151",
    "pokemon 151",
    "151 booster",
    "151 elite",
]

# TIER 2: Sets fáciles (SOLO trackea Booster Bundle <= $590 MXN)
EASY_SETS = [
    "pitch black",
    "delta reign",
]

PREORDER_KEYWORDS = ["preventa", "preorder", "pre-order", "pre venta"]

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

# Reglas calibradas al mercado MX real:
# - easy_max: SOLO Booster Bundle activo ($590 MXN); todo lo demás en 0 para Pitch Black / Delta Reign
# - scarce_msrp: MSRP real (dispara @everyone en rojo)
# - scarce_deal: techo debajo de mercado para sets escasos (dispara alerta azul)
PRODUCT_RULES = [
    {
        "type": "Booster Bundle (6)",
        "keywords": ["booster bundle"],
        "packs": 6,
        "easy_max": 590,
        "scarce_msrp": 720,
        "scarce_deal": 880,
    },
    {
        "type": "Elite Trainer Box (9)",
        "keywords": ["elite trainer box", "trainer box", "etb"],
        "packs": 9,
        "easy_max": 0,
        "scarce_msrp": 1400,
        "scarce_deal": 1650,
    },
    {
        "type": "Booster Box (36)",
        "keywords": ["booster box", "booster display"],
        "packs": 36,
        "easy_max": 0,
        "scarce_msrp": 3600,
        "scarce_deal": 4200,
    },
    {
        "type": "Ultra / Super-Premium Collection",
        "keywords": ["ultra premium", "ultra-premium", "upc", "super premium", "super-premium", "spc"],
        "packs": 16,
        "easy_max": 0,
        "scarce_msrp": 3900,
        "scarce_deal": 4400,
    },
    {
        "type": "Premium / Figure / Binder / Surprise Box",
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
        "packs": 5,
        "easy_max": 0,
        "scarce_msrp": 850,
        "scarce_deal": 1100,
    },
    {
        "type": "ex Tin / ex Box / Collection Box (4)",
        "keywords": ["ex tin", "ex box", "collection box", "sylveon ex", "greninja ex", "poke ball tin", "pokeball tin"],
        "packs": 4,
        "easy_max": 0,
        "scarce_msrp": 550,
        "scarce_deal": 650,
    },
    {
        "type": "Poster / Tech Sticker / Blister 3p",
        "keywords": ["poster collection", "tech sticker", "3-pack", "3 pack", "blister"],
        "packs": 3,
        "easy_max": 0,
        "scarce_msrp": 360,
        "scarce_deal": 430,
    },
    {
        "type": "Mini Tin (2)",
        "keywords": ["mini tin"],
        "packs": 2,
        "easy_max": 0,
        "scarce_msrp": 260,
        "scarce_deal": 320,
    },
]

MIN_PRICE_FLOOR = 150  # Evita falsos positivos con cartas sueltas, códigos o separadores
SEEN_FILE = Path("seen_products.json")
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}


# ==========================================
# 2. FUNCIONES DE APOYO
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


def matches_filters(title: str, price: float):
    if price < MIN_PRICE_FLOOR:
        return None

    t = title.lower()

    if any(word in t for word in EXCLUDED_WORDS):
        return None

    is_scarce = any(s in t for s in SCARCE_SETS)
    is_easy = any(s in t for s in EASY_SETS)
    is_preorder = any(kw in t for kw in PREORDER_KEYWORDS) and ("pokemon" in t or "pokémon" in t)

    if not is_scarce and not is_easy and not is_preorder:
        return None

    for rule in PRODUCT_RULES:
        if any(kw in t for kw in rule["keywords"]):
            if is_scarce:
                if price <= rule["scarce_msrp"]:
                    return {
                        "product_type": rule["type"],
                        "max_price": rule["scarce_msrp"],
                        "cost_per_pack": round(price / rule["packs"], 2),
                        "priority": "SCARCE_MSRP",
                    }
                if price <= rule["scarce_deal"]:
                    return {
                        "product_type": rule["type"],
                        "max_price": rule["scarce_deal"],
                        "cost_per_pack": round(price / rule["packs"], 2),
                        "priority": "SCARCE_DEAL",
                    }
            elif is_easy:
                if rule["easy_max"] > 0 and price <= rule["easy_max"]:
                    return {
                        "product_type": rule["type"],
                        "max_price": rule["easy_max"],
                        "cost_per_pack": round(price / rule["packs"], 2),
                        "priority": "EASY_STEAL",
                    }
            elif is_preorder:
                # Preventas de expansiones nuevas fuera de tu lista (solo formatos principales)
                if rule["type"] in [
                    "Booster Bundle (6)",
                    "Elite Trainer Box (9)",
                    "Booster Box (36)",
                    "Ultra / Super-Premium Collection",
                ]:
                    if price <= rule["scarce_msrp"]:
                        return {
                            "product_type": rule["type"],
                            "max_price": rule["scarce_msrp"],
                            "cost_per_pack": round(price / rule["packs"], 2),
                            "priority": "PREORDER",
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
        content = "@everyone 🔥 **DROP ESCASO A MSRP REAL**"
        color = 0xE74C3C  # Rojo
        prefix = "🔥 DROP MSRP"
    elif p == "SCARCE_DEAL":
        content = ""
        color = 0x3498DB  # Azul
        prefix = "💎 DEBAJO DE MERCADO"
    elif p == "EASY_STEAL":
        content = ""
        color = 0x2ECC71  # Verde
        prefix = "🏷️ GANGA PISO MX"
    else:
        content = ""
        color = 0x9B59B6  # Morado
        prefix = "🔮 PREVENTA NUEVA"

    embed = {
        "title": f"{prefix}: {item['title']}",
        "url": item["url"],
        "color": color,
        "fields": [
            {"name": "🏪 Tienda", "value": store_name, "inline": True},
            {"name": "💰 Precio", "value": f"${item['price']:,.2f} MXN", "inline": True},
            {"name": "🎯 Techo alerta", "value": f"${match_info['max_price']:,.0f} MXN", "inline": True},
            {"name": "📦 Formato", "value": match_info["product_type"], "inline": True},
            {"name": "🃏 Costo aprox./sobre", "value": f"~${match_info['cost_per_pack']:,.2f} MXN", "inline": True},
        ],
        "footer": {"text": "Monitor Pokémon TCG MX • Verifica que sea Inglés y producto sellado"},
    }
    if item.get("image"):
        embed["thumbnail"] = {"url": item["image"]}

    payload = {"embeds": [embed]}
    if content:
        payload["content"] = content

    resp = requests.post(DISCORD_WEBHOOK_URL, json=payload, timeout=10)
    resp.raise_for_status()


# ==========================================
# 3. ESCANEO Y MEMORIA DE RESTOCKS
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
                print(f"✅ Alerta [{match_info['priority']}]: {item['title']} (${price} MXN) en {store_name}")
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
