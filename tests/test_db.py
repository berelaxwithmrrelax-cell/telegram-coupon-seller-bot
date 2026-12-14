"""Tests for CouponStore inventory, order workflow, and bot formatting helpers."""

import tempfile
import unittest
from pathlib import Path

import bot as coupon_bot
from db import CouponStore


class TestCouponStore(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.store = CouponStore(str(Path(self.tmpdir.name) / "test_coupons.db"))
        coupon_bot.STORE = self.store

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_full_order_and_atomic_delivery(self) -> None:
        pid = self.store.add_product("Netflix 1M", 199.0, "1 month voucher", "INR")
        added = self.store.add_codes(pid, ["CODE-AAA", "CODE-BBB"])
        self.assertEqual(added, 2)

        order = self.store.create_order(user_id=101, username="alice", product_id=pid)
        self.assertEqual(order.status, "pending_payment")

        pending = self.store.submit_payment_ref(order.id, user_id=101, payment_ref="UTR998877")
        self.assertEqual(pending.status, "pending_approval")

        delivered = self.store.approve_order(order.id)
        self.assertEqual(delivered.status, "delivered")
        self.assertEqual(delivered.delivered_code, "CODE-AAA")

        text, markup = coupon_bot._format_coupons_message()
        self.assertIn("Netflix 1M", text)
        self.assertIn("1 left", text)
        self.assertIsNotNone(markup)

        with self.assertRaises(ValueError):
            self.store.approve_order(order.id)

    def test_out_of_stock_rejected(self) -> None:
        pid = self.store.add_product("Empty Deal", 50.0)
        with self.assertRaises(ValueError):
            self.store.create_order(user_id=202, username="bob", product_id=pid)


if __name__ == "__main__":
    unittest.main()
