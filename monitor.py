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

# Tiendas TCG en México compatibles con Shopify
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

# Términos de búsqueda rápida en cada tienda (incluye preventas)
SEARCH_QUERIES = [
    "30th",
    "pitch black",
    "delta reign",
    "black bolt",
    "white flare",
    "black white",
    "preventa pokemon",
    "preorder pokemon",
]

# Expansiones principales que estás coleccionando
TARGET_SETS = [
    "30th anniversary",
    "30th celebration",
    "pitch black",
    "delta reign",
    "black & white",
    "black and white",
    "black bolt",
    "white flare",
]

# Palabras clave para detectar preventas generales (autofinanciamiento)
PREORDER_KEYWORDS = ["preventa", "preorder", "pre-order", "pre venta"]

# Palabras para descartar idiomas que no sean inglés
EXCLUDED_LANGS = [
    "español", "espanol", "esp", "castellano",
    "japonés", "japones", "jpn", "japanese",
    "coreano", "korean", "chino", "chinese",
]

# Precios techo (MSRP objetivo en MXN) y sobres para costo aproximado por sobre
PRODUCT_RULES = [
    {"type": "Booster Bundle", "keywords": ["booster bundle"], "max_regular": 680, "max_30th": 750, "packs": 6},
    {"type": "Elite Trainer Box", "keywords": ["elite trainer box", "trainer box", "etb"], "max_regular": 1300, "max_30th": 1450, "packs": 9},
    {"type": "Booster Box", "keywords": ["booster box", "booster display"], "max_regular": 3300, "max_30th": 3600, "packs": 36},
    {"type": "Ultra Premium Collection", "keywords": ["ultra premium", "upc"], "max_regular": 3200, "max_30th": 3200, "packs": 16},
    {"type": "Blister / 3-Pack", "keywords": ["3-pack", "3 pack", "blister", "tech sticker"], "max_regular": 350, "max_30th": 380, "packs": 3},
]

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
    t = title.lower()

    # 1. Descartar idiomas que no sean inglés
    if any(lang in t for lang in EXCLUDED_LANGS):
        return None

    # 2. Revisar si es uno de tus sets objetivo o una preventa general de Pokémon
    matched_set = next((s for s in TARGET_SETS if s in t), None)
    is_preorder = any(kw in t for kw in PREORDER_KEYWORDS) and ("pokemon" in t or "pokémon" in t)

    if not matched_set and not is_preorder:
        return None

    is_30th = bool(matched_set and "30th" in matched_set)

    # 3. Validar formato y precio techo
    for rule in PRODUCT_RULES:
        if any(kw in t for kw in rule["keywords"]):
            # Para preventas fuera de tus sets, ignorar blisters pequeños
            if not matched_set and rule["type"] == "Blister / 3-Pack":
                return None

            max_price = rule["max_30th"] if is_30th else rule["max_regular"]
            if price <= max_price:
                # Definir prioridad
                is_steal = price <= (max_price * 0.90)  # 10% o más debajo del techo
                if is_30th or (matched_set and is_steal):
                    priority = "HIGH"
                elif not matched_set and is_preorder:
                    priority = "PREORDER"
                else:
                    priority = "NORMAL"

                return {
                    "product_type": rule["type"],
                    "max_price": max_price,
                    "cost_per_pack": round(price / rule["packs"], 2),
                    "priority": priority,
                }
    return None


def fetch_store_candidates(store_url: str):
    """
    Devuelve (lista_de_productos_en_stock, exito_de_conexion).
    El booleano de éxito evita borrar el historial si la tienda se cayó temporalmente.
    """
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
        time.sleep(0.3)

    # Respaldo si suggest.json no devolvió nada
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
    priority = match_info["priority"]

    if priority == "HIGH":
        content = "@everyone 🔥 **DROP PRIORITARIO / GANGA**"
        color = 0xE74C3C  # Rojo
        prefix = "🔥 PRIORIDAD ALTA"
    elif priority == "PREORDER":
        content = ""
        color = 0x9B59B6  # Morado
        prefix = "🔮 PREVENTA DETECTADA"
    else:
        content = ""
        color = 0x2ECC71  # Verde
        prefix = "🚨 MSRP DETECTADO"

    embed = {
        "title": f"{prefix}: {item['title']}",
        "url": item["url"],
        "color": color,
        "fields": [
            {"name": "🏪 Tienda", "value": store_name, "inline": True},
            {"name": "💰 Precio", "value": f"${item['price']:,.2f} MXN", "inline": True},
            {"name": "🎯 Techo MSRP", "value": f"${match_info['max_price']:,.0f} MXN", "inline": True},
            {"name": "📦 Formato", "value": match_info["product_type"], "inline": True},
            {"name": "🃏 Costo aprox./sobre", "value": f"~${match_info['cost_per_pack']:,.2f} MXN", "inline": True},
        ],
        "footer": {"text": "Monitor Pokémon TCG MX • Verifica idioma Inglés antes de pagar"},
    }
    if item.get("image"):
        embed["thumbnail"] = {"url": item["image"]}

    payload = {"embeds": [embed]}
    if content:
        payload["content"] = content

    resp = requests.post(DISCORD_WEBHOOK_URL, json=payload, timeout=10)
    resp.raise_for_status()


# ==========================================
# 3. ESCANEO DE TIENDAS Y MEMORIA DE RESTOCKS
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
            # Si la tienda falló temporalmente, conservamos su historial intacto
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

            # Si ya estaba en stock al mismo precio, no repetir alerta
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

        # Limpiar productos de esta tienda que ya se agotaron (permite detectar restocks futuros)
        store_prefix = f"{store_name}_"
        expired_keys = [
            k for k in list(seen.keys())
            if k.startswith(store_prefix) and k not in current_active_keys
        ]
        for k in expired_keys:
            del seen[k]
            print(f"♻️ Agotado (liberado para futuro restock): {k}")

        time.sleep(1)

    save_seen(seen)
    print(f"Escaneo terminado. Alertas nuevas enviadas: {alerts_sent}")


if __name__ == "__main__":
    check_stores()
