import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from database import RestaurantDB
from main import MainWindow


class CounterOrderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_menu_click_adds_item_to_current_order_and_completed_order_history(self):
        with tempfile.TemporaryDirectory() as folder:
            db = RestaurantDB(Path(folder) / "restaurant.sqlite3")
            db.create_initial_users("owner", "admin-pass-123", "cashier", "cash-pass-123")
            cashier = db.authenticate("cashier", "cash-pass-123", "counter")
            window = MainWindow(db, cashier)
            product = db.list_products(available_only=True)[0]
            menu_button = window.product_grid.itemAt(0).widget()

            menu_button.click()

            self.assertEqual(window.cart_table.rowCount(), 1)
            self.assertEqual(window.cart_table.item(0, 0).text(), product["name"])
            self.assertEqual(window.cart_table.item(0, 1).text(), "1")

            with patch.object(window, "_show_receipt"):
                window.checkout()

            self.assertEqual(len(db.list_orders()), 1)
            self.assertEqual(window.orders_table.rowCount(), 1)
            window.close()


if __name__ == "__main__":
    unittest.main()
