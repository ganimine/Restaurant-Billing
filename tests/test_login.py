import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QDialog, QPushButton

from main import LoginChoiceDialog


class LoginChoiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_role_selection_screen_offers_admin_and_counter_login(self):
        dialog = LoginChoiceDialog("Test Restaurant")
        buttons = {button.text().splitlines()[0]: button for button in dialog.findChildren(QPushButton)}

        self.assertIn("Admin Login", buttons)
        self.assertIn("Counter Login", buttons)

        buttons["Counter Login"].click()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(dialog.role, "counter")


if __name__ == "__main__":
    unittest.main()
