import json
import os
import time
from pathlib import Path
import requests

# ==========================================
# 1. CONFIGURACIÓN PRINCIPAL
# ==========================================
DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "PEGA_AQUI_TU_WEBHOOK_DE_DISCORD")

# Tiendas TCG en México que usan Shopify (puedes agregar más).
# Tip: para saber si una tienda sirve, abre https://tienda.com/products.json?limit=1 en tu navegador.
STORES = [
    {"name": "Colecciona MX", "url": "https://colecciona.mx"},
    {"name": "Mandrake Juegos (GDL)", "url": "https://mandrakejuegos.com"},
    {"name": "La TCGeria (GDL)", "url": "https://latcgeria.com"},
]

# Expansiones que estás cazando
TARGET_SETS = [
    "30th anniversary",
    "30th celebration",
    "pitch black",
    "delta reign",
    "black & white",
    "black and white",
]

# Palabras para descartar otros idiomas
EXCLUDED_LANGS = [
    "español", "espanol", "esp", "castellano",
    "japonés", "japones", "jpn", "japanese",
    "coreano", "korean", "chino", "chinese",
]

# Precios techo (MSRP objetivo en MXN) y sobres aproximados para calcular costo/sobre
PRODUCT_RULES = [
    {"type": "Booster Bundle", "keywords": ["booster bundle"], "max_regular": 6800, "max_30th": 750, "packs": 6},
    {"type": "Elite Trainer Box", "keywords": ["elite trainer box", "etb"], "max_regular": 1300, "max_30th": 1450, "packs": 9},
    {"type": "Booster Box", "keywords": ["booster box"], "max_regular": 3300, "max_30th": 3600, "packs": 36},
    {"type": "Ultra Premium Collection", "keywords": ["ultra premium", "upc"], "max_regular": 3200, "max_30th": 3200, "packs": 16},
    {"type": "Blister / 3-Pack", "keywords": ["3-pack", "3 pack", "blister", "tech sticker"], "max_regular": 350, "max_30th": 380, "packs": 3},
]

SEEN_FILE = Path("seen_products.json")
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; PokemonMSRPMonitor/1.0)"}


# ==========================================
# 2. FUNCIONES DE APOYO
# ==========================================
def load_seen() -> dict:
    if SEEN_FILE.exists():
        return json.loads(SEEN_FILE.read_text(encoding="utf-8"))
    return {}


def save_seen(seen: dict) -> None:
    SEEN_FILE.write_text(json.dumps(seen, indent=2), encoding="utf-8")


def matches_filters(title: str, price: float):
    t = title.lower()

    # 1. Descartar idiomas que no sean inglés
    if any(lang in t for lang in EXCLUDED_LANGS):
        return None

    # 2. Verificar que sea una de tus expansiones objetivo
    matched_set = next((s for s in TARGET_SETS if s in t), None)
    if not matched_set:
        return None

    # 3. Identificar tipo de producto y validar precio techo
    is_30th = "30th" in matched_set
    for rule in PRODUCT_RULES:
        if any(kw in t for kw in rule["keywords"]):
            max_price = rule["max_30th"] if is_30th else rule["max_regular"]
            if price <= max_price:
                return {
                    "product_type": rule["type"],
                    "max_price": max_price,
                    "cost_per_pack": round(price / rule["packs"], 2),
                }
    return None


def send_discord_alert(store_name: str, product: dict, variant: dict, match_info: dict, product_url: str):
    price = float(variant["price"])
    image_url = product["images"][0]["src"] if product.get("images") else None

    embed = {
        "title": f"🚨 MSRP Detectado: {product['title']}",
        "url": product_url,
        "color": 0x2ECC71,  # Verde
        "fields": [
            {"name": "🏪 Tienda", "value": store_name, "inline": True},
            {"name": "💰 Precio", "value": f"${price:,.2f} MXN", "inline": True},
            {"name": "🎯 Techo MSRP", "value": f"${match_info['max_price']:,.0f} MXN", "inline": True},
            {"name": "📦 Formato", "value": match_info["product_type"], "inline": True},
            {"name": "🃏 Costo aprox./sobre", "value": f"~${match_info['cost_per_pack']:,.2f} MXN", "inline": True},
        ],
        "footer": {"text": "Monitor Pokémon TCG MX • Verifica que diga Inglés antes de pagar"},
    }
    if image_url:
        embed["thumbnail"] = {"url": image_url}

    resp = requests.post(DISCORD_WEBHOOK_URL, json={"embeds": [embed]}, timeout=10)
    resp.raise_for_status()


# ==========================================
# 3. ESCANEO DE TIENDAS
# ==========================================
def check_stores():
    if "PEGA_AQUI" in DISCORD_WEBHOOK_URL:
        print("❌ Configura DISCORD_WEBHOOK_URL antes de ejecutar.")
        return

    seen = load_seen()
    alerts_sent = 0

    for store in STORES:
        endpoint = f"{store['url'].rstrip('/')}/products.json?limit=250"
        try:
            resp = requests.get(endpoint, headers=HEADERS, timeout=15)
            resp.raise_for_status()
            products = resp.json().get("products", [])
        except Exception as e:
            print(f"⚠️ Error consultando {store['name']}: {e}")
            continue

        for product in products:
            title = product.get("title", "")
            handle = product.get("handle", "")
            product_url = f"{store['url'].rstrip('/')}/products/{handle}"

            for variant in product.get("variants", []):
                if not variant.get("available"):
                    continue

                try:
                    price = float(variant.get("price", 0))
                except ValueError:
                    continue

                if price <= 0:
                    continue

                match_info = matches_filters(title, price)
                if not match_info:
                    continue

                # Clave única por variante + precio (si baja de precio, vuelve a avisar)
                key = f"{store['name']}_{variant['id']}"
                if seen.get(key) == price:
                    continue

                try:
                    send_discord_alert(store["name"], product, variant, match_info, product_url)
                    seen[key] = price
                    alerts_sent += 1
                    print(f"✅ Alerta enviada: {title} (${price} MXN) en {store['name']}")
                    time.sleep(1)  # Evitar rate limit de Discord
                except Exception as e:
                    print(f"⚠️ Error enviando a Discord: {e}")

        time.sleep(1.5)  # Pausa cortés entre tiendas

    save_seen(seen)
    print(f"Escaneo terminado. Alertas nuevas enviadas: {alerts_sent}")


if __name__ == "__main__":
    check_stores()
