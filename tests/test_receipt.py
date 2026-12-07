import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QTextFormat
from PySide6.QtWidgets import QApplication

from database import RestaurantDB
from main import MainWindow


class ReceiptCopyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_bill_document_has_customer_and_kitchen_copies_on_separate_pages(self):
        with tempfile.TemporaryDirectory() as folder:
            db = RestaurantDB(Path(folder) / "restaurant.sqlite3")
            db.save_settings({"restaurant_name": "Test Kitchen"})
            window = MainWindow(db, {
                "id": 1,
                "role": "counter",
                "display_name": "Test Cashier",
            })
            order = {
                "order_number": 12,
                "created_at": "2026-12-05 12:00",
                "order_type": "Takeaway",
                "table_name": None,
                "subtotal": 100.0,
                "tax": 0.0,
                "discount": 0.0,
                "total": 100.0,
                "payment_method": "Cash",
                "cashier": "Test Cashier",
                "notes": "",
                "items": [{
                    "item_name": "Burger",
                    "quantity": 1,
                    "unit_price": 100.0,
                }],
                "payments": [],
            }
            document = window._order_copies_document(order)
            self.assertIn("CUSTOMER COPY", document.toPlainText())
            self.assertIn("KITCHEN COPY", document.toPlainText())
            block = document.begin()
            kitchen_block = None
            while block.isValid():
                if "KITCHEN COPY" in block.text():
                    kitchen_block = block
                    break
                block = block.next()
            self.assertIsNotNone(kitchen_block)
            self.assertEqual(
                kitchen_block.blockFormat().pageBreakPolicy(),
                QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore,
            )
            window.close()


if __name__ == "__main__":
    unittest.main()
