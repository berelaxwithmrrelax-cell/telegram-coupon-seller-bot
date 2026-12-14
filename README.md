# Telegram Coupon Selling Bot

A Python Telegram bot for selling digital coupon codes with SQLite inventory tracking, payment reference verification, and instant automated code delivery on admin approval.

## Features
- Browse active coupons and live stock counts (`/coupons`)
- Order creation and payment reference submission (`/buy`, `/pay`)
- Atomic coupon code inventory management (`/addproduct`, `/addcode`)
- One-click inline admin approval and automatic code delivery (`/pending`, `/approve`, `/reject`)
- Buyer order history (`/myorders`)

## Setup
1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and fill in:
   - `BOT_TOKEN` from [@BotFather](https://t.me/BotFather)
   - `ADMIN_IDS` (your numeric Telegram user ID)
   - `PAYMENT_INFO` (instructions shown to buyers)
3. Run the bot:
   ```bash
   python bot.py
   ```
4. Run unit tests:
   ```bash
   python -m unittest discover -s tests
   ```
