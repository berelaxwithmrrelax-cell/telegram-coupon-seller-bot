# Telegram Coupon Selling Bot

[![Tests](https://github.com/berelaxwithmrrelax-cell/telegram-coupon-seller-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/berelaxwithmrrelax-cell/telegram-coupon-seller-bot/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](./LICENSE)

A Python Telegram bot (`aiogram` + `SQLite`) for selling digital coupon codes with stock tracking, payment reference verification, and instant atomic code delivery on admin approval.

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
   python -m unittest discover -s tests -v
   ```
