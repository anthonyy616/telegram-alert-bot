#!/usr/bin/env python3
"""
Telegram Price Alert Bot
Supports crypto (via CoinGecko) and forex (via exchangerate-api)
"""

import os
import json
import asyncio
import logging
from dotenv import load_dotenv
from typing import Optional
import aiohttp
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

load_dotenv()

# ── Config ──────────────────────────────────────────────────────────────────
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
if not TELEGRAM_TOKEN:
    log.error("TELEGRAM_TOKEN NOT FOUND! SET IT IN .env")
    exit(1)

# Free tier — no key needed for CoinGecko basic endpoints
COINGECKO_BASE = "https://api.coingecko.com/api/v3"

# Free exchangerate API (no key needed for basic pairs)
EXCHANGERATE_BASE = "https://open.er-api.com/v6/latest"

# How often to check prices (seconds)
POLL_INTERVAL = 60

# Persistent storage file
ALERTS_FILE = "alerts.json"

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(message)s",
    level=logging.INFO,
)
log = logging.getLogger(__name__)

# ── Alert storage ────────────────────────────────────────────────────────────
# Structure: { chat_id: [ {id, asset, asset_type, condition, target, triggered}, ... ] }
alerts: dict[str, list[dict]] = {}

def load_alerts():
    global alerts
    if os.path.exists(ALERTS_FILE):
        with open(ALERTS_FILE) as f:
            alerts = json.load(f)
    else:
        alerts = {}

def save_alerts():
    with open(ALERTS_FILE, "w") as f:
        json.dump(alerts, f, indent=2)

def next_id(chat_id: str) -> int:
    existing = alerts.get(chat_id, [])
    return max((a["id"] for a in existing), default=0) + 1

# ── Price fetching ───────────────────────────────────────────────────────────

# Map common ticker symbols to CoinGecko IDs
CRYPTO_ID_MAP = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "SOL": "solana",
    "BNB": "binancecoin",
    "XRP": "ripple",
    "ADA": "cardano",
    "DOGE": "dogecoin",
    "AVAX": "avalanche-2",
    "DOT": "polkadot",
    "MATIC": "matic-network",
    "LINK": "chainlink",
    "LTC": "litecoin",
    "UNI": "uniswap",
    "ATOM": "cosmos",
    "TON": "the-open-network",
}

async def fetch_crypto_price(symbol: str) -> Optional[float]:
    """Fetch USD price for a crypto symbol via CoinGecko."""
    coin_id = CRYPTO_ID_MAP.get(symbol.upper())
    if not coin_id:
        # Try using the symbol directly as a CoinGecko id
        coin_id = symbol.lower()

    url = f"{COINGECKO_BASE}/simple/price?ids={coin_id}&vs_currencies=usd"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as r:
                data = await r.json()
                return data.get(coin_id, {}).get("usd")
    except Exception as e:
        log.warning(f"Crypto price fetch failed for {symbol}: {e}")
        return None


async def fetch_forex_price(pair: str) -> Optional[float]:
    """
    Fetch forex rate. Pair format: EURUSD, GBPJPY, etc.
    We use the base currency and get the quote currency rate.
    """
    name = pair.upper()
    if len(name) != 6:
        return None
    base = name[0:3]
    quote = name[3:6]
    url = f"{EXCHANGERATE_BASE}/{base}"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as r:
                data = await r.json()
                if data.get("result") == "success":
                    return data["rates"].get(quote)
    except Exception as e:
        log.warning(f"Forex price fetch failed for {pair}: {e}")
    return None


async def fetch_price(asset: str, asset_type: str) -> Optional[float]:
    if asset_type == "crypto":
        return await fetch_crypto_price(asset)
    elif asset_type == "forex":
        return await fetch_forex_price(asset)
    return None

# ── Helpers ──────────────────────────────────────────────────────────────────

def detect_asset_type(asset: str) -> str:
    """Guess whether asset is crypto or forex."""
    name = asset.upper()
    # Forex pairs are exactly 6 chars like EURUSD
    if len(name) == 6 and name.isalpha():
        # Could be forex — check if it looks like a known currency pair structure
        # Heuristic: if it's in crypto map, treat as crypto
        asset_prefix = name[0:3]
        if asset_prefix not in CRYPTO_ID_MAP and asset_prefix not in ("BTC", "ETH"):
            return "forex"
    if name in CRYPTO_ID_MAP or len(name) <= 5:
        return "crypto"
    return "forex"


def format_price(price: float, asset_type: str) -> str:
    if asset_type == "forex":
        return f"{price:.5f}"
    if price >= 1000:
        return f"${price:,.2f}"
    if price >= 1:
        return f"${price:.4f}"
    return f"${price:.8f}"

# ── Commands ─────────────────────────────────────────────────────────────────

HELP_TEXT = """
📡 *Price Alert Bot*

*Commands:*
/add `<ASSET> <above|below> <price>` — Set an alert
/list — Show your active alerts  
/remove `<id>` — Remove an alert by ID
/price `<ASSET>` — Check current price right now
/help — Show this message

*Examples:*
`/add BTC above 70000`
`/add ETH below 3000`
`/add EURUSD above 1.10`
`/add SOLUSD below 150`

*Supported crypto:* BTC, ETH, SOL, BNB, XRP, ADA, DOGE, AVAX, DOT, LINK, LTC, UNI, ATOM, TON, MATIC
*Forex:* Any 6-letter pair like EURUSD, GBPUSD, USDJPY, GBPJPY...
"""


async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(HELP_TEXT, parse_mode="Markdown")


async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(HELP_TEXT, parse_mode="Markdown")


async def cmd_add(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = str(update.effective_chat.id)
    args = ctx.args

    if len(args) != 3:
        await update.message.reply_text(
            "Usage: `/add <ASSET> <above|below> <price>`\nExample: `/add BTC above 70000`",
            parse_mode="Markdown",
        )
        return

    asset, condition, target_str = args[0].upper(), args[1].lower(), args[2]

    if condition not in ("above", "below"):
        await update.message.reply_text("Condition must be `above` or `below`.", parse_mode="Markdown")
        return

    try:
        target = float(target_str.replace(",", ""))
    except ValueError:
        await update.message.reply_text("Invalid price. Use a number like `70000` or `1.0850`.", parse_mode="Markdown")
        return

    asset_type = detect_asset_type(asset)

    # Verify we can fetch this asset
    price = await fetch_price(asset, asset_type)
    if price is None:
        await update.message.reply_text(
            f"⚠️ Couldn't fetch price for *{asset}*. Check the symbol and try again.",
            parse_mode="Markdown",
        )
        return

    if chat_id not in alerts:
        alerts[chat_id] = []

    alert_id = next_id(chat_id)
    alerts[chat_id].append({
        "id": alert_id,
        "asset": asset,
        "asset_type": asset_type,
        "condition": condition,
        "target": target,
        "triggered": False,
    })
    save_alerts()

    current_str = format_price(price, asset_type)
    target_str_fmt = format_price(target, asset_type)
    emoji = "📈" if condition == "above" else "📉"

    await update.message.reply_text(
        f"✅ Alert #{alert_id} set!\n"
        f"{emoji} *{asset}* {condition} *{target_str_fmt}*\n"
        f"Current price: {current_str}",
        parse_mode="Markdown",
    )


async def cmd_list(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = str(update.effective_chat.id)
    user_alerts = [a for a in alerts.get(chat_id, []) if not a["triggered"]]

    if not user_alerts:
        await update.message.reply_text("You have no active alerts. Use /add to create one.")
        return

    lines = ["📋 *Your active alerts:*\n"]
    for a in user_alerts:
        emoji = "📈" if a["condition"] == "above" else "📉"
        target_fmt = format_price(a["target"], a["asset_type"])
        lines.append(f"*#{a['id']}* {emoji} {a['asset']} {a['condition']} {target_fmt}  `[{a['asset_type']}]`")

    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def cmd_remove(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = str(update.effective_chat.id)

    if not ctx.args or not ctx.args[0].isdigit():
        await update.message.reply_text("Usage: `/remove <id>`", parse_mode="Markdown")
        return

    alert_id = int(ctx.args[0])
    before = len(alerts.get(chat_id, []))
    alerts[chat_id] = [a for a in alerts.get(chat_id, []) if a["id"] != alert_id]

    if len(alerts.get(chat_id, [])) < before:
        save_alerts()
        await update.message.reply_text(f"🗑️ Alert #{alert_id} removed.")
    else:
        await update.message.reply_text(f"No alert with ID #{alert_id} found.")


async def cmd_price(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not ctx.args:
        await update.message.reply_text("Usage: `/price <ASSET>`\nExamples: `/price BTC`, `/price EURUSD`", parse_mode="Markdown")
        return

    asset = ctx.args[0].upper()
    asset_type = detect_asset_type(asset)

    await update.message.reply_text(f"Fetching price for *{asset}*...", parse_mode="Markdown")

    price = await fetch_price(asset, asset_type)
    if price is None:
        await update.message.reply_text(f"⚠️ Couldn't fetch price for *{asset}*.", parse_mode="Markdown")
        return

    price_str = format_price(price, asset_type)
    type_label = "🪙 Crypto" if asset_type == "crypto" else "💱 Forex"
    await update.message.reply_text(
        f"{type_label} | *{asset}*\nPrice: *{price_str}*",
        parse_mode="Markdown",
    )


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    load_alerts()

    app = Application.builder().token(TELEGRAM_TOKEN).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("add", cmd_add))
    app.add_handler(CommandHandler("list", cmd_list))
    app.add_handler(CommandHandler("remove", cmd_remove))
    app.add_handler(CommandHandler("price", cmd_price))

    # Start background polling loop
    app.job_queue.run_repeating(
        poll_alerts_job,
        interval=POLL_INTERVAL,
        first=10,
    )

    log.info("Bot starting...")
    app.run_polling(drop_pending_updates=True)


async def poll_alerts_job(context: ContextTypes.DEFAULT_TYPE):
    """Wrapper called by job_queue."""
    app = context.application
    for chat_id, user_alerts in list(alerts.items()):
        for alert in user_alerts:
            if alert["triggered"]:
                continue

            price = await fetch_price(alert["asset"], alert["asset_type"])
            if price is None:
                continue

            hit = (
                (alert["condition"] == "above" and price >= alert["target"]) or
                (alert["condition"] == "below" and price <= alert["target"])
            )

            if hit:
                alert["triggered"] = True
                save_alerts()

                emoji = "🚀" if alert["condition"] == "above" else "🔻"
                price_str = format_price(price, alert["asset_type"])
                target_str = format_price(alert["target"], alert["asset_type"])

                msg = (
                    f"{emoji} *ALERT TRIGGERED* #{alert['id']}\n\n"
                    f"*{alert['asset']}* is now {price_str}\n"
                    f"Your target: {alert['condition']} {target_str}"
                )
                try:
                    await app.bot.send_message(
                        chat_id=int(chat_id),
                        text=msg,
                        parse_mode="Markdown",
                    )
                    log.info(f"Alert fired: chat={chat_id} asset={alert['asset']} price={price}")
                except Exception as e:
                    log.error(f"Failed to send alert to {chat_id}: {e}")


if __name__ == "__main__":
    main()