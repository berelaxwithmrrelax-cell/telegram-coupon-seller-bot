"""Telegram Coupon Selling Bot powered by aiogram 3."""

from __future__ import annotations

import asyncio
import logging
import os

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from dotenv import load_dotenv

from db import CouponStore

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)


def _parse_admin_ids() -> set[int]:
    raw = os.getenv("ADMIN_IDS", "")
    return {int(p.strip()) for p in raw.split(",") if p.strip().isdigit()}


ADMIN_IDS = _parse_admin_ids()
PAYMENT_INFO = os.getenv("PAYMENT_INFO", "Send payment via UPI/Link configured by the store admin.")
STORE = CouponStore(os.getenv("DB_PATH", "coupons.db"))
router = Router()


def _is_admin(user_id: int | None) -> bool:
    return bool(user_id and user_id in ADMIN_IDS)


def _format_coupons_message() -> tuple[str, InlineKeyboardMarkup | None]:
    products = STORE.list_products(active_only=True)
    if not products:
        return "No coupons are listed right now. Please check back soon.", None

    lines = ["Available Coupons:\n"]
    buttons: list[list[InlineKeyboardButton]] = []
    for p in products:
        stock_label = f"{p.stock} left" if p.stock > 0 else "Out of stock"
        lines.append(f"#{p.id} - {p.title} ({p.price:.2f} {p.currency}) [{stock_label}]")
        if p.description:
            lines.append(f"   {p.description}")
        if p.stock > 0:
            buttons.append([InlineKeyboardButton(text=f"Buy #{p.id} - {p.title}", callback_data=f"buy:{p.id}")])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=buttons) if buttons else None


def _format_user_orders(user_id: int) -> str:
    orders = STORE.list_user_orders(user_id)
    if not orders:
        return "You have no orders yet. Use /coupons to browse deals."
    lines = ["Your Recent Orders:\n"]
    for o in orders:
        code_info = f" | Code: {o.delivered_code}" if o.delivered_code else ""
        lines.append(f"#{o.id} - {o.product_title} ({o.amount:.2f} {o.currency}) [{o.status}]{code_info}")
    return "\n".join(lines)


def _start_order_text(user_id: int, username: str, product_id: int) -> str:
    order = STORE.create_order(user_id=user_id, username=username, product_id=product_id)
    return (
        f"Order #{order.id} created for {order.product_title}\n"
        f"Amount: {order.amount:.2f} {order.currency}\n\n"
        f"Payment Instructions:\n{PAYMENT_INFO}\n\n"
        f"After paying, submit your reference:\n/pay {order.id} <transaction_ref>"
    )


@router.message(Command("start"))
async def cmd_start(message: Message) -> None:
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Browse Coupons", callback_data="menu:coupons")],
            [InlineKeyboardButton(text="My Orders", callback_data="menu:orders")],
        ]
    )
    await message.answer(
        "Welcome to the Coupon Store Bot!\n"
        "Browse available deals with /coupons or check your purchases with /myorders.",
        reply_markup=keyboard,
    )


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    text = (
        "Customer Commands:\n"
        "/coupons - List available coupons\n"
        "/buy <product_id> - Create an order\n"
        "/pay <order_id> <utr_or_ref> - Submit payment reference\n"
        "/myorders - View your orders and codes"
    )
    if message.from_user and _is_admin(message.from_user.id):
        text += (
            "\n\nAdmin Commands:\n"
            "/addproduct <title> | <price> | <description>\n"
            "/addcode <product_id> <code1,code2,...>\n"
            "/pending - List orders awaiting approval\n"
            "/approve <order_id> - Approve and deliver code\n"
            "/reject <order_id> - Reject an order"
        )
    await message.answer(text)


@router.message(Command("coupons"))
async def cmd_coupons(message: Message) -> None:
    text, markup = _format_coupons_message()
    await message.answer(text, reply_markup=markup)


@router.message(Command("buy"))
async def cmd_buy(message: Message, command: CommandObject) -> None:
    if not message.from_user:
        return
    arg = (command.args or "").strip()
    if not arg.isdigit():
        await message.answer("Usage: /buy <product_id>")
        return
    try:
        reply = _start_order_text(
            message.from_user.id,
            message.from_user.username or message.from_user.full_name,
            int(arg),
        )
    except ValueError as exc:
        reply = str(exc)
    await message.answer(reply)


@router.message(Command("pay"))
async def cmd_pay(message: Message, command: CommandObject, bot: Bot) -> None:
    if not message.from_user:
        return
    parts = (command.args or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[0].isdigit():
        await message.answer("Usage: /pay <order_id> <payment_reference>")
        return

    order_id = int(parts[0])
    try:
        order = STORE.submit_payment_ref(order_id, message.from_user.id, parts[1])
    except ValueError as exc:
        await message.answer(str(exc))
        return

    await message.answer(f"Payment reference saved for Order #{order.id}. Waiting for admin verification.")

    admin_markup = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Approve & Deliver", callback_data=f"approve:{order.id}"),
                InlineKeyboardButton(text="Reject", callback_data=f"reject:{order.id}"),
            ]
        ]
    )
    notify_text = (
        f"New Payment Verification Request\n"
        f"Order #{order.id} | {order.product_title}\n"
        f"Buyer: @{order.username} ({order.user_id})\n"
        f"Amount: {order.amount:.2f} {order.currency}\n"
        f"Reference: {order.payment_ref}"
    )
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(chat_id=admin_id, text=notify_text, reply_markup=admin_markup)
        except Exception as exc:
            logger.warning("Failed to notify admin %s: %s", admin_id, exc)


@router.message(Command("myorders"))
async def cmd_my_orders(message: Message) -> None:
    if not message.from_user:
        return
    await message.answer(_format_user_orders(message.from_user.id))


@router.message(Command("addproduct"))
async def cmd_add_product(message: Message, command: CommandObject) -> None:
    if not message.from_user or not _is_admin(message.from_user.id):
        return
    parts = [p.strip() for p in (command.args or "").split("|")]
    if len(parts) < 2 or not parts[0]:
        await message.answer("Usage: /addproduct <title> | <price> | <optional description>")
        return
    try:
        price = float(parts[1])
    except ValueError:
        await message.answer("Price must be a valid number.")
        return
    description = parts[2] if len(parts) > 2 else ""
    product_id = STORE.add_product(title=parts[0], price=price, description=description)
    await message.answer(f"Product #{product_id} added. Add codes with /addcode {product_id} CODE1,CODE2")


@router.message(Command("addcode"))
async def cmd_add_code(message: Message, command: CommandObject) -> None:
    if not message.from_user or not _is_admin(message.from_user.id):
        return
    parts = (command.args or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[0].isdigit():
        await message.answer("Usage: /addcode <product_id> <code1,code2,...>")
        return
    product_id = int(parts[0])
    raw_codes = parts[1].replace("\n", ",")
    try:
        added = STORE.add_codes(product_id, raw_codes.split(","))
    except ValueError as exc:
        await message.answer(str(exc))
        return
    await message.answer(f"Added {added} coupon code(s) to product #{product_id}.")


@router.message(Command("pending"))
async def cmd_pending(message: Message) -> None:
    if not message.from_user or not _is_admin(message.from_user.id):
        return
    orders = STORE.list_pending_orders()
    if not orders:
        await message.answer("No orders awaiting approval.")
        return
    for o in orders:
        markup = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(text="Approve & Deliver", callback_data=f"approve:{o.id}"),
                    InlineKeyboardButton(text="Reject", callback_data=f"reject:{o.id}"),
                ]
            ]
        )
        await message.answer(
            f"Order #{o.id} - {o.product_title} ({o.amount:.2f} {o.currency})\n"
            f"Buyer: @{o.username} ({o.user_id}) | Ref: {o.payment_ref}",
            reply_markup=markup,
        )


async def _handle_approval(order_id: int, approve: bool, bot: Bot) -> str:
    try:
        if approve:
            order = STORE.approve_order(order_id)
            await bot.send_message(
                chat_id=order.user_id,
                text=(
                    f"Payment verified for Order #{order.id} ({order.product_title})!\n"
                    f"Your coupon code: {order.delivered_code}"
                ),
            )
            return f"Order #{order.id} approved and code delivered to user {order.user_id}."
        order = STORE.reject_order(order_id)
        await bot.send_message(
            chat_id=order.user_id,
            text=f"Order #{order.id} ({order.product_title}) was rejected. Contact support if needed.",
        )
        return f"Order #{order.id} rejected."
    except ValueError as exc:
        return str(exc)


@router.message(Command("approve"))
async def cmd_approve(message: Message, command: CommandObject, bot: Bot) -> None:
    if not message.from_user or not _is_admin(message.from_user.id):
        return
    arg = (command.args or "").strip()
    if not arg.isdigit():
        await message.answer("Usage: /approve <order_id>")
        return
    await message.answer(await _handle_approval(int(arg), True, bot))


@router.message(Command("reject"))
async def cmd_reject(message: Message, command: CommandObject, bot: Bot) -> None:
    if not message.from_user or not _is_admin(message.from_user.id):
        return
    arg = (command.args or "").strip()
    if not arg.isdigit():
        await message.answer("Usage: /reject <order_id>")
        return
    await message.answer(await _handle_approval(int(arg), False, bot))


@router.callback_query(F.data.startswith("menu:"))
async def cb_menu(query: CallbackQuery) -> None:
    await query.answer()
    if not query.message:
        return
    target = (query.data or "").split(":", 1)[1]
    if target == "coupons":
        text, markup = _format_coupons_message()
        await query.message.answer(text, reply_markup=markup)
    elif target == "orders":
        await query.message.answer(_format_user_orders(query.from_user.id))


@router.callback_query(F.data.startswith("buy:"))
async def cb_buy(query: CallbackQuery) -> None:
    await query.answer()
    if not query.message:
        return
    val = (query.data or "").split(":", 1)[1]
    if not val.isdigit():
        return
    try:
        reply = _start_order_text(
            query.from_user.id,
            query.from_user.username or query.from_user.full_name,
            int(val),
        )
    except ValueError as exc:
        reply = str(exc)
    await query.message.answer(reply)


@router.callback_query(F.data.startswith(("approve:", "reject:")))
async def cb_approval(query: CallbackQuery, bot: Bot) -> None:
    await query.answer()
    if not _is_admin(query.from_user.id):
        if query.message:
            await query.message.answer("Admin access required.")
        return
    action, _, val = (query.data or "").partition(":")
    if not val.isdigit():
        return
    msg = await _handle_approval(int(val), action == "approve", bot)
    if query.message:
        await query.message.edit_text(msg)


async def main() -> None:
    token = os.getenv("BOT_TOKEN")
    if not token:
        raise RuntimeError("BOT_TOKEN environment variable is not set.")

    bot = Bot(token=token)
    dp = Dispatcher()
    dp.include_router(router)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
