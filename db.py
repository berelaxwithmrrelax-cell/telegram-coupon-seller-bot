"""SQLite storage layer for the Telegram Coupon Selling Bot."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator


@dataclass(frozen=True)
class Product:
    id: int
    title: str
    description: str
    price: float
    currency: str
    stock: int


@dataclass(frozen=True)
class Order:
    id: int
    user_id: int
    username: str
    product_id: int
    product_title: str
    amount: float
    currency: str
    payment_ref: str | None
    status: str
    delivered_code: str | None
    created_at: str


class CouponStore:
    """Manages coupon products, inventory codes, and customer orders."""

    def __init__(self, db_path: str = "coupons.db") -> None:
        self.db_path = db_path
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS products (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    price REAL NOT NULL CHECK(price >= 0),
                    currency TEXT NOT NULL DEFAULT 'INR',
                    active INTEGER NOT NULL DEFAULT 1
                );

                CREATE TABLE IF NOT EXISTS coupon_codes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
                    code TEXT NOT NULL,
                    is_sold INTEGER NOT NULL DEFAULT 0,
                    order_id INTEGER
                );

                CREATE TABLE IF NOT EXISTS orders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    username TEXT NOT NULL DEFAULT '',
                    product_id INTEGER NOT NULL REFERENCES products(id),
                    amount REAL NOT NULL,
                    currency TEXT NOT NULL,
                    payment_ref TEXT,
                    status TEXT NOT NULL DEFAULT 'pending_payment',
                    delivered_code TEXT,
                    created_at TEXT NOT NULL DEFAULT (datetime('now'))
                );
                """
            )

    def add_product(
        self,
        title: str,
        price: float,
        description: str = "",
        currency: str = "INR",
    ) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO products (title, description, price, currency) VALUES (?, ?, ?, ?)",
                (title.strip(), description.strip(), price, currency.strip().upper()),
            )
            return int(cur.lastrowid)

    def add_codes(self, product_id: int, codes: list[str]) -> int:
        cleaned = [c.strip() for c in codes if c.strip()]
        if not cleaned:
            return 0
        with self._connect() as conn:
            exists = conn.execute("SELECT 1 FROM products WHERE id = ?", (product_id,)).fetchone()
            if not exists:
                raise ValueError(f"Product {product_id} does not exist.")
            conn.executemany(
                "INSERT INTO coupon_codes (product_id, code) VALUES (?, ?)",
                [(product_id, c) for c in cleaned],
            )
            return len(cleaned)

    def list_products(self, active_only: bool = True) -> list[Product]:
        where = "WHERE p.active = 1" if active_only else ""
        query = f"""
            SELECT p.id, p.title, p.description, p.price, p.currency,
                   COUNT(c.id) AS stock
            FROM products p
            LEFT JOIN coupon_codes c ON c.product_id = p.id AND c.is_sold = 0
            {where}
            GROUP BY p.id
            ORDER BY p.id ASC
        """
        with self._connect() as conn:
            rows = conn.execute(query).fetchall()
        return [
            Product(
                id=row["id"],
                title=row["title"],
                description=row["description"],
                price=row["price"],
                currency=row["currency"],
                stock=row["stock"],
            )
            for row in rows
        ]

    def get_product(self, product_id: int) -> Product | None:
        query = """
            SELECT p.id, p.title, p.description, p.price, p.currency,
                   COUNT(c.id) AS stock
            FROM products p
            LEFT JOIN coupon_codes c ON c.product_id = p.id AND c.is_sold = 0
            WHERE p.id = ? AND p.active = 1
            GROUP BY p.id
        """
        with self._connect() as conn:
            row = conn.execute(query, (product_id,)).fetchone()
        if not row:
            return None
        return Product(
            id=row["id"],
            title=row["title"],
            description=row["description"],
            price=row["price"],
            currency=row["currency"],
            stock=row["stock"],
        )

    def create_order(self, user_id: int, username: str, product_id: int) -> Order:
        product = self.get_product(product_id)
        if not product:
            raise ValueError("Coupon product not found.")
        if product.stock <= 0:
            raise ValueError("This coupon is currently out of stock.")

        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO orders (user_id, username, product_id, amount, currency, status)
                VALUES (?, ?, ?, ?, ?, 'pending_payment')
                """,
                (user_id, username or str(user_id), product.id, product.price, product.currency),
            )
            order_id = int(cur.lastrowid)
        order = self.get_order(order_id)
        assert order is not None
        return order

    def submit_payment_ref(self, order_id: int, user_id: int, payment_ref: str) -> Order:
        ref = payment_ref.strip()
        if not ref:
            raise ValueError("Payment reference cannot be empty.")
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, user_id, status FROM orders WHERE id = ?",
                (order_id,),
            ).fetchone()
            if not row or row["user_id"] != user_id:
                raise ValueError("Order not found.")
            if row["status"] not in ("pending_payment", "pending_approval"):
                raise ValueError(f"Order #{order_id} is already {row['status']}.")
            conn.execute(
                "UPDATE orders SET payment_ref = ?, status = 'pending_approval' WHERE id = ?",
                (ref, order_id),
            )
        order = self.get_order(order_id)
        assert order is not None
        return order

    def approve_order(self, order_id: int) -> Order:
        """Atomically reserves one unsold coupon code and marks the order delivered."""
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            order_row = conn.execute(
                "SELECT id, product_id, status FROM orders WHERE id = ?",
                (order_id,),
            ).fetchone()
            if not order_row:
                raise ValueError(f"Order #{order_id} not found.")
            if order_row["status"] == "delivered":
                raise ValueError(f"Order #{order_id} is already delivered.")
            if order_row["status"] == "rejected":
                raise ValueError(f"Order #{order_id} was rejected.")

            code_row = conn.execute(
                """
                SELECT id, code FROM coupon_codes
                WHERE product_id = ? AND is_sold = 0
                ORDER BY id ASC
                LIMIT 1
                """,
                (order_row["product_id"],),
            ).fetchone()
            if not code_row:
                raise ValueError("No coupon codes left in stock for this product.")

            conn.execute(
                "UPDATE coupon_codes SET is_sold = 1, order_id = ? WHERE id = ?",
                (order_id, code_row["id"]),
            )
            conn.execute(
                "UPDATE orders SET status = 'delivered', delivered_code = ? WHERE id = ?",
                (code_row["code"], order_id),
            )
        order = self.get_order(order_id)
        assert order is not None
        return order

    def reject_order(self, order_id: int) -> Order:
        with self._connect() as conn:
            row = conn.execute("SELECT id, status FROM orders WHERE id = ?", (order_id,)).fetchone()
            if not row:
                raise ValueError(f"Order #{order_id} not found.")
            if row["status"] == "delivered":
                raise ValueError(f"Order #{order_id} is already delivered.")
            conn.execute("UPDATE orders SET status = 'rejected' WHERE id = ?", (order_id,))
        order = self.get_order(order_id)
        assert order is not None
        return order

    def get_order(self, order_id: int) -> Order | None:
        return self._fetch_orders("WHERE o.id = ?", (order_id,), limit=1)[0] if self._fetch_orders("WHERE o.id = ?", (order_id,), limit=1) else None

    def list_user_orders(self, user_id: int) -> list[Order]:
        return self._fetch_orders("WHERE o.user_id = ?", (user_id,), limit=20)

    def list_pending_orders(self) -> list[Order]:
        return self._fetch_orders("WHERE o.status = 'pending_approval'", (), limit=25)

    def _fetch_orders(self, where_sql: str, params: tuple, limit: int) -> list[Order]:
        query = f"""
            SELECT o.id, o.user_id, o.username, o.product_id, p.title AS product_title,
                   o.amount, o.currency, o.payment_ref, o.status, o.delivered_code, o.created_at
            FROM orders o
            JOIN products p ON p.id = o.product_id
            {where_sql}
            ORDER BY o.id DESC
            LIMIT ?
        """
        with self._connect() as conn:
            rows = conn.execute(query, (*params, limit)).fetchall()
        return [
            Order(
                id=row["id"],
                user_id=row["user_id"],
                username=row["username"],
                product_id=row["product_id"],
                product_title=row["product_title"],
                amount=row["amount"],
                currency=row["currency"],
                payment_ref=row["payment_ref"],
                status=row["status"],
                delivered_code=row["delivered_code"],
                created_at=row["created_at"],
            )
            for row in rows
        ]
