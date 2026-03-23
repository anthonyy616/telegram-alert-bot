# 📡 Telegram Price Alert Bot

A simple Telegram bot that monitors crypto and forex prices and sends you alerts.

**No paid APIs needed.** Uses CoinGecko (free) for crypto and open.er-api.com (free) for forex.

---

## Setup

### 1. Get a Telegram Bot Token

1. Open Telegram and search for **@BotFather**
2. Send `/newbot` and follow the prompts
3. Copy the token it gives you (looks like `123456789:ABCdef...`)

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Set your token

Either export it as an environment variable:

```bash
export TELEGRAM_TOKEN="your_token_here"
python bot.py
```

Or edit `bot.py` line 19 directly:
```python
TELEGRAM_TOKEN = "your_token_here"
```

---

## Bot Commands

| Command | Description |
|---|---|
| `/add BTC above 70000` | Alert when BTC goes above $70,000 |
| `/add ETH below 3000` | Alert when ETH drops below $3,000 |
| `/add EURUSD above 1.10` | Alert when EUR/USD exceeds 1.10 |
| `/list` | Show all your active alerts |
| `/remove 2` | Remove alert #2 |
| `/price BTC` | Check current BTC price instantly |
| `/price EURUSD` | Check current EUR/USD rate |

---

## Supported Assets

**Crypto:** BTC, ETH, SOL, BNB, XRP, ADA, DOGE, AVAX, DOT, LINK, LTC, UNI, ATOM, TON, MATIC

**Forex:** Any 6-letter pair — EURUSD, GBPUSD, USDJPY, GBPJPY, USDTRY, AUDUSD, etc.

---

## Run on startup (Linux)

To keep it running via systemd:

```bash
sudo nano /etc/systemd/system/pricebot.service
```

Paste:
```ini
[Unit]
Description=Telegram Price Alert Bot
After=network.target

[Service]
User=YOUR_USERNAME
WorkingDirectory=/path/to/price_alert_bot
ExecStart=/usr/bin/python3 /path/to/price_alert_bot/bot.py
Environment=TELEGRAM_TOKEN=your_token_here
Restart=always

[Install]
WantedBy=multi-user.target
```

Then:
```bash
sudo systemctl enable pricebot
sudo systemctl start pricebot
```

---

## Notes

- Alerts check every **60 seconds** (change `POLL_INTERVAL` in bot.py)
- Once triggered, an alert is marked done (won't fire again)
- Alerts persist across restarts in `alerts.json`
- CoinGecko free tier has rate limits — if you add many assets, increase `POLL_INTERVAL`