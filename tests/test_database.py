import tempfile
import unittest
from pathlib import Path
import sqlite3
from contextlib import closing

from database import RestaurantDB


class RestaurantDBTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = RestaurantDB(Path(self.temp.name) / "test.sqlite3")
        self.db.create_initial_users("owner", "admin-pass-123", "cashier", "cash-pass-123")

    def tearDown(self):
        self.temp.cleanup()

    def test_password_authentication_is_role_scoped(self):
        self.assertIsNotNone(self.db.authenticate("owner", "admin-pass-123", "admin"))
        self.assertIsNone(self.db.authenticate("owner", "admin-pass-123", "counter"))
        self.assertIsNone(self.db.authenticate("owner", "wrong-pass-123", "admin"))

    def test_preloaded_menu_has_bundled_photo_keys(self):
        menu = self.db.list_products()
        self.assertGreaterEqual(len(menu), 8)
        self.assertTrue(all(item["image_key"].endswith(".jpg") for item in menu))

    def test_order_uses_saved_price_tax_and_marks_table_occupied(self):
        self.db.save_category("Meals")
        category_id = next(item["id"] for item in self.db.list_categories() if item["name"] == "Meals")
        self.db.save_product("Lunch", category_id, 100, 5, True)
        product = next(item for item in self.db.list_products() if item["name"] == "Lunch")
        table = self.db.list_tables()[0]
        cashier = self.db.authenticate("cashier", "cash-pass-123", "counter")

        order = self.db.create_order(
            "Dine-in", table["id"],
            [{"product_id": product["id"], "quantity": 2, "price": 0.01}],
            "Cash", 10, "No onions", cashier["id"],
        )

        self.assertEqual(order["subtotal"], 200)
        self.assertEqual(order["tax"], 10)
        self.assertEqual(order["discount"], 20)
        self.assertEqual(order["total"], 190)
        self.assertEqual(order["items"][0]["unit_price"], 100)
        self.assertEqual(self.db.list_tables()[0]["status"], "Occupied")

    def test_split_payment_is_saved_and_reported_by_method(self):
        self.db.save_product("Lunch", None, 100, 0, True)
        product = next(item for item in self.db.list_products() if item["name"] == "Lunch")
        cashier = self.db.authenticate("cashier", "cash-pass-123", "counter")

        order = self.db.create_order(
            "Takeaway", None, [{"product_id": product["id"], "quantity": 1}],
            "Cash", 0, "", cashier["id"],
            [{"method": "Cash", "amount": 40}, {"method": "UPI", "amount": 60}],
        )

        self.assertEqual(order["payment_method"], "Split")
        self.assertEqual([payment["amount"] for payment in order["payments"]], [40, 60])
        report = self.db.sales_summary(order["created_at"][:10], order["created_at"][:10])
        self.assertEqual(
            {row["payment_method"]: row["total"] for row in report["payment_methods"]},
            {"Cash": 40, "UPI": 60},
        )

    def test_recipe_stock_is_deducted_on_payment_and_restored_on_cancellation(self):
        product = next(item for item in self.db.list_products() if item["name"] == "Classic Veg Burger")
        cashier = self.db.authenticate("cashier", "cash-pass-123", "counter")
        ingredient_id = self.db.save_ingredient("Bun test", "pcs", 1, 8, 3, user_id=cashier["id"])
        self.db.save_recipe(product["id"], ingredient_id, 1)

        order = self.db.create_order(
            "Takeaway", None, [{"product_id": product["id"], "quantity": 2}],
            "Cash", 0, "", cashier["id"],
        )

        stock = next(i["on_hand"] for i in self.db.list_ingredients() if i["id"] == ingredient_id)
        self.assertEqual(stock, 1)
        self.db.cancel_order(order["id"])
        stock = next(i["on_hand"] for i in self.db.list_ingredients() if i["id"] == ingredient_id)
        self.assertEqual(stock, 3)
        self.assertEqual(
            [movement["movement_type"] for movement in self.db.list_stock_movements()[:2]],
            ["Order reversal", "Sale"],
        )

    def test_order_is_rejected_if_recipe_needs_more_stock_than_available(self):
        product = next(item for item in self.db.list_products() if item["name"] == "Classic Veg Burger")
        cashier = self.db.authenticate("cashier", "cash-pass-123", "counter")
        ingredient_id = self.db.save_ingredient("Scarce test", "g", 0, 1, 0, user_id=cashier["id"])
        self.db.save_recipe(product["id"], ingredient_id, 50)

        with self.assertRaisesRegex(ValueError, "Insufficient stock"):
            self.db.create_order(
                "Takeaway", None, [{"product_id": product["id"], "quantity": 1}],
                "Cash", 0, "", cashier["id"],
            )
        self.assertEqual(len(self.db.list_orders()), 0)

    def test_cancellation_requires_existing_order_and_keeps_history(self):
        self.db.save_product("Tea", None, 20, 0, True)
        item = next(product for product in self.db.list_products() if product["name"] == "Tea")
        cashier = self.db.authenticate("cashier", "cash-pass-123", "counter")
        order = self.db.create_order(
            "Takeaway", None, [{"product_id": item["id"], "quantity": 1}],
            "UPI", 0, "", cashier["id"],
        )
        self.db.cancel_order(order["id"])
        self.assertEqual(self.db.list_orders()[0]["status"], "Cancelled")
        with self.assertRaises(ValueError):
            self.db.cancel_order("missing")

    def test_backup_restore_round_trip(self):
        self.db.save_category("Snacks")
        backup = Path(self.temp.name) / "backup.sqlite3"
        self.db.backup(backup)
        self.db.save_category("Temporary")
        self.db.restore(backup)
        categories = [row["name"] for row in self.db.list_categories()]
        self.assertIn("Snacks", categories)
        self.assertNotIn("Temporary", categories)

    def test_daily_backup_prompt_is_due_once_per_day_when_skipped(self):
        self.assertTrue(self.db.daily_backup_prompt_due())
        self.db.mark_daily_backup_prompted()
        self.assertFalse(self.db.daily_backup_prompt_due())

        self.db.save_settings({
            "last_backup_prompt": "2000-01-01",
            "last_auto_backup": "2000-01-01",
        })
        self.assertTrue(self.db.daily_backup_prompt_due())

    def test_manual_backup_suppresses_the_daily_prompt(self):
        self.db.automatic_backup()
        self.assertFalse(self.db.daily_backup_prompt_due())

    def test_confirmed_daily_backup_captures_data_and_suppresses_repeat(self):
        self.db.save_category("Backup category")
        self.db.save_product("Backup meal", None, 100, 5, True)
        cashier = self.db.authenticate("cashier", "cash-pass-123", "counter")
        ingredient_id = self.db.save_ingredient(
            "Backup ingredient", "g", 2, 1, opening_stock=20, user_id=cashier["id"],
        )
        meal = next(product for product in self.db.list_products() if product["name"] == "Backup meal")
        self.db.create_order(
            "Takeaway", None, [{"product_id": meal["id"], "quantity": 1}],
            "Cash", 0, "", cashier["id"],
        )
        backup = self.db.automatic_backup_if_due()

        self.assertIsNotNone(backup)
        self.assertTrue(backup.is_file())
        self.assertIsNone(self.db.automatic_backup_if_due())
        self.assertFalse(self.db.daily_backup_prompt_due())

        with closing(sqlite3.connect(backup)) as snapshot:
            category = snapshot.execute(
                "SELECT 1 FROM categories WHERE name='Backup category'"
            ).fetchone()
            settings = snapshot.execute(
                "SELECT 1 FROM settings WHERE key='restaurant_name'"
            ).fetchone()
            orders = snapshot.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
            stock = snapshot.execute(
                "SELECT on_hand FROM ingredients WHERE id=?", (ingredient_id,)
            ).fetchone()[0]
            stock_movements = snapshot.execute("SELECT COUNT(*) FROM stock_movements").fetchone()[0]
        self.assertIsNotNone(category)
        self.assertIsNotNone(settings)
        self.assertEqual(orders, 1)
        self.assertEqual(stock, 20)
        self.assertGreater(stock_movements, 0)


if __name__ == "__main__":
    unittest.main()
