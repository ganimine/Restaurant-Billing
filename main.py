"""Offline restaurant billing desktop application."""

from __future__ import annotations

import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QDate, QSize, QRectF
from PySide6.QtGui import (
    QColor, QFont, QIcon, QPainter, QPainterPath, QPen,
    QTextBlockFormat, QTextCursor, QTextDocument, QTextFormat,
)
from PySide6.QtPrintSupport import QPrintDialog, QPrinter, QPrinterInfo
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox,
    QFileDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QMainWindow, QMessageBox, QPushButton, QSpinBox, QDoubleSpinBox,
    QStackedWidget, QTabWidget, QTableWidget, QTableWidgetItem, QTextEdit,
    QVBoxLayout, QWidget, QHeaderView, QAbstractItemView, QScrollArea, QToolButton,
)

from database import RestaurantDB


APP_STYLE = """
QWidget { background: #0a1020; color: #e8edf7; font-family: "Segoe UI"; font-size: 10pt; }
QMainWindow { background: #080e1a; }
QFrame#sidebar { background: #0d1628; border: 1px solid #1d2b43; border-radius: 16px; }
QFrame#sidebar QLabel { color: #f7f9fc; }
QLabel#title { font-size: 23pt; font-weight: 700; color: #f5f7fc; }
QLabel#subtitle { color: #8794aa; }
QPushButton { background: #172238; border: 1px solid #263551; border-radius: 9px; padding: 10px 16px; min-height: 24px; }
QPushButton:hover { border-color: #4a88ff; background: #1d2d49; }
QPushButton#primary { background: #3478f6; border: 0; color: white; font-weight: 600; }
QPushButton#primary:hover { background: #2264dc; }
QPushButton#nav { background: transparent; border: 0; color: #aebbd0; text-align: left; padding: 12px 14px; }
QPushButton#nav:hover { background: #192844; color: white; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QTextEdit {
  background: #111b2d; color: #f2f5fb; border: 1px solid #2a3851; border-radius: 7px; padding: 7px;
}
QComboBox QAbstractItemView { background: #142138; selection-background-color: #3478f6; }
QTableWidget { background: #101a2b; color: #e6ebf5; border: 1px solid #202f47; border-radius: 9px; gridline-color: #1d2a3e; alternate-background-color: #131f32; }
QHeaderView::section { background: #18253b; color: #b6c3d8; border: 0; padding: 9px; font-weight: 600; }
QTabWidget::pane { border: 1px solid #1e2c43; border-radius: 9px; }
QTabBar::tab { background: #172238; padding: 10px 18px; border-radius: 7px; margin-right: 4px; }
QTabBar::tab:selected { background: #3478f6; color: white; }
QScrollArea { border: 0; background: transparent; }
"""

FOOD_TILE_COLORS = ("#3048b8", "#168b78", "#bf592b", "#7d4cb1", "#246c9d", "#b74155")


def resource_path(relative_path: str) -> Path:
    bundle_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return bundle_root / relative_path


class SalesChart(QWidget):
    def __init__(self, values: list[float], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.values = values
        self.setMinimumHeight(190)

    def paintEvent(self, event: Any) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(40, 16, -16, -30)
        for line in range(4):
            y = rect.top() + rect.height() * line / 3
            painter.setPen(QPen(QColor("#26344c"), 1))
            painter.drawLine(int(rect.left()), int(y), int(rect.right()), int(y))
        if not self.values:
            return
        ceiling = max(max(self.values), 1.0)
        points = [
            (rect.left() + rect.width() * index / max(len(self.values) - 1, 1),
             rect.bottom() - rect.height() * value / ceiling)
            for index, value in enumerate(self.values)
        ]
        curve = QPainterPath()
        curve.moveTo(points[0][0], points[0][1])
        for index in range(1, len(points)):
            previous, current = points[index - 1], points[index]
            midpoint = (previous[0] + current[0]) / 2
            curve.cubicTo(midpoint, previous[1], midpoint, current[1], current[0], current[1])
        fill = QPainterPath(curve)
        fill.lineTo(rect.right(), rect.bottom())
        fill.lineTo(rect.left(), rect.bottom())
        fill.closeSubpath()
        painter.fillPath(fill, QColor(53, 121, 247, 48))
        painter.setPen(QPen(QColor("#4b8aff"), 3))
        painter.drawPath(curve)
        painter.setPen(QColor("#8795ad"))
        for index, point in enumerate(points):
            painter.setBrush(QColor("#67a0ff"))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(int(point[0] - 3), int(point[1] - 3), 6, 6)
            painter.setPen(QColor("#8795ad"))
            painter.drawText(
                QRectF(point[0] - 23, rect.bottom() + 8, 46, 18),
                Qt.AlignmentFlag.AlignCenter,
                (date.today() - timedelta(days=len(points) - index - 1)).strftime("%a"),
            )


def money(value: float, currency: str = "₹") -> str:
    return f"{currency}{value:,.2f}"


class LoginDialog(QDialog):
    def __init__(self, db: RestaurantDB, role: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.role = role
        self.user: dict[str, Any] | None = None
        self.setWindowTitle(f"{role.title()} login")
        self.setMinimumWidth(390)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"<h2>{role.title()} Login</h2>"))
        layout.addWidget(QLabel("Sign in to your local restaurant account."))
        form = QFormLayout()
        self.username = QLineEdit()
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.returnPressed.connect(self.login)
        form.addRow("Username", self.username)
        form.addRow("Password", self.password)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.login_button = QPushButton("Sign in")
        self.login_button.setObjectName("primary")
        self.login_button.clicked.connect(self.login)
        buttons.addButton(self.login_button, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def login(self) -> None:
        self.user = self.db.authenticate(self.username.text(), self.password.text(), self.role)
        if self.user:
            self.accept()
        else:
            QMessageBox.warning(self, "Sign in failed", "Incorrect username or password for this login.")


class LoginChoiceDialog(QDialog):
    def __init__(self, restaurant_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.role: str | None = None
        self.setWindowTitle("Choose login")
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"<h2>{restaurant_name}</h2>"))
        layout.addWidget(QLabel("Choose a workspace to sign in."))
        for role, description in (
            ("admin", "Manage menu, orders, stock and reports"),
            ("counter", "Take dine-in and takeaway orders"),
        ):
            button = QPushButton(f"{role.title()} Login\n{description}")
            button.setObjectName("primary")
            button.setMinimumHeight(64)
            button.clicked.connect(lambda checked=False, selected=role: self.choose(selected))
            layout.addWidget(button)
        exit_button = QPushButton("Exit")
        exit_button.clicked.connect(self.reject)
        layout.addWidget(exit_button)

    def choose(self, role: str) -> None:
        self.role = role
        self.accept()


class FirstRunDialog(QDialog):
    def __init__(self, db: RestaurantDB, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Set up Restaurant Billing")
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("<h2>Welcome — create your accounts</h2>"))
        layout.addWidget(QLabel("Set your restaurant name and create an admin and counter account. Passwords need at least 8 characters."))
        form = QFormLayout()
        self.restaurant_name = QLineEdit()
        self.restaurant_name.setPlaceholderText("Name shown on dashboards and bills")
        self.admin_user = QLineEdit("admin")
        self.admin_password = QLineEdit()
        self.admin_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.counter_user = QLineEdit("counter")
        self.counter_password = QLineEdit()
        self.counter_password.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Restaurant name", self.restaurant_name)
        form.addRow("Admin username", self.admin_user)
        form.addRow("Admin password", self.admin_password)
        form.addRow("Counter username", self.counter_user)
        form.addRow("Counter password", self.counter_password)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        create = QPushButton("Create accounts")
        create.setObjectName("primary")
        create.clicked.connect(self.create_accounts)
        buttons.addButton(create, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def create_accounts(self) -> None:
        try:
            restaurant_name = self.restaurant_name.text().strip()
            if not restaurant_name:
                raise ValueError("Enter your restaurant name.")
            self.db.create_initial_users(
                self.admin_user.text(), self.admin_password.text(),
                self.counter_user.text(), self.counter_password.text(),
            )
            self.db.save_settings({
                "restaurant_name": restaurant_name,
                "restaurant_setup_done": "1",
            })
            self.accept()
        except Exception as error:
            QMessageBox.warning(self, "Setup failed", str(error))


class RestaurantNameDialog(QDialog):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Name your restaurant")
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("<h2>Welcome to your restaurant</h2>"))
        layout.addWidget(QLabel("This name appears on your dashboard and customer bills."))
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Restaurant name")
        layout.addWidget(self.name_input)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class MainWindow(QMainWindow):
    def __init__(self, db: RestaurantDB, user: dict[str, Any]) -> None:
        super().__init__()
        self.db = db
        self.user = user
        self.settings = db.get_settings()
        self.currency = self.settings.get("currency", "₹")
        self.setWindowTitle(f"{self.settings.get('restaurant_name', 'Restaurant')} — Billing")
        self.resize(1360, 860)
        self.setMinimumSize(1080, 700)
        self.stack = QStackedWidget()
        self._build_home()
        if user["role"] == "admin":
            self._build_admin()
        self._build_counter()
        self._build_orders_page()
        self._build_reports_page()

    def _build_home(self) -> None:
        shell = QWidget()
        layout = QHBoxLayout(shell)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(22)
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(224)
        nav = QVBoxLayout(sidebar)
        self.restaurant_label = QLabel(f"👨‍🍳  {self.settings.get('restaurant_name') or 'Your restaurant'}")
        self.restaurant_label.setStyleSheet("font-size:17pt;font-weight:700;color:#f5f8ff;padding:8px 4px")
        self.restaurant_label.setWordWrap(True)
        nav.addWidget(self.restaurant_label)
        nav.addWidget(QLabel("OFFLINE POS"))
        nav.addSpacing(10)
        nav.addWidget(QLabel(f"Signed in: {self.user['display_name']}"))
        nav.addSpacing(20)
        self._nav_button(nav, "Overview", lambda: self.show_overview())
        if self.user["role"] == "admin":
            self._nav_button(nav, "Admin", lambda: self.show_page(self.admin_page))
        self._nav_button(nav, "Counter / Orders", lambda: self.show_page(self.counter_page))
        self._nav_button(nav, "Order history", lambda: self.show_page(self.orders_page))
        if self.user["role"] == "admin":
            self._nav_button(nav, "Sales reports", lambda: self.show_page(self.reports_page))
        nav.addStretch()
        logout = QPushButton("Sign out")
        logout.setObjectName("nav")
        logout.clicked.connect(self.close)
        nav.addWidget(logout)
        self.home_page = QWidget()
        self.overview_layout = QVBoxLayout(self.home_page)
        self.overview_layout.setContentsMargins(0, 0, 0, 0)
        self.stack.addWidget(self.home_page)
        layout.addWidget(sidebar)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(shell)
        self._show_overview()

    def _nav_button(self, layout: QVBoxLayout, label: str, callback: Any) -> None:
        button = QPushButton(label)
        button.setObjectName("nav")
        button.clicked.connect(callback)
        layout.addWidget(button)

    def show_overview(self) -> None:
        if self.user["role"] == "counter":
            self._refresh_overview_menu()
        self.stack.setCurrentWidget(self.home_page)

    def show_page(self, page: QWidget) -> None:
        self.stack.setCurrentWidget(page)
        if page is getattr(self, "admin_page", None):
            self.refresh_admin()
        elif page is getattr(self, "counter_page", None):
            self.refresh_counter()
        elif page is getattr(self, "orders_page", None):
            self.refresh_orders()
        elif page is getattr(self, "reports_page", None):
            self.refresh_report()

    def _show_overview(self) -> None:
        layout = self.overview_layout
        layout.setContentsMargins(30, 26, 30, 24)
        title = QLabel("Restaurant overview")
        title.setObjectName("title")
        subtitle = QLabel(f"{date.today().strftime('%A, %d %B %Y')}  ·  Welcome back, {self.user['display_name']}")
        subtitle.setObjectName("subtitle")
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(10)
        summary = self.db.sales_summary(date.today().isoformat(), date.today().isoformat())
        cards = QHBoxLayout()
        metrics = (
            ("TODAY'S REVENUE", money(summary["total"], self.currency), "#4c8dff"),
            ("PAID ORDERS", str(summary["order_count"]), "#19c9a0"),
            ("TAX COLLECTED", money(summary["tax"], self.currency), "#b681ff"),
            ("MENU ITEMS", str(len(self.db.list_products(available_only=True))), "#ffb454"),
        )
        for label, value, accent in metrics:
            card = QFrame()
            card.setStyleSheet(
                f"background:#111b2d;border:1px solid #24334d;border-left:3px solid {accent};border-radius:11px"
            )
            box = QVBoxLayout(card)
            box.setContentsMargins(16, 13, 14, 14)
            metric_label = QLabel(label)
            metric_label.setStyleSheet("color:#8795ad;font-size:9pt;font-weight:600")
            metric_value = QLabel(value)
            metric_value.setStyleSheet("color:#f6f8fc;font-size:19pt;font-weight:700")
            box.addWidget(metric_label)
            box.addWidget(metric_value)
            cards.addWidget(card)
        layout.addLayout(cards)
        layout.addSpacing(16)
        analytics_row = QHBoxLayout()
        chart_panel = QFrame()
        chart_panel.setStyleSheet("background:#111b2d;border:1px solid #24334d;border-radius:11px")
        chart_layout = QVBoxLayout(chart_panel)
        chart_title = QLabel("Revenue · last 7 days")
        chart_title.setStyleSheet("font-size:12pt;font-weight:700;color:#edf2fb")
        chart_layout.addWidget(chart_title)
        today = date.today()
        recent_sales = [
            self.db.sales_summary((today - timedelta(days=offset)).isoformat(),
                                  (today - timedelta(days=offset)).isoformat())["total"]
            for offset in range(6, -1, -1)
        ]
        chart_layout.addWidget(SalesChart(recent_sales))
        analytics_row.addWidget(chart_panel, 3)

        payments_panel = QFrame()
        payments_panel.setStyleSheet("background:#111b2d;border:1px solid #24334d;border-radius:11px")
        payments_layout = QVBoxLayout(payments_panel)
        payment_heading = QLabel("Today's payments")
        payment_heading.setStyleSheet("font-size:12pt;font-weight:700;color:#edf2fb")
        payments_layout.addWidget(payment_heading)
        if summary["payment_methods"]:
            for payment in summary["payment_methods"]:
                row = QHBoxLayout()
                method = QLabel(payment["payment_method"])
                method.setStyleSheet("color:#aab8cf")
                amount = QLabel(money(payment["total"], self.currency))
                amount.setStyleSheet("font-weight:700;color:#f2f5fb")
                row.addWidget(method)
                row.addStretch()
                row.addWidget(amount)
                payments_layout.addLayout(row)
        else:
            empty = QLabel("No paid orders today")
            empty.setStyleSheet("color:#8795ad")
            payments_layout.addWidget(empty)
        payments_layout.addStretch()
        analytics_row.addWidget(payments_panel, 1)
        layout.addLayout(analytics_row, 1)
        if self.user["role"] == "counter":
            menu_heading = QLabel("🍽  Quick menu  ·  Tap a dish to add it to your order")
            menu_heading.setStyleSheet("font-size:12pt;font-weight:700;color:#edf2fb")
            layout.addWidget(menu_heading)
            self.overview_menu_grid = QGridLayout()
            menu_content = QWidget()
            menu_content.setLayout(self.overview_menu_grid)
            menu_scroll = QScrollArea()
            menu_scroll.setWidgetResizable(True)
            menu_scroll.setFixedHeight(205)
            menu_scroll.setWidget(menu_content)
            layout.addWidget(menu_scroll)
            self._refresh_overview_menu()
        layout.addSpacing(15)
        actions = QHBoxLayout()
        for label, callback in (
            ("＋  New order", lambda: self.show_page(self.counter_page)),
            ("⚙  Manage restaurant", lambda: self.show_page(self.admin_page)),
            ("↗  Order history", lambda: self.show_page(self.orders_page)),
        ):
            if not label.startswith("⚙") or self.user["role"] == "admin":
                button = QPushButton(label)
                if label.startswith("＋"):
                    button.setObjectName("primary")
                button.clicked.connect(callback)
                actions.addWidget(button)
        layout.addLayout(actions)
        layout.addStretch()

    def _build_admin(self) -> None:
        self.admin_page = QWidget()
        self.stack.addWidget(self.admin_page)
        layout = QVBoxLayout(self.admin_page)
        layout.addWidget(self._page_heading("Admin dashboard", "Menu, tables, users and restaurant configuration"))
        self.admin_tabs = QTabWidget()
        layout.addWidget(self.admin_tabs)
        self.products_table = self._table(["Item", "Category", "Price", "Tax %", "Available"])
        self.categories_table = self._table(["Category"])
        self.tables_table = self._table(["Table", "Status"])
        self.users_table = self._table(["Username", "Name", "Role", "Active"])
        for title, table, actions in (
            ("Menu items", self.products_table, [("Add item", self.add_product), ("Edit selected", self.edit_product), ("Delete selected", self.delete_product)]),
            ("Categories", self.categories_table, [("Add category", self.add_category), ("Rename selected", self.edit_category), ("Delete selected", self.delete_category)]),
            ("Dining tables", self.tables_table, [("Add table", self.add_table), ("Edit selected", self.edit_table)]),
            ("Users", self.users_table, [("Add user", self.add_user), ("Edit selected", self.edit_user)]),
        ):
            page = QWidget()
            page_layout = QVBoxLayout(page)
            page_layout.addWidget(table)
            buttons = QHBoxLayout()
            for text, callback in actions:
                button = QPushButton(text)
                button.clicked.connect(callback)
                buttons.addWidget(button)
            buttons.addStretch()
            page_layout.addLayout(buttons)
            self.admin_tabs.addTab(page, title)
        self._build_settings_tab()
        self._build_inventory_tab()
        self.refresh_admin()

    def _build_settings_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        form = QFormLayout()
        self.setting_inputs: dict[str, QLineEdit] = {}
        for key, title in (
            ("restaurant_name", "Restaurant name"), ("address", "Address"),
            ("phone", "Phone"), ("gstin", "GSTIN"),
            ("currency", "Currency symbol"), ("backup_dir", "Backup folder"),
        ):
            field = QLineEdit(self.settings.get(key, ""))
            self.setting_inputs[key] = field
            if key == "backup_dir":
                row = QHBoxLayout()
                row.addWidget(field)
                browse = QPushButton("Browse…")
                browse.clicked.connect(lambda checked=False, target=field: self.choose_directory(target))
                row.addWidget(browse)
                form.addRow(title, row)
            else:
                form.addRow(title, field)
        self.printer_select = QComboBox()
        self.printer_select.addItem("System default", "")
        for printer_info in QPrinterInfo.availablePrinters():
            printer_name = printer_info.printerName()
            self.printer_select.addItem(printer_name, printer_name)
        saved_printer = self.settings.get("printer_name", "")
        printer_index = self.printer_select.findData(saved_printer)
        if printer_index >= 0:
            self.printer_select.setCurrentIndex(printer_index)
        form.addRow("Receipt printer", self.printer_select)
        tax = QDoubleSpinBox()
        tax.setRange(0, 100)
        tax.setSuffix("%")
        tax.setValue(float(self.settings.get("default_tax", "0")))
        self.default_tax = tax
        discount = QDoubleSpinBox()
        discount.setRange(0, 100)
        discount.setSuffix("%")
        discount.setValue(float(self.settings.get("default_discount", "0")))
        self.default_discount = discount
        form.addRow("Default tax", tax)
        form.addRow("Default discount", discount)
        layout.addLayout(form)
        buttons = QHBoxLayout()
        save = QPushButton("Save settings")
        save.setObjectName("primary")
        save.clicked.connect(self.save_settings)
        backup = QPushButton("Create backup now")
        backup.clicked.connect(self.create_backup)
        restore = QPushButton("Restore backup…")
        restore.clicked.connect(self.restore_backup)
        buttons.addWidget(save)
        buttons.addWidget(backup)
        buttons.addWidget(restore)
        layout.addLayout(buttons)
        layout.addStretch()
        self.admin_tabs.addTab(page, "Settings & backups")

    def _build_inventory_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(self._page_heading("📦  Store room", "Track ingredient levels, receipts, wastage and recipe usage"))
        self.store_tabs = QTabWidget()
        layout.addWidget(self.store_tabs)

        ingredient_page = QWidget()
        ingredient_layout = QVBoxLayout(ingredient_page)
        self.ingredients_table = self._table(
            ["Ingredient", "Unit", "On hand", "Low-stock alert", "Unit cost", "Status"]
        )
        ingredient_layout.addWidget(self.ingredients_table)
        ingredient_actions = QHBoxLayout()
        for label, callback in (
            ("Add ingredient", self.add_ingredient),
            ("Edit selected", self.edit_ingredient),
            ("Receive / adjust stock", self.adjust_ingredient_stock),
        ):
            button = QPushButton(label)
            button.clicked.connect(callback)
            ingredient_actions.addWidget(button)
        ingredient_actions.addStretch()
        ingredient_layout.addLayout(ingredient_actions)
        self.store_tabs.addTab(ingredient_page, "Ingredients & stock")

        recipe_page = QWidget()
        recipe_layout = QVBoxLayout(recipe_page)
        recipe_note = QLabel("Add how much of each ingredient one menu item uses. Stock is deducted when an order is paid.")
        recipe_note.setObjectName("subtitle")
        recipe_layout.addWidget(recipe_note)
        self.recipes_table = self._table(["Menu item", "Ingredient", "Quantity per item", "Unit"])
        recipe_layout.addWidget(self.recipes_table)
        recipe_actions = QHBoxLayout()
        for label, callback in (
            ("Add recipe ingredient", self.add_recipe),
            ("Edit quantity", self.edit_recipe),
            ("Remove from recipe", self.delete_recipe),
        ):
            button = QPushButton(label)
            button.clicked.connect(callback)
            recipe_actions.addWidget(button)
        recipe_actions.addStretch()
        recipe_layout.addLayout(recipe_actions)
        self.store_tabs.addTab(recipe_page, "Menu recipes")

        history_page = QWidget()
        history_layout = QVBoxLayout(history_page)
        self.stock_history_table = self._table(
            ["Time", "Ingredient", "Change", "Type", "Reason", "User"]
        )
        history_layout.addWidget(self.stock_history_table)
        history_refresh = QPushButton("Refresh stock history")
        history_refresh.clicked.connect(self.refresh_inventory)
        history_layout.addWidget(history_refresh)
        self.store_tabs.addTab(history_page, "Stock history")
        self.admin_tabs.addTab(page, "Store room")

    def _build_counter(self) -> None:
        self.counter_page = QWidget()
        self.stack.addWidget(self.counter_page)
        layout = QVBoxLayout(self.counter_page)
        layout.addWidget(self._page_heading("🍴  Take an order", "Choose dine-in or takeaway, build the cart, and collect payment"))
        controls = QHBoxLayout()
        self.order_type = QComboBox()
        self.order_type.addItems(["Dine-in", "Takeaway"])
        self.table_select = QComboBox()
        self.order_type.currentTextChanged.connect(lambda value: self.table_select.setEnabled(value == "Dine-in"))
        controls.addWidget(QLabel("Order type"))
        controls.addWidget(self.order_type)
        controls.addWidget(QLabel("Table"))
        controls.addWidget(self.table_select, 1)
        self.item_search = QLineEdit()
        self.item_search.setPlaceholderText("Search menu items…")
        self.item_search.textChanged.connect(self.refresh_product_buttons)
        controls.addWidget(self.item_search, 2)
        layout.addLayout(controls)
        self.counter_split = QHBoxLayout()
        self.category_select = QComboBox()
        self.category_select.addItem("All categories", None)
        self.category_select.currentIndexChanged.connect(self.refresh_product_buttons)
        self.counter_split.addWidget(self.category_select, 1)
        layout.addLayout(self.counter_split)
        body = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(QLabel("<b>Menu</b>"))
        self.product_grid = QGridLayout()
        product_widget = QWidget()
        product_widget.setLayout(self.product_grid)
        product_scroll = QScrollArea()
        product_scroll.setWidgetResizable(True)
        product_scroll.setWidget(product_widget)
        left.addWidget(product_scroll, 1)
        body.addLayout(left, 3)
        right = QVBoxLayout()
        right.addWidget(QLabel("<b>Current order</b>"))
        self.cart_table = self._table(["Item", "Qty", "Price", "Line total"])
        right.addWidget(self.cart_table, 1)
        cart_buttons = QHBoxLayout()
        for label, callback in (("− Qty", self.decrease_cart), ("+ Qty", self.increase_cart), ("Remove", self.remove_cart)):
            button = QPushButton(label)
            button.clicked.connect(callback)
            cart_buttons.addWidget(button)
        right.addLayout(cart_buttons)
        self.order_notes = QLineEdit()
        self.order_notes.setPlaceholderText("Order notes (optional)")
        right.addWidget(self.order_notes)
        bill_form = QFormLayout()
        self.discount_input = QDoubleSpinBox()
        self.discount_input.setRange(0, 100)
        self.discount_input.setSuffix("%")
        self.discount_input.setValue(float(self.settings.get("default_discount", "0")))
        self.discount_input.valueChanged.connect(self.discount_changed)
        self.payment_select = QComboBox()
        self.payment_select.addItems(["Cash", "UPI", "Card"])
        bill_form.addRow("Discount", self.discount_input)
        bill_form.addRow("Payment", self.payment_select)
        right.addLayout(bill_form)
        self.cart_summary = QLabel("Subtotal: —   Tax: —   Total: —")
        self.cart_summary.setStyleSheet("font-size:15pt;font-weight:700")
        right.addWidget(self.cart_summary)
        self.split_status = QLabel("Single payment")
        right.addWidget(self.split_status)
        split_button = QPushButton("Split payment…")
        split_button.clicked.connect(self.configure_split_payment)
        clear_split = QPushButton("Use single payment")
        clear_split.clicked.connect(self.clear_split_payment)
        split_buttons = QHBoxLayout()
        split_buttons.addWidget(split_button)
        split_buttons.addWidget(clear_split)
        right.addLayout(split_buttons)
        checkout = QPushButton("Create bill & complete payment")
        checkout.setObjectName("primary")
        checkout.clicked.connect(self.checkout)
        kitchen = QPushButton("Print kitchen ticket")
        kitchen.clicked.connect(self.print_kitchen_ticket)
        right.addWidget(checkout)
        right.addWidget(kitchen)
        body.addLayout(right, 2)
        layout.addLayout(body, 1)
        self.cart: dict[int, dict[str, Any]] = {}
        self.split_allocations: list[dict[str, Any]] | None = None
        self.refresh_counter()

    def _build_orders_page(self) -> None:
        self.orders_page = QWidget()
        self.stack.addWidget(self.orders_page)
        layout = QVBoxLayout(self.orders_page)
        layout.addWidget(self._page_heading("Order history", "Review, reprint or cancel paid orders"))
        self.orders_table = self._table(["Order", "Time", "Type", "Table", "Status", "Total", "Payment", "Cashier"])
        layout.addWidget(self.orders_table)
        buttons = QHBoxLayout()
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh_orders)
        reprint = QPushButton("Reprint bill")
        reprint.clicked.connect(self.reprint_order)
        cancel = QPushButton("Cancel order (admin authorization)")
        cancel.clicked.connect(self.cancel_order)
        buttons.addWidget(refresh)
        buttons.addWidget(reprint)
        buttons.addWidget(cancel)
        buttons.addStretch()
        layout.addLayout(buttons)

    def _build_reports_page(self) -> None:
        self.reports_page = QWidget()
        self.stack.addWidget(self.reports_page)
        layout = QVBoxLayout(self.reports_page)
        layout.addWidget(self._page_heading("Sales reports", "Daily closing and sales by payment method"))
        row = QHBoxLayout()
        self.report_start = QDateEdit(QDate.currentDate())
        self.report_start.setCalendarPopup(True)
        self.report_end = QDateEdit(QDate.currentDate())
        self.report_end.setCalendarPopup(True)
        run = QPushButton("Run report")
        run.clicked.connect(self.refresh_report)
        row.addWidget(QLabel("From"))
        row.addWidget(self.report_start)
        row.addWidget(QLabel("To"))
        row.addWidget(self.report_end)
        row.addWidget(run)
        row.addStretch()
        layout.addLayout(row)
        self.report_summary = QLabel()
        self.report_summary.setStyleSheet(
            "font-size:16pt;font-weight:700;background:#111b2d;padding:18px;border-radius:10px"
        )
        layout.addWidget(self.report_summary)
        self.report_table = self._table(["Payment method", "Orders", "Sales"])
        layout.addWidget(self.report_table)
        layout.addStretch()

    def _page_heading(self, title: str, subtitle: str) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 12)
        heading = QLabel(title)
        heading.setObjectName("title")
        sub = QLabel(subtitle)
        sub.setObjectName("subtitle")
        layout.addWidget(heading)
        layout.addWidget(sub)
        return widget

    @staticmethod
    def _table(headers: list[str]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setAlternatingRowColors(True)
        return table

    @staticmethod
    def _selected_id(table: QTableWidget) -> Any | None:
        row = table.currentRow()
        if row < 0:
            return None
        item = table.item(row, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _populate_table(self, table: QTableWidget, rows: list[list[Any]], ids: list[Any] | None = None) -> None:
        table.setRowCount(len(rows))
        for row_index, values in enumerate(rows):
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if column == 0 and ids is not None:
                    item.setData(Qt.ItemDataRole.UserRole, ids[row_index])
                table.setItem(row_index, column, item)

    def refresh_admin(self) -> None:
        if self.user["role"] != "admin":
            return
        products = self.db.list_products()
        self._populate_table(
            self.products_table,
            [[p["name"], p["category"] or "—", money(p["price"], self.currency),
              f'{p["tax_rate"]:g}', "Yes" if p["available"] else "No"] for p in products],
            [p["id"] for p in products],
        )
        categories = self.db.list_categories()
        self._populate_table(self.categories_table, [[c["name"]] for c in categories], [c["id"] for c in categories])
        tables = self.db.list_tables()
        self._populate_table(self.tables_table, [[t["name"], t["status"]] for t in tables], [t["id"] for t in tables])
        users = self.db.list_users()
        self._populate_table(
            self.users_table,
            [[u["username"], u["display_name"], u["role"].title(), "Yes" if u["active"] else "No"] for u in users],
            [u["id"] for u in users],
        )
        self.refresh_inventory()

    def refresh_inventory(self) -> None:
        if not hasattr(self, "ingredients_table"):
            return
        ingredients = self.db.list_ingredients(active_only=True)
        self._populate_table(
            self.ingredients_table,
            [[i["name"], i["unit"], f'{i["on_hand"]:g}', f'{i["low_stock_threshold"]:g}',
              money(i["unit_cost"], self.currency), "LOW STOCK" if i["low_stock"] else "In stock"]
             for i in ingredients],
            [i["id"] for i in ingredients],
        )
        recipes = self.db.list_recipes()
        self._populate_table(
            self.recipes_table,
            [[r["product_name"], r["ingredient_name"], f'{r["quantity"]:g}', r["unit"]]
             for r in recipes],
            [(r["product_id"], r["ingredient_id"]) for r in recipes],
        )
        movements = self.db.list_stock_movements()
        self._populate_table(
            self.stock_history_table,
            [[m["created_at"], m["ingredient_name"],
              f'{m["quantity_change"]:+g} {m["unit"]}', m["movement_type"],
              m["reason"] or "—", m["user_name"] or "—"] for m in movements],
        )

    def _selected_ingredient(self) -> dict[str, Any] | None:
        ingredient_id = self._selected_id(self.ingredients_table)
        return next((ingredient for ingredient in self.db.list_ingredients()
                     if ingredient["id"] == ingredient_id), None)

    def _ingredient_dialog(self, ingredient: dict[str, Any] | None = None) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Edit ingredient" if ingredient else "Add ingredient")
        form = QFormLayout(dialog)
        name = QLineEdit(ingredient["name"] if ingredient else "")
        unit = QLineEdit(ingredient["unit"] if ingredient else "")
        unit.setPlaceholderText("kg, g, litre, ml, pcs…")
        low_stock = QDoubleSpinBox()
        low_stock.setRange(0, 1_000_000_000)
        low_stock.setDecimals(3)
        low_stock.setValue(ingredient["low_stock_threshold"] if ingredient else 0)
        unit_cost = QDoubleSpinBox()
        unit_cost.setRange(0, 1_000_000_000)
        unit_cost.setDecimals(2)
        unit_cost.setPrefix(self.currency)
        unit_cost.setValue(ingredient["unit_cost"] if ingredient else 0)
        opening = QDoubleSpinBox()
        opening.setRange(0, 1_000_000_000)
        opening.setDecimals(3)
        if ingredient:
            opening.setEnabled(False)
            opening.setToolTip("Change current stock using Receive / adjust stock.")
        form.addRow("Ingredient name", name)
        form.addRow("Unit", unit)
        form.addRow("Low-stock alert at", low_stock)
        form.addRow("Cost per unit", unit_cost)
        if not ingredient:
            form.addRow("Opening stock", opening)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._save_and_refresh(lambda: self.db.save_ingredient(
                name.text(), unit.text(), low_stock.value(), unit_cost.value(),
                opening.value(), ingredient["id"] if ingredient else None, self.user["id"],
            ))

    def add_ingredient(self) -> None:
        self._ingredient_dialog()

    def edit_ingredient(self) -> None:
        ingredient = self._selected_ingredient()
        if ingredient:
            self._ingredient_dialog(ingredient)
        else:
            QMessageBox.information(self, "Edit ingredient", "Select an ingredient first.")

    def adjust_ingredient_stock(self) -> None:
        ingredient = self._selected_ingredient()
        if not ingredient:
            QMessageBox.information(self, "Stock adjustment", "Select an ingredient first.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(f'Stock adjustment · {ingredient["name"]}')
        form = QFormLayout(dialog)
        direction = QComboBox()
        direction.addItems(["Receive stock", "Record wastage / removal"])
        quantity = QDoubleSpinBox()
        quantity.setRange(0.001, 1_000_000_000)
        quantity.setDecimals(3)
        quantity.setValue(1)
        reason = QLineEdit()
        reason.setPlaceholderText("Supplier delivery, wastage, correction…")
        form.addRow("Change", direction)
        form.addRow(f'Amount ({ingredient["unit"]})', quantity)
        form.addRow("Reason", reason)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            change = quantity.value() * (1 if direction.currentIndex() == 0 else -1)
            self._save_and_refresh(lambda: self.db.adjust_ingredient_stock(
                ingredient["id"], change, reason.text(), self.user["id"]
            ))

    def _recipe_dialog(
        self, recipe: dict[str, Any] | None = None,
    ) -> None:
        products = self.db.list_products(available_only=True)
        ingredients = self.db.list_ingredients(active_only=True)
        if not products or not ingredients:
            QMessageBox.information(self, "Menu recipe", "Add at least one menu item and one active ingredient first.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Menu recipe ingredient")
        form = QFormLayout(dialog)
        product = QComboBox()
        for item in products:
            product.addItem(item["name"], item["id"])
        ingredient = QComboBox()
        for item in ingredients:
            ingredient.addItem(f'{item["name"]} ({item["unit"]})', item["id"])
        quantity = QDoubleSpinBox()
        quantity.setRange(0.001, 1_000_000)
        quantity.setDecimals(3)
        if recipe:
            product_index = product.findData(recipe["product_id"])
            ingredient_index = ingredient.findData(recipe["ingredient_id"])
            if product_index >= 0:
                product.setCurrentIndex(product_index)
            if ingredient_index >= 0:
                ingredient.setCurrentIndex(ingredient_index)
            quantity.setValue(recipe["quantity"])
        form.addRow("Menu item", product)
        form.addRow("Ingredient", ingredient)
        form.addRow("Quantity for one item", quantity)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._save_and_refresh(lambda: self.db.save_recipe(
                product.currentData(), ingredient.currentData(), quantity.value()
            ))

    def add_recipe(self) -> None:
        self._recipe_dialog()

    def edit_recipe(self) -> None:
        identity = self._selected_id(self.recipes_table)
        if not isinstance(identity, tuple):
            QMessageBox.information(self, "Edit recipe", "Select a recipe row first.")
            return
        recipe = next((item for item in self.db.list_recipes()
                       if (item["product_id"], item["ingredient_id"]) == identity), None)
        if recipe:
            self._recipe_dialog(recipe)

    def delete_recipe(self) -> None:
        identity = self._selected_id(self.recipes_table)
        if not isinstance(identity, tuple):
            QMessageBox.information(self, "Remove recipe", "Select a recipe row first.")
            return
        if QMessageBox.question(self, "Remove recipe", "Remove this ingredient from the menu recipe?") == QMessageBox.StandardButton.Yes:
            self._save_and_refresh(lambda: self.db.delete_recipe(identity[0], identity[1]))

    def refresh_counter(self) -> None:
        tables = self.db.list_tables()
        current = self.table_select.currentData() if self.table_select.count() else None
        self.table_select.clear()
        for table in tables:
            self.table_select.addItem(f'{table["name"]} · {table["status"]}', table["id"])
        if current is not None:
            idx = self.table_select.findData(current)
            if idx >= 0:
                self.table_select.setCurrentIndex(idx)
        self.category_select.blockSignals(True)
        current_category = self.category_select.currentData()
        self.category_select.clear()
        self.category_select.addItem("All categories", None)
        for category in self.db.list_categories():
            self.category_select.addItem(category["name"], category["id"])
        idx = self.category_select.findData(current_category)
        if idx >= 0:
            self.category_select.setCurrentIndex(idx)
        self.category_select.blockSignals(False)
        self.refresh_product_buttons()
        self.refresh_cart()

    def refresh_product_buttons(self, *_: Any) -> None:
        if not hasattr(self, "product_grid"):
            return
        while self.product_grid.count():
            item = self.product_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        search = self.item_search.text().strip().casefold()
        category_id = self.category_select.currentData()
        products = self.db.list_products(available_only=True)
        filtered = [p for p in products if (not search or search in p["name"].casefold())
                    and (category_id is None or p["category_id"] == category_id)]
        for index, product in enumerate(filtered):
            self.product_grid.addWidget(
                self._menu_tile(
                    product, index,
                    lambda checked=False, item=product: self.add_to_cart(item),
                ),
                index // 3, index % 3,
            )

    def _menu_tile(self, product: dict[str, Any], index: int, callback: Any) -> QToolButton:
        button = QToolButton()
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        button.setText(f'{product["name"]}\n{money(product["price"], self.currency)}')
        button.setMinimumSize(142, 138)
        button.setIconSize(QSize(116, 72))
        image_file = resource_path(f'assets/food/{product["image_key"]}')
        if product["image_key"] and image_file.is_file():
            button.setIcon(QIcon(str(image_file)))
        accent = FOOD_TILE_COLORS[index % len(FOOD_TILE_COLORS)]
        button.setStyleSheet(
            f"QToolButton{{background:{accent};border:0;border-radius:10px;padding:8px;"
            "font-weight:600;color:white;text-align:center;}"
            "QToolButton:hover{border:2px solid #ffffff;background:#34466c;}"
        )
        button.clicked.connect(callback)
        return button

    def _refresh_overview_menu(self) -> None:
        if not hasattr(self, "overview_menu_grid"):
            return
        while self.overview_menu_grid.count():
            item = self.overview_menu_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for index, product in enumerate(self.db.list_products(available_only=True)):
            self.overview_menu_grid.addWidget(
                self._menu_tile(
                    product, index,
                    lambda checked=False, item=product: self._add_overview_item(item),
                ),
                index // 5, index % 5,
            )

    def _add_overview_item(self, product: dict[str, Any]) -> None:
        self.add_to_cart(product)
        self.show_page(self.counter_page)

    def add_to_cart(self, product: dict[str, Any]) -> None:
        product_id = product["id"]
        if product_id not in self.cart:
            self.cart[product_id] = {"product_id": product_id, "name": product["name"],
                                     "price": product["price"], "quantity": 0}
        self.cart[product_id]["quantity"] += 1
        self.clear_split_payment()
        self.refresh_cart()

    def _cart_selected_id(self) -> int | None:
        row = self.cart_table.currentRow()
        if row < 0:
            return None
        item = self.cart_table.item(row, 0)
        return int(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def increase_cart(self) -> None:
        product_id = self._cart_selected_id()
        if product_id in self.cart:
            self.cart[product_id]["quantity"] += 1
            self.clear_split_payment()
            self.refresh_cart()

    def decrease_cart(self) -> None:
        product_id = self._cart_selected_id()
        if product_id in self.cart:
            self.cart[product_id]["quantity"] -= 1
            if self.cart[product_id]["quantity"] < 1:
                del self.cart[product_id]
            self.clear_split_payment()
            self.refresh_cart()

    def remove_cart(self) -> None:
        product_id = self._cart_selected_id()
        if product_id in self.cart:
            del self.cart[product_id]
            self.clear_split_payment()
            self.refresh_cart()

    def discount_changed(self, *_: Any) -> None:
        self.clear_split_payment()
        self.refresh_cart()

    def _cart_total(self) -> float:
        products = {p["id"]: p for p in self.db.list_products()}
        subtotal = tax = 0.0
        for product_id, item in self.cart.items():
            subtotal += item["price"] * item["quantity"]
            tax += item["price"] * item["quantity"] * products.get(product_id, {}).get("tax_rate", 0) / 100
        return round(subtotal + tax - subtotal * self.discount_input.value() / 100, 2)

    def configure_split_payment(self) -> None:
        if not self.cart:
            QMessageBox.information(self, "Split payment", "Add items to the order first.")
            return
        total = self._cart_total()
        if total <= 0:
            QMessageBox.warning(self, "Split payment", "A zero-value bill cannot be split.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Split payment")
        form = QFormLayout(dialog)
        amount_inputs: dict[str, QDoubleSpinBox] = {}
        for method in ("Cash", "UPI", "Card"):
            amount = QDoubleSpinBox()
            amount.setRange(0, 1_000_000_000)
            amount.setDecimals(2)
            amount.setPrefix(self.currency)
            amount_inputs[method] = amount
            form.addRow(method, amount)
        total_label = QLabel(f"Bill total: {money(total, self.currency)}")
        form.addRow("Total due", total_label)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        allocations = [
            {"method": method, "amount": amount.value()}
            for method, amount in amount_inputs.items() if amount.value() > 0
        ]
        if len(allocations) < 2 or round(sum(item["amount"] for item in allocations), 2) != total:
            QMessageBox.warning(self, "Split payment", "Enter at least two amounts that add up to the bill total.")
            return
        self.split_allocations = allocations
        breakdown = " + ".join(f'{item["method"]} {money(item["amount"], self.currency)}' for item in allocations)
        self.split_status.setText(f"Split payment: {breakdown}")

    def clear_split_payment(self, *_: Any) -> None:
        self.split_allocations = None
        if hasattr(self, "split_status"):
            self.split_status.setText("Single payment")

    def refresh_cart(self, *_: Any) -> None:
        if not hasattr(self, "cart_table"):
            return
        cart_items = list(self.cart.values())
        self.cart_table.setRowCount(len(cart_items))
        subtotal = tax = 0.0
        product_rates = {p["id"]: p["tax_rate"] for p in self.db.list_products()}
        for index, item in enumerate(cart_items):
            subtotal += item["price"] * item["quantity"]
            tax += item["price"] * item["quantity"] * product_rates.get(item["product_id"], 0) / 100
            values = [item["name"], item["quantity"], money(item["price"], self.currency),
                      money(item["price"] * item["quantity"], self.currency)]
            for column, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                if column == 0:
                    cell.setData(Qt.ItemDataRole.UserRole, item["product_id"])
                self.cart_table.setItem(index, column, cell)
        discount = subtotal * self.discount_input.value() / 100 if hasattr(self, "discount_input") else 0
        total = subtotal + tax - discount
        self.cart_summary.setText(
            f"Subtotal: {money(subtotal, self.currency)}   Tax: {money(tax, self.currency)}   "
            f"Discount: {money(discount, self.currency)}   Total: {money(total, self.currency)}"
        )

    def checkout(self) -> None:
        try:
            order_type = self.order_type.currentText()
            table_id = self.table_select.currentData() if order_type == "Dine-in" else None
            order = self.db.create_order(
                order_type, table_id, list(self.cart.values()), self.payment_select.currentText(),
                self.discount_input.value(), self.order_notes.text(), self.user["id"],
                self.split_allocations,
            )
            self.cart.clear()
            self.order_notes.clear()
            self.clear_split_payment()
            self.refresh_counter()
            self.refresh_orders()
            self._show_receipt(order)
        except Exception as error:
            QMessageBox.warning(self, "Could not complete order", str(error))

    def _receipt_text(self, order: dict[str, Any], copy_label: str = "CUSTOMER COPY") -> str:
        settings = self.db.get_settings()
        lines = [
            settings.get("restaurant_name", "Restaurant"),
            copy_label,
            settings.get("address", ""),
            f"Phone: {settings.get('phone', '')}" if settings.get("phone") else "",
            f"GSTIN: {settings.get('gstin', '')}" if settings.get("gstin") else "",
            "-" * 38,
            f"Bill #{order['order_number']}  {order['created_at']}",
            f"{order['order_type']}" + (f" · {order['table_name']}" if order["table_name"] else ""),
            "-" * 38,
            "Item                 Qty     Amount",
        ]
        lines.extend(
            f"{item['item_name'][:18]:18} {item['quantity']:>3} {money(item['quantity'] * item['unit_price'], self.currency):>12}"
            for item in order["items"]
        )
        lines.extend([
            "-" * 38,
            f"Subtotal: {money(order['subtotal'], self.currency)}",
            f"Tax: {money(order['tax'], self.currency)}",
            f"Discount: -{money(order['discount'], self.currency)}",
            f"TOTAL: {money(order['total'], self.currency)}",
            f"Payment: {order['payment_method']}",
            f"Cashier: {order.get('cashier') or '—'}",
            "Thank you. Please visit again!",
        ])
        if order.get("payments") and order["payment_method"] == "Split":
            lines.extend(
                f'  {payment["payment_method"]}: {money(payment["amount"], self.currency)}'
                for payment in order["payments"]
            )
        if order.get("notes"):
            lines.append(f'Notes: {order["notes"]}')
        return "\n".join(line for line in lines if line)

    def _kitchen_ticket_text(self, order: dict[str, Any]) -> str:
        lines = [
            self.db.get_settings().get("restaurant_name", "Restaurant"),
            "KITCHEN COPY · PREPARE ORDER",
            f'Order #{order["order_number"]}  {order["created_at"]}',
            f'{order["order_type"]}' + (f' · {order["table_name"]}' if order["table_name"] else ""),
            "-" * 34,
        ]
        lines.extend(f'{item["quantity"]:>3} × {item["item_name"]}' for item in order["items"])
        if order.get("notes"):
            lines.extend(["-" * 34, f'Notes: {order["notes"]}'])
        return "\n".join(lines)

    def _show_receipt(self, order: dict[str, Any]) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Bill #{order['order_number']}")
        dialog.resize(460, 570)
        layout = QVBoxLayout(dialog)
        receipt = QTextEdit()
        receipt.setReadOnly(True)
        receipt.setStyleSheet("font-family:Consolas;font-size:11pt;background:white")
        receipt.setPlainText(self._receipt_text(order))
        layout.addWidget(receipt)
        row = QHBoxLayout()
        print_button = QPushButton("Print both copies")
        print_button.setObjectName("primary")
        print_button.clicked.connect(lambda: self.print_order_copies(order))
        close = QPushButton("Close")
        close.clicked.connect(dialog.accept)
        row.addWidget(print_button)
        row.addWidget(close)
        layout.addLayout(row)
        dialog.exec()

    def print_order_copies(self, order: dict[str, Any]) -> None:
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        saved_printer = self.db.get_settings().get("printer_name", "")
        if saved_printer:
            printer.setPrinterName(saved_printer)
            if not printer.isValid():
                QMessageBox.warning(
                    self, "Printer unavailable",
                    f'The configured printer "{saved_printer}" is not available.',
                )
                return
        dialog = QPrintDialog(printer, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._order_copies_document(order).print_(printer)

    def _order_copies_document(self, order: dict[str, Any]) -> QTextDocument:
        document = QTextDocument()
        document.setDefaultFont(QFont("Consolas", 10))
        cursor = QTextCursor(document)
        cursor.insertText(self._receipt_text(order))
        kitchen_page = QTextBlockFormat()
        kitchen_page.setPageBreakPolicy(QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore)
        cursor.insertBlock(kitchen_page)
        cursor.insertText(self._kitchen_ticket_text(order))
        return document

    def print_text(self, text: str) -> None:
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        saved_printer = self.db.get_settings().get("printer_name", "")
        if saved_printer:
            printer.setPrinterName(saved_printer)
            if not printer.isValid():
                QMessageBox.warning(self, "Printer unavailable", f'The configured printer "{saved_printer}" is not available.')
                return
        dialog = QPrintDialog(printer, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            document = QTextEdit()
            document.setPlainText(text)
            document.document().print_(printer)

    def print_kitchen_ticket(self) -> None:
        if not self.cart:
            QMessageBox.information(self, "Kitchen ticket", "Add items to the order first.")
            return
        lines = [
            f"KITCHEN ORDER — {self.order_type.currentText()}",
            f"Table: {self.table_select.currentText()}" if self.order_type.currentText() == "Dine-in" else "TAKEAWAY",
            f"Time: {date.today().isoformat()}",
            "-" * 30,
        ]
        lines.extend(f'{item["quantity"]} × {item["name"]}' for item in self.cart.values())
        if self.order_notes.text().strip():
            lines.extend(["", "Notes: " + self.order_notes.text().strip()])
        self.print_text("\n".join(lines))

    def refresh_orders(self) -> None:
        if not hasattr(self, "orders_table"):
            return
        orders = self.db.list_orders()
        self._populate_table(
            self.orders_table,
            [[f'#{o["order_number"]}', o["created_at"], o["order_type"], o["table_name"] or "—",
              o["status"], money(o["total"], self.currency), o["payment_method"], o["cashier"] or "—"] for o in orders],
            [o["id"] for o in orders],
        )

    def reprint_order(self) -> None:
        order_id = self._selected_id(self.orders_table)
        if order_id is None:
            QMessageBox.information(self, "Reprint bill", "Select an order first.")
            return
        item = self.orders_table.item(self.orders_table.currentRow(), 0)
        if item is None:
            return
        order = self.db.get_order(str(item.data(Qt.ItemDataRole.UserRole)))
        self._show_receipt(order)

    def cancel_order(self) -> None:
        row = self.orders_table.currentRow()
        order_id = self._selected_id(self.orders_table)
        if row < 0 or order_id is None:
            QMessageBox.information(self, "Cancel order", "Select an order first.")
            return
        if QMessageBox.question(self, "Cancel order", "Cancel this paid order? This action is recorded in order history.") != QMessageBox.StandardButton.Yes:
            return
        dialog = LoginDialog(self.db, "admin", self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self.db.cancel_order(str(self.orders_table.item(row, 0).data(Qt.ItemDataRole.UserRole)))
            self.refresh_orders()
        except Exception as error:
            QMessageBox.warning(self, "Could not cancel order", str(error))

    def refresh_report(self) -> None:
        if not hasattr(self, "report_start"):
            return
        start = self.report_start.date().toString("yyyy-MM-dd")
        end = self.report_end.date().toString("yyyy-MM-dd")
        summary = self.db.sales_summary(start, end)
        self.report_summary.setText(
            f'Paid orders: {summary["order_count"]}     Sales: {money(summary["total"], self.currency)}'
            f'     Tax: {money(summary["tax"], self.currency)}     Discounts: {money(summary["discount"], self.currency)}'
        )
        self._populate_table(
            self.report_table,
            [[row["payment_method"], row["count"], money(row["total"], self.currency)]
             for row in summary["payment_methods"]],
        )

    def _selected_product(self) -> dict[str, Any] | None:
        product_id = self._selected_id(self.products_table)
        return next((p for p in self.db.list_products() if p["id"] == product_id), None)

    def _product_dialog(self, product: dict[str, Any] | None = None) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Edit menu item" if product else "Add menu item")
        form = QFormLayout(dialog)
        name = QLineEdit(product["name"] if product else "")
        category = QComboBox()
        category.addItem("No category", None)
        categories = self.db.list_categories()
        for entry in categories:
            category.addItem(entry["name"], entry["id"])
        if product:
            category.setCurrentIndex(max(0, category.findData(product["category_id"])))
        price = QDoubleSpinBox()
        price.setMaximum(1_000_000)
        price.setDecimals(2)
        price.setValue(product["price"] if product else 0)
        tax = QDoubleSpinBox()
        tax.setRange(0, 100)
        tax.setSuffix("%")
        tax.setValue(product["tax_rate"] if product else float(self.settings.get("default_tax", "0")))
        available = QCheckBox("Available for sale")
        available.setChecked(bool(product["available"]) if product else True)
        image_select = QComboBox()
        image_select.addItem("No photo", "")
        for image_file in sorted(resource_path("assets/food").glob("*.jpg")):
            image_select.addItem(image_file.stem.title(), image_file.name)
        if product:
            image_index = image_select.findData(product.get("image_key", ""))
            if image_index >= 0:
                image_select.setCurrentIndex(image_index)
        form.addRow("Item name", name)
        form.addRow("Category", category)
        form.addRow("Price", price)
        form.addRow("Tax rate", tax)
        form.addRow("Menu photo", image_select)
        form.addRow("", available)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                self.db.save_product(name.text(), category.currentData(), price.value(), tax.value(),
                                     available.isChecked(), product["id"] if product else None,
                                     image_select.currentData() or "")
                self.refresh_admin()
                self.refresh_counter()
            except Exception as error:
                QMessageBox.warning(self, "Could not save menu item", str(error))

    def add_product(self) -> None:
        self._product_dialog()

    def edit_product(self) -> None:
        product = self._selected_product()
        if not product:
            QMessageBox.information(self, "Edit item", "Select a menu item first.")
            return
        self._product_dialog(product)

    def delete_product(self) -> None:
        product_id = self._selected_id(self.products_table)
        if product_id is None:
            QMessageBox.information(self, "Delete item", "Select a menu item first.")
        elif QMessageBox.question(self, "Delete item", "Delete this menu item? Past bills will be retained.") == QMessageBox.StandardButton.Yes:
            try:
                self.db.delete_product(product_id)
                self.refresh_admin()
                self.refresh_counter()
            except Exception as error:
                QMessageBox.warning(self, "Could not delete item", str(error))

    def _text_dialog(self, title: str, label: str, initial: str = "") -> str | None:
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(label))
        field = QLineEdit(initial)
        layout.addWidget(field)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        return field.text().strip() if dialog.exec() == QDialog.DialogCode.Accepted else None

    def add_category(self) -> None:
        name = self._text_dialog("Add category", "Category name")
        if name:
            self._save_and_refresh(lambda: self.db.save_category(name))

    def edit_category(self) -> None:
        category_id = self._selected_id(self.categories_table)
        if category_id is None:
            QMessageBox.information(self, "Rename category", "Select a category first.")
            return
        name = self._text_dialog("Rename category", "Category name", self.categories_table.item(self.categories_table.currentRow(), 0).text())
        if name:
            self._save_and_refresh(lambda: self.db.save_category(name, category_id))

    def delete_category(self) -> None:
        category_id = self._selected_id(self.categories_table)
        if category_id is None:
            QMessageBox.information(self, "Delete category", "Select a category first.")
        elif QMessageBox.question(self, "Delete category", "Delete category? Items will become uncategorized.") == QMessageBox.StandardButton.Yes:
            self._save_and_refresh(lambda: self.db.delete_category(category_id))

    def _table_dialog(self, table: dict[str, Any] | None = None) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Dining table")
        form = QFormLayout(dialog)
        name = QLineEdit(table["name"] if table else "")
        status = QComboBox()
        status.addItems(["Available", "Occupied", "Reserved"])
        if table:
            status.setCurrentText(table["status"])
        form.addRow("Table name", name)
        form.addRow("Status", status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._save_and_refresh(lambda: self.db.save_table(name.text(), status.currentText(), table["id"] if table else None))

    def add_table(self) -> None:
        self._table_dialog()

    def edit_table(self) -> None:
        table_id = self._selected_id(self.tables_table)
        table = next((t for t in self.db.list_tables() if t["id"] == table_id), None)
        if table:
            self._table_dialog(table)
        else:
            QMessageBox.information(self, "Edit table", "Select a dining table first.")

    def _user_dialog(self, user: dict[str, Any] | None = None) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Edit user" if user else "Add user")
        form = QFormLayout(dialog)
        username = QLineEdit(user["username"] if user else "")
        display = QLineEdit(user["display_name"] if user else "")
        role = QComboBox()
        role.addItems(["counter", "admin"])
        if user:
            role.setCurrentText(user["role"])
        password = QLineEdit()
        password.setEchoMode(QLineEdit.EchoMode.Password)
        password.setPlaceholderText("Leave blank to keep current password" if user else "At least 8 characters")
        active = QCheckBox("Account active")
        active.setChecked(bool(user["active"]) if user else True)
        form.addRow("Username", username)
        form.addRow("Display name", display)
        form.addRow("Role", role)
        form.addRow("New password", password)
        form.addRow("", active)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._save_and_refresh(lambda: self.db.save_user(
                username.text(), display.text(), role.currentText(), password.text() or None,
                user["id"] if user else None, active.isChecked(),
            ))

    def add_user(self) -> None:
        self._user_dialog()

    def edit_user(self) -> None:
        user_id = self._selected_id(self.users_table)
        user = next((u for u in self.db.list_users() if u["id"] == user_id), None)
        if user:
            self._user_dialog(user)
        else:
            QMessageBox.information(self, "Edit user", "Select a user first.")

    def _save_and_refresh(self, action: Any) -> None:
        try:
            action()
            self.refresh_admin()
            self.refresh_counter()
        except Exception as error:
            QMessageBox.warning(self, "Could not save changes", str(error))

    def choose_directory(self, target: QLineEdit) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose backup folder", target.text())
        if folder:
            target.setText(folder)

    def save_settings(self) -> None:
        values = {key: field.text().strip() for key, field in self.setting_inputs.items()}
        values["default_tax"] = str(self.default_tax.value())
        values["default_discount"] = str(self.default_discount.value())
        values["printer_name"] = self.printer_select.currentData() or ""
        values["restaurant_setup_done"] = "1"
        if not values["restaurant_name"]:
            QMessageBox.warning(self, "Settings", "Restaurant name cannot be empty.")
            return
        self._save_and_refresh(lambda: self.db.save_settings(values))
        self.settings = self.db.get_settings()
        self.currency = self.settings.get("currency", "₹")
        self.setWindowTitle(f"{self.settings['restaurant_name']} — Billing")
        self.restaurant_label.setText(f"👨‍🍳  {self.settings['restaurant_name']}")

    def create_backup(self) -> None:
        try:
            path = self.db.automatic_backup()
            QMessageBox.information(self, "Backup complete", f"Database backup saved:\n{path}")
        except Exception as error:
            QMessageBox.critical(self, "Backup failed", str(error))

    def restore_backup(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Restore database backup", "", "SQLite database (*.sqlite3 *.db)")
        if not path:
            return
        if QMessageBox.question(
            self, "Restore backup", "Restoring replaces current users, menu, settings and order history. Continue?"
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            self.db.backup(self.db.path.with_name("before-restore.sqlite3"))
            self.db.restore(path)
            QMessageBox.information(
                self, "Restore complete",
                "Backup restored. The application will close; relaunch and sign in with the restored account.",
            )
            self.close()
        except Exception as error:
            QMessageBox.critical(self, "Restore failed", str(error))


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Restaurant Billing")
    app.setStyleSheet(APP_STYLE)
    db = RestaurantDB()
    if db.needs_setup():
        setup = FirstRunDialog(db)
        if setup.exec() != QDialog.DialogCode.Accepted:
            return 0
    settings = db.get_settings()
    if settings.get("restaurant_setup_done") != "1":
        name_setup = RestaurantNameDialog()
        name_setup.name_input.setText(settings.get("restaurant_name", ""))
        if name_setup.exec() != QDialog.DialogCode.Accepted or not name_setup.name_input.text().strip():
            return 0
        db.save_settings({
            "restaurant_name": name_setup.name_input.text().strip(),
            "restaurant_setup_done": "1",
        })
    choice = LoginChoiceDialog(settings.get("restaurant_name", "Restaurant Billing"))
    if choice.exec() != QDialog.DialogCode.Accepted or not choice.role:
        return 0
    login = LoginDialog(db, choice.role)
    if login.exec() != QDialog.DialogCode.Accepted or not login.user:
        return 0
    if db.daily_backup_prompt_due():
        answer = QMessageBox.question(
            None,
            "Daily backup",
            "Create today's backup now? It includes your restaurant settings, menu, orders, payments, reports data, and stock.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if answer == QMessageBox.StandardButton.Yes:
            try:
                path = db.automatic_backup_if_due()
                if path:
                    QMessageBox.information(None, "Backup complete", f"Today's backup was saved to:\n{path}")
            except Exception as error:
                QMessageBox.critical(
                    None, "Backup failed",
                    f"Could not create today's backup:\n{error}\n\nYou can retry from Settings & backups.",
                )
        else:
            db.mark_daily_backup_prompted()
    window = MainWindow(db, login.user)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
