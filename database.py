"""SQLite persistence and business rules for the offline restaurant app."""

from __future__ import annotations

import hashlib
import hmac
import math
import os
import secrets
import sqlite3
import uuid
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator


def data_directory() -> Path:
    override = os.environ.get("RESTAURANT_BILLING_DATA")
    if override:
        return Path(override).expanduser()
    base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    return base / "RestaurantBilling"


class RestaurantDB:
    """Owns the local database and validates all persisted business data."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else data_directory() / "restaurant.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connection() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY,
                    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    display_name TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('admin', 'counter')),
                    password_hash BLOB NOT NULL,
                    password_salt BLOB NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0, 1)),
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS categories (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE COLLATE NOCASE
                );
                CREATE TABLE IF NOT EXISTS products (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
                    price REAL NOT NULL CHECK(price >= 0),
                    tax_rate REAL NOT NULL DEFAULT 0 CHECK(tax_rate >= 0 AND tax_rate <= 100),
                    available INTEGER NOT NULL DEFAULT 1 CHECK(available IN (0, 1)),
                    image_key TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS dining_tables (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    status TEXT NOT NULL DEFAULT 'Available'
                        CHECK(status IN ('Available', 'Occupied', 'Reserved'))
                );
                CREATE TABLE IF NOT EXISTS orders (
                    id TEXT PRIMARY KEY,
                    order_number INTEGER NOT NULL UNIQUE,
                    order_type TEXT NOT NULL CHECK(order_type IN ('Dine-in', 'Takeaway')),
                    table_id INTEGER REFERENCES dining_tables(id) ON DELETE SET NULL,
                    table_name TEXT,
                    status TEXT NOT NULL CHECK(status IN ('Paid', 'Cancelled')),
                    subtotal REAL NOT NULL,
                    tax REAL NOT NULL,
                    discount REAL NOT NULL,
                    total REAL NOT NULL,
                    payment_method TEXT NOT NULL CHECK(payment_method IN ('Cash', 'UPI', 'Card', 'Split')),
                    notes TEXT NOT NULL DEFAULT '',
                    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS order_items (
                    id INTEGER PRIMARY KEY,
                    order_id TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
                    product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
                    item_name TEXT NOT NULL,
                    quantity INTEGER NOT NULL CHECK(quantity > 0),
                    unit_price REAL NOT NULL CHECK(unit_price >= 0),
                    tax_rate REAL NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS payments (
                    id INTEGER PRIMARY KEY,
                    order_id TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
                    payment_method TEXT NOT NULL CHECK(payment_method IN ('Cash', 'UPI', 'Card')),
                    amount REAL NOT NULL CHECK(amount >= 0)
                );
                CREATE TABLE IF NOT EXISTS ingredients (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    unit TEXT NOT NULL,
                    on_hand REAL NOT NULL DEFAULT 0 CHECK(on_hand >= 0),
                    low_stock_threshold REAL NOT NULL DEFAULT 0 CHECK(low_stock_threshold >= 0),
                    unit_cost REAL NOT NULL DEFAULT 0 CHECK(unit_cost >= 0),
                    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0, 1)),
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS product_recipes (
                    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
                    ingredient_id INTEGER NOT NULL REFERENCES ingredients(id) ON DELETE CASCADE,
                    quantity REAL NOT NULL CHECK(quantity > 0),
                    PRIMARY KEY(product_id, ingredient_id)
                );
                CREATE TABLE IF NOT EXISTS stock_movements (
                    id INTEGER PRIMARY KEY,
                    ingredient_id INTEGER NOT NULL REFERENCES ingredients(id) ON DELETE RESTRICT,
                    quantity_change REAL NOT NULL,
                    movement_type TEXT NOT NULL,
                    reason TEXT NOT NULL DEFAULT '',
                    order_id TEXT REFERENCES orders(id) ON DELETE SET NULL,
                    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_orders_created_at ON orders(created_at);
                CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
                """
            )
            product_columns = {
                row["name"] for row in db.execute("PRAGMA table_info(products)")
            }
            if "image_key" not in product_columns:
                db.execute("ALTER TABLE products ADD COLUMN image_key TEXT NOT NULL DEFAULT ''")
            table_count = db.execute("SELECT COUNT(*) FROM dining_tables").fetchone()[0]
            if not table_count:
                db.executemany(
                    "INSERT INTO dining_tables(name) VALUES (?)",
                    [(f"Table {number}",) for number in range(1, 13)],
                )
            db.executemany(
                "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)",
                [
                    ("restaurant_name", ""),
                    ("restaurant_setup_done", "0"),
                    ("address", ""),
                    ("phone", ""),
                    ("gstin", ""),
                    ("default_tax", "0"),
                    ("default_discount", "0"),
                    ("currency", "₹"),
                    ("backup_dir", str(self.path.parent / "backups")),
                ],
            )
            if db.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
                category_names = ("Burgers", "Pizza", "Pasta", "Sides", "Desserts", "Drinks")
                db.executemany(
                    "INSERT OR IGNORE INTO categories(name) VALUES (?)",
                    [(name,) for name in category_names],
                )
                category_ids = {
                    row["name"]: row["id"]
                    for row in db.execute("SELECT id, name FROM categories")
                }
                sample_menu = [
                    ("Classic Veg Burger", "Burgers", 149, "burger.jpg"),
                    ("Crispy Chicken Burger", "Burgers", 199, "chicken.jpg"),
                    ("Margherita Pizza", "Pizza", 229, "pizza.jpg"),
                    ("Farmhouse Pizza", "Pizza", 299, "pizza.jpg"),
                    ("Creamy White Sauce Pasta", "Pasta", 219, "pasta.jpg"),
                    ("Garden Fresh Salad", "Pasta", 159, "salad.jpg"),
                    ("Golden French Fries", "Sides", 99, "fries.jpg"),
                    ("Spicy Grilled Chicken", "Sides", 249, "chicken.jpg"),
                    ("Chocolate Celebration Cake", "Desserts", 129, "dessert.jpg"),
                    ("Classic Cappuccino", "Drinks", 119, "coffee.jpg"),
                    ("Iced Coffee", "Drinks", 139, "coffee.jpg"),
                    ("Garden Veggie Bowl", "Pasta", 179, "salad.jpg"),
                ]
                db.executemany(
                    """INSERT OR IGNORE INTO products(name, category_id, price, tax_rate, available, image_key)
                       VALUES (?, ?, ?, 0, 1, ?)""",
                    [(name, category_ids[category], price, image) for name, category, price, image in sample_menu],
                )
            db.execute(
                """INSERT INTO payments(order_id, payment_method, amount)
                   SELECT o.id, o.payment_method, o.total FROM orders o
                   WHERE o.payment_method IN ('Cash', 'UPI', 'Card')
                     AND NOT EXISTS (SELECT 1 FROM payments p WHERE p.order_id=o.id)"""
            )

    @staticmethod
    def _hash_password(password: str, salt: bytes | None = None) -> tuple[bytes, bytes]:
        if len(password) < 8:
            raise ValueError("Password must contain at least 8 characters.")
        password_salt = salt or secrets.token_bytes(16)
        password_hash = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), password_salt, 310_000
        )
        return password_hash, password_salt

    def needs_setup(self) -> bool:
        with self._connection() as db:
            return db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0

    def create_initial_users(
        self, admin_name: str, admin_password: str,
        counter_name: str, counter_password: str,
    ) -> None:
        admin_name = admin_name.strip()
        counter_name = counter_name.strip()
        if not admin_name or not counter_name or admin_name.casefold() == counter_name.casefold():
            raise ValueError("Choose two different, non-empty usernames.")
        users = []
        for username, role in ((admin_name, "admin"), (counter_name, "counter")):
            password = admin_password if role == "admin" else counter_password
            password_hash, salt = self._hash_password(password)
            users.append(
                (username, username, role, password_hash, salt, datetime.now().isoformat(timespec="seconds"))
            )
        with self._connection() as db:
            if db.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
                raise ValueError("Initial accounts have already been created.")
            db.executemany(
                """INSERT INTO users(username, display_name, role, password_hash, password_salt, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                users,
            )

    def authenticate(self, username: str, password: str, role: str | None = None) -> dict[str, Any] | None:
        with self._connection() as db:
            row = db.execute(
                "SELECT * FROM users WHERE username = ? COLLATE NOCASE AND active = 1",
                (username.strip(),),
            ).fetchone()
        if not row or (role and row["role"] != role):
            return None
        candidate, _ = self._hash_password(password, row["password_salt"])
        if not hmac.compare_digest(candidate, row["password_hash"]):
            return None
        return dict(row)

    def list_users(self) -> list[dict[str, Any]]:
        with self._connection() as db:
            return [dict(row) for row in db.execute(
                "SELECT id, username, display_name, role, active FROM users ORDER BY username"
            )]

    def save_user(
        self, username: str, display_name: str, role: str, password: str | None = None,
        user_id: int | None = None, active: bool = True,
    ) -> None:
        username, display_name = username.strip(), display_name.strip()
        if not username or not display_name or role not in ("admin", "counter"):
            raise ValueError("Provide a username, display name, and valid role.")
        with self._connection() as db:
            if user_id is not None:
                if password:
                    password_hash, salt = self._hash_password(password)
                    db.execute(
                        """UPDATE users SET username=?, display_name=?, role=?, password_hash=?,
                           password_salt=?, active=? WHERE id=?""",
                        (username, display_name, role, password_hash, salt, int(active), user_id),
                    )
                else:
                    db.execute(
                        "UPDATE users SET username=?, display_name=?, role=?, active=? WHERE id=?",
                        (username, display_name, role, int(active), user_id),
                    )
            else:
                if not password:
                    raise ValueError("A password is required for a new user.")
                password_hash, salt = self._hash_password(password)
                db.execute(
                    """INSERT INTO users(username, display_name, role, password_hash, password_salt, active, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (username, display_name, role, password_hash, salt, int(active),
                     datetime.now().isoformat(timespec="seconds")),
                )

    def list_categories(self) -> list[dict[str, Any]]:
        with self._connection() as db:
            return [dict(row) for row in db.execute("SELECT id, name FROM categories ORDER BY name")]

    def save_category(self, name: str, category_id: int | None = None) -> None:
        name = name.strip()
        if not name:
            raise ValueError("Category name cannot be empty.")
        with self._connection() as db:
            if category_id is None:
                db.execute("INSERT INTO categories(name) VALUES (?)", (name,))
            else:
                db.execute("UPDATE categories SET name=? WHERE id=?", (name, category_id))

    def delete_category(self, category_id: int) -> None:
        with self._connection() as db:
            db.execute("DELETE FROM categories WHERE id=?", (category_id,))

    def list_products(self, available_only: bool = False) -> list[dict[str, Any]]:
        where = "WHERE p.available = 1" if available_only else ""
        with self._connection() as db:
            return [dict(row) for row in db.execute(
                f"""SELECT p.id, p.name, p.category_id, c.name AS category, p.price,
                           p.tax_rate, p.available, p.image_key
                    FROM products p LEFT JOIN categories c ON c.id=p.category_id
                    {where} ORDER BY c.name, p.name"""
            )]

    def save_product(
        self, name: str, category_id: int | None, price: float, tax_rate: float,
        available: bool, product_id: int | None = None, image_key: str = "",
    ) -> None:
        name = name.strip()
        if (not name or not math.isfinite(price) or not math.isfinite(tax_rate)
                or price < 0 or not 0 <= tax_rate <= 100):
            raise ValueError("Enter an item name, a non-negative price, and tax from 0 to 100%.")
        with self._connection() as db:
            if product_id is None:
                db.execute(
                    """INSERT INTO products(name, category_id, price, tax_rate, available, image_key)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (name, category_id, price, tax_rate, int(available), image_key),
                )
            else:
                db.execute(
                    """UPDATE products SET name=?, category_id=?, price=?, tax_rate=?, available=?, image_key=?
                       WHERE id=?""",
                    (name, category_id, price, tax_rate, int(available), image_key, product_id),
                )

    def delete_product(self, product_id: int) -> None:
        with self._connection() as db:
            db.execute("DELETE FROM products WHERE id=?", (product_id,))

    def list_tables(self) -> list[dict[str, Any]]:
        with self._connection() as db:
            return [dict(row) for row in db.execute("SELECT id, name, status FROM dining_tables ORDER BY id")]

    def save_table(self, name: str, status: str, table_id: int | None = None) -> None:
        name = name.strip()
        if not name or status not in ("Available", "Occupied", "Reserved"):
            raise ValueError("Provide a table name and valid status.")
        with self._connection() as db:
            if table_id is None:
                db.execute("INSERT INTO dining_tables(name, status) VALUES (?, ?)", (name, status))
            else:
                db.execute("UPDATE dining_tables SET name=?, status=? WHERE id=?", (name, status, table_id))

    def set_table_status(self, table_id: int, status: str) -> None:
        if status not in ("Available", "Occupied", "Reserved"):
            raise ValueError("Invalid table status.")
        with self._connection() as db:
            db.execute("UPDATE dining_tables SET status=? WHERE id=?", (status, table_id))

    def get_settings(self) -> dict[str, str]:
        with self._connection() as db:
            return {row["key"]: row["value"] for row in db.execute("SELECT key, value FROM settings")}

    def save_settings(self, settings: dict[str, str]) -> None:
        with self._connection() as db:
            db.executemany(
                "INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                [(key, str(value).strip()) for key, value in settings.items()],
            )

    def list_ingredients(self, active_only: bool = False) -> list[dict[str, Any]]:
        where = "WHERE active = 1" if active_only else ""
        with self._connection() as db:
            return [dict(row) for row in db.execute(
                f"""SELECT id, name, unit, on_hand, low_stock_threshold, unit_cost, active,
                           updated_at, CASE WHEN on_hand <= low_stock_threshold THEN 1 ELSE 0 END AS low_stock
                    FROM ingredients {where} ORDER BY name"""
            )]

    def save_ingredient(
        self, name: str, unit: str, low_stock_threshold: float, unit_cost: float,
        opening_stock: float = 0, ingredient_id: int | None = None, user_id: int | None = None,
    ) -> int:
        name, unit = name.strip(), unit.strip()
        values = (low_stock_threshold, unit_cost, opening_stock)
        if (not name or not unit or any(not math.isfinite(value) or value < 0 for value in values)):
            raise ValueError("Provide a name, unit, and non-negative stock, low-stock level, and unit cost.")
        now = datetime.now().isoformat(timespec="seconds")
        with self._connection() as db:
            if ingredient_id is None:
                db.execute(
                    """INSERT INTO ingredients(name, unit, low_stock_threshold, unit_cost, updated_at)
                       VALUES (?, ?, ?, ?, ?)""",
                    (name, unit, low_stock_threshold, unit_cost, now),
                )
                ingredient_id = int(db.execute("SELECT last_insert_rowid()").fetchone()[0])
                if opening_stock:
                    db.execute("UPDATE ingredients SET on_hand=? WHERE id=?", (opening_stock, ingredient_id))
                    db.execute(
                        """INSERT INTO stock_movements(ingredient_id, quantity_change, movement_type,
                           reason, user_id, created_at) VALUES (?, ?, 'Opening stock', 'Initial stock', ?, ?)""",
                        (ingredient_id, opening_stock, user_id, now),
                    )
            else:
                db.execute(
                    """UPDATE ingredients SET name=?, unit=?, low_stock_threshold=?, unit_cost=?,
                       updated_at=? WHERE id=?""",
                    (name, unit, low_stock_threshold, unit_cost, now, ingredient_id),
                )
                if db.execute("SELECT changes()").fetchone()[0] == 0:
                    raise ValueError("Ingredient not found.")
            return ingredient_id

    def adjust_ingredient_stock(
        self, ingredient_id: int, quantity_change: float, reason: str, user_id: int | None = None,
    ) -> None:
        reason = reason.strip()
        if not math.isfinite(quantity_change) or quantity_change == 0 or not reason:
            raise ValueError("Enter a non-zero stock change and a reason.")
        now = datetime.now().isoformat(timespec="seconds")
        with self._connection() as db:
            ingredient = db.execute(
                "SELECT on_hand FROM ingredients WHERE id=? AND active=1", (ingredient_id,)
            ).fetchone()
            if not ingredient:
                raise ValueError("Ingredient not found or inactive.")
            new_stock = ingredient["on_hand"] + quantity_change
            if new_stock < 0:
                raise ValueError("Stock cannot be reduced below zero.")
            db.execute(
                "UPDATE ingredients SET on_hand=?, updated_at=? WHERE id=?",
                (new_stock, now, ingredient_id),
            )
            db.execute(
                """INSERT INTO stock_movements(ingredient_id, quantity_change, movement_type,
                   reason, user_id, created_at) VALUES (?, ?, 'Adjustment', ?, ?, ?)""",
                (ingredient_id, quantity_change, reason, user_id, now),
            )

    def list_recipes(self) -> list[dict[str, Any]]:
        with self._connection() as db:
            return [dict(row) for row in db.execute(
                """SELECT r.product_id, r.ingredient_id, p.name AS product_name,
                          i.name AS ingredient_name, i.unit, r.quantity
                   FROM product_recipes r
                   JOIN products p ON p.id=r.product_id
                   JOIN ingredients i ON i.id=r.ingredient_id
                   ORDER BY p.name, i.name"""
            )]

    def save_recipe(self, product_id: int, ingredient_id: int, quantity: float) -> None:
        if not math.isfinite(quantity) or quantity <= 0:
            raise ValueError("Recipe quantity must be greater than zero.")
        with self._connection() as db:
            valid = db.execute(
                """SELECT 1 FROM products p JOIN ingredients i ON i.id=?
                   WHERE p.id=? AND i.active=1""",
                (ingredient_id, product_id),
            ).fetchone()
            if not valid:
                raise ValueError("Choose an existing menu item and an active ingredient.")
            db.execute(
                """INSERT INTO product_recipes(product_id, ingredient_id, quantity) VALUES (?, ?, ?)
                   ON CONFLICT(product_id, ingredient_id) DO UPDATE SET quantity=excluded.quantity""",
                (product_id, ingredient_id, quantity),
            )

    def delete_recipe(self, product_id: int, ingredient_id: int) -> None:
        with self._connection() as db:
            db.execute(
                "DELETE FROM product_recipes WHERE product_id=? AND ingredient_id=?",
                (product_id, ingredient_id),
            )

    def list_stock_movements(self, limit: int = 300) -> list[dict[str, Any]]:
        with self._connection() as db:
            return [dict(row) for row in db.execute(
                """SELECT m.id, i.name AS ingredient_name, i.unit, m.quantity_change,
                          m.movement_type, m.reason, m.created_at, u.display_name AS user_name,
                          o.order_number
                   FROM stock_movements m
                   JOIN ingredients i ON i.id=m.ingredient_id
                   LEFT JOIN users u ON u.id=m.user_id
                   LEFT JOIN orders o ON o.id=m.order_id
                   ORDER BY m.id DESC LIMIT ?""",
                (limit,),
            )]

    def create_order(
        self, order_type: str, table_id: int | None, items: list[dict[str, Any]],
        payment_method: str, discount: float, notes: str, user_id: int,
        payments: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if order_type not in ("Dine-in", "Takeaway"):
            raise ValueError("Choose Dine-in or Takeaway.")
        if payment_method not in ("Cash", "UPI", "Card"):
            raise ValueError("Choose a supported payment method.")
        if order_type == "Dine-in" and table_id is None:
            raise ValueError("Select a dining table.")
        if not items:
            raise ValueError("Add at least one item to the order.")
        discount = float(discount)
        if not math.isfinite(discount) or discount < 0 or discount > 100:
            raise ValueError("Discount must be between 0 and 100%.")

        with self._connection() as db:
            table_name = None
            if table_id is not None:
                table = db.execute("SELECT name, status FROM dining_tables WHERE id=?", (table_id,)).fetchone()
                if not table:
                    raise ValueError("The selected table no longer exists.")
                if table["status"] == "Reserved":
                    raise ValueError("This table is reserved. Choose another table or update its status.")
                table_name = table["name"]
            lines: list[tuple[int, str, int, float, float]] = []
            subtotal = tax = 0.0
            for item in items:
                product = db.execute(
                    "SELECT id, name, price, tax_rate, available FROM products WHERE id=?",
                    (int(item["product_id"]),),
                ).fetchone()
                quantity = int(item["quantity"])
                if not product or not product["available"] or quantity < 1:
                    raise ValueError("An item is unavailable or has an invalid quantity. Refresh and retry.")
                line_amount = product["price"] * quantity
                subtotal += line_amount
                tax += line_amount * product["tax_rate"] / 100
                lines.append((product["id"], product["name"], quantity, product["price"], product["tax_rate"]))
            subtotal = round(subtotal, 2)
            tax = round(tax, 2)
            discount_amount = round(subtotal * discount / 100, 2)
            total = round(subtotal + tax - discount_amount, 2)
            stock_requirements: dict[int, float] = {}
            for item in items:
                for recipe in db.execute(
                    "SELECT ingredient_id, quantity FROM product_recipes WHERE product_id=?",
                    (int(item["product_id"]),),
                ):
                    ingredient_id = recipe["ingredient_id"]
                    stock_requirements[ingredient_id] = (
                        stock_requirements.get(ingredient_id, 0)
                        + recipe["quantity"] * int(item["quantity"])
                    )
            for ingredient_id, quantity_needed in stock_requirements.items():
                ingredient = db.execute(
                    "SELECT name, unit, on_hand FROM ingredients WHERE id=? AND active=1",
                    (ingredient_id,),
                ).fetchone()
                if not ingredient:
                    raise ValueError("A recipe ingredient is unavailable. Update the recipe and retry.")
                if ingredient["on_hand"] < quantity_needed:
                    raise ValueError(
                        f'Insufficient stock for {ingredient["name"]}: '
                        f'{ingredient["on_hand"]:g} {ingredient["unit"]} available, '
                        f'{quantity_needed:g} required.'
                    )
            if payments:
                allocations = [
                    {"method": allocation["method"], "amount": round(float(allocation["amount"]), 2)}
                    for allocation in payments if float(allocation["amount"]) > 0
                ]
                if len(allocations) < 2 or any(
                    allocation["method"] not in ("Cash", "UPI", "Card") or allocation["amount"] <= 0
                    for allocation in allocations
                ):
                    raise ValueError("A split payment needs at least two valid payment amounts.")
                if round(sum(allocation["amount"] for allocation in allocations), 2) != total:
                    raise ValueError("Split payment amounts must add up to the order total.")
                payment_method = "Split"
            else:
                allocations = [{"method": payment_method, "amount": total}]
            order_id = str(uuid.uuid4())
            created_at = datetime.now().isoformat(timespec="seconds")
            order_number = db.execute("SELECT COALESCE(MAX(order_number), 0) + 1 FROM orders").fetchone()[0]
            db.execute(
                """INSERT INTO orders(id, order_number, order_type, table_id, table_name, status,
                   subtotal, tax, discount, total, payment_method, notes, user_id, created_at)
                   VALUES (?, ?, ?, ?, ?, 'Paid', ?, ?, ?, ?, ?, ?, ?, ?)""",
                (order_id, order_number, order_type, table_id if order_type == "Dine-in" else None,
                 table_name if order_type == "Dine-in" else None, subtotal, tax, discount_amount, total,
                 payment_method, notes.strip(), user_id, created_at),
            )
            db.executemany(
                """INSERT INTO order_items(order_id, product_id, item_name, quantity, unit_price, tax_rate)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                [(order_id, *line) for line in lines],
            )
            db.executemany(
                "INSERT INTO payments(order_id, payment_method, amount) VALUES (?, ?, ?)",
                [(order_id, allocation["method"], allocation["amount"]) for allocation in allocations],
            )
            for ingredient_id, quantity_needed in stock_requirements.items():
                db.execute(
                    "UPDATE ingredients SET on_hand=on_hand-?, updated_at=? WHERE id=?",
                    (quantity_needed, created_at, ingredient_id),
                )
                db.execute(
                    """INSERT INTO stock_movements(ingredient_id, quantity_change, movement_type,
                       reason, order_id, user_id, created_at)
                       VALUES (?, ?, 'Sale', ?, ?, ?, ?)""",
                    (ingredient_id, -quantity_needed, f"Order #{order_number}", order_id, user_id, created_at),
                )
            if order_type == "Dine-in":
                db.execute("UPDATE dining_tables SET status='Occupied' WHERE id=?", (table_id,))
            return self.get_order(order_id, connection=db)

    def get_order(self, order_id: str, connection: sqlite3.Connection | None = None) -> dict[str, Any]:
        if connection is not None:
            row = connection.execute(
                "SELECT o.*, u.display_name AS cashier FROM orders o LEFT JOIN users u ON u.id=o.user_id WHERE o.id=?",
                (order_id,),
            ).fetchone()
            items = connection.execute(
                "SELECT item_name, quantity, unit_price, tax_rate FROM order_items WHERE order_id=? ORDER BY id",
                (order_id,),
            ).fetchall()
            payments = connection.execute(
                "SELECT payment_method, amount FROM payments WHERE order_id=? ORDER BY id",
                (order_id,),
            ).fetchall()
            if not row:
                raise ValueError("Order not found.")
            result = dict(row)
            result["items"] = [dict(item) for item in items]
            result["payments"] = [dict(payment) for payment in payments]
            return result
        with self._connection() as db:
            return self.get_order(order_id, connection=db)

    def list_orders(self, limit: int = 500) -> list[dict[str, Any]]:
        with self._connection() as db:
            return [dict(row) for row in db.execute(
                """SELECT o.id, o.order_number, o.order_type, o.table_name, o.status, o.total,
                          o.payment_method, o.created_at, u.display_name AS cashier
                   FROM orders o LEFT JOIN users u ON u.id=o.user_id
                   ORDER BY o.order_number DESC LIMIT ?""",
                (limit,),
            )]

    def cancel_order(self, order_id: str) -> None:
        with self._connection() as db:
            row = db.execute("SELECT table_id, status FROM orders WHERE id=?", (order_id,)).fetchone()
            if not row:
                raise ValueError("Order not found.")
            if row["status"] == "Cancelled":
                raise ValueError("This order is already cancelled.")
            db.execute("UPDATE orders SET status='Cancelled' WHERE id=?", (order_id,))
            if row["table_id"] is not None:
                db.execute(
                    """UPDATE dining_tables SET status='Available' WHERE id=?
                       AND NOT EXISTS (SELECT 1 FROM orders WHERE table_id=? AND status='Paid')""",
                    (row["table_id"], row["table_id"]),
                )
            for movement in db.execute(
                """SELECT ingredient_id, -quantity_change AS quantity_change
                   FROM stock_movements WHERE order_id=? AND movement_type='Sale'""",
                (order_id,),
            ).fetchall():
                now = datetime.now().isoformat(timespec="seconds")
                db.execute(
                    "UPDATE ingredients SET on_hand=on_hand+?, updated_at=? WHERE id=?",
                    (movement["quantity_change"], now, movement["ingredient_id"]),
                )
                db.execute(
                    """INSERT INTO stock_movements(ingredient_id, quantity_change, movement_type,
                       reason, order_id, created_at) VALUES (?, ?, 'Order reversal', ?, ?, ?)""",
                    (movement["ingredient_id"], movement["quantity_change"],
                     f"Cancelled order {order_id}", order_id, now),
                )

    def sales_summary(self, start: str, end: str) -> dict[str, Any]:
        with self._connection() as db:
            row = db.execute(
                """SELECT COUNT(*) AS order_count,
                          COALESCE(SUM(subtotal), 0) AS subtotal,
                          COALESCE(SUM(tax), 0) AS tax,
                          COALESCE(SUM(discount), 0) AS discount,
                          COALESCE(SUM(total), 0) AS total
                   FROM orders WHERE status='Paid' AND date(created_at) BETWEEN date(?) AND date(?)""",
                (start, end),
            ).fetchone()
            methods = [dict(item) for item in db.execute(
                """SELECT p.payment_method, COUNT(DISTINCT o.id) AS count, COALESCE(SUM(p.amount), 0) AS total
                   FROM orders o JOIN payments p ON p.order_id=o.id
                   WHERE o.status='Paid' AND date(o.created_at) BETWEEN date(?) AND date(?)
                   GROUP BY p.payment_method ORDER BY p.payment_method""",
                (start, end),
            )]
            return {**dict(row), "payment_methods": methods}

    def backup(self, destination: str | Path) -> Path:
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        source = sqlite3.connect(self.path)
        backup = sqlite3.connect(target)
        try:
            source.backup(backup)
        finally:
            backup.close()
            source.close()
        return target

    def restore(self, source_path: str | Path) -> None:
        source = Path(source_path)
        if not source.is_file():
            raise ValueError("Backup file does not exist.")
        if source.resolve() == self.path.resolve():
            raise ValueError("Choose a backup file, not the database currently in use.")
        with closing(sqlite3.connect(source)) as incoming:
            valid = incoming.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'"
            ).fetchone()
            integrity = incoming.execute("PRAGMA integrity_check").fetchone()
            if not valid or not integrity or integrity[0] != "ok":
                raise ValueError("This is not a valid restaurant database backup.")
            with closing(sqlite3.connect(self.path)) as current:
                incoming.backup(current)
        self._initialize()

    def automatic_backup(self) -> Path:
        settings = self.get_settings()
        folder = Path(settings["backup_dir"])
        folder.mkdir(parents=True, exist_ok=True)
        destination = folder / f"restaurant-{datetime.now():%Y%m%d-%H%M%S}.sqlite3"
        path = self.backup(destination)
        today = datetime.now().date().isoformat()
        self.save_settings({
            "last_auto_backup": today,
            "last_backup_prompt": today,
        })
        return path

    def automatic_backup_if_due(self) -> Path | None:
        today = datetime.now().date().isoformat()
        if self.get_settings().get("last_auto_backup") == today:
            return None
        return self.automatic_backup()

    def daily_backup_prompt_due(self) -> bool:
        today = datetime.now().date().isoformat()
        settings = self.get_settings()
        return (
            settings.get("last_auto_backup") != today
            and settings.get("last_backup_prompt") != today
        )

    def mark_daily_backup_prompted(self) -> None:
        self.save_settings({"last_backup_prompt": datetime.now().date().isoformat()})
