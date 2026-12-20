"""Create and populate a realistic, deterministic sample e-commerce SQLite database."""
from __future__ import annotations

import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

DDL = """
CREATE TABLE customers (
    customer_id INTEGER PRIMARY KEY,      -- unique customer id
    name        TEXT NOT NULL,            -- full name
    email       TEXT NOT NULL UNIQUE,     -- contact email
    city        TEXT,                     -- city of residence
    country     TEXT,                     -- country of residence
    signup_date TEXT NOT NULL             -- ISO date (YYYY-MM-DD) the customer registered
);

CREATE TABLE products (
    product_id INTEGER PRIMARY KEY,       -- unique product id
    name       TEXT NOT NULL,             -- product name
    category   TEXT NOT NULL,             -- Electronics, Home & Kitchen, Books, Clothing, Sports
    price      REAL NOT NULL,             -- current list price in USD
    stock      INTEGER NOT NULL           -- units currently in stock
);

CREATE TABLE orders (
    order_id     INTEGER PRIMARY KEY,     -- unique order id
    customer_id  INTEGER NOT NULL,        -- customer who placed the order
    order_date   TEXT NOT NULL,           -- ISO date (YYYY-MM-DD)
    status       TEXT NOT NULL,           -- delivered, shipped, pending, cancelled
    total_amount REAL NOT NULL,           -- order total in USD (sum of its items)
    FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
);

CREATE TABLE order_items (
    item_id    INTEGER PRIMARY KEY,       -- unique line-item id
    order_id   INTEGER NOT NULL,          -- parent order
    product_id INTEGER NOT NULL,          -- product purchased
    quantity   INTEGER NOT NULL,          -- units purchased
    unit_price REAL NOT NULL,             -- price per unit at purchase time in USD
    FOREIGN KEY (order_id) REFERENCES orders(order_id),
    FOREIGN KEY (product_id) REFERENCES products(product_id)
);

CREATE INDEX idx_orders_customer ON orders(customer_id);
CREATE INDEX idx_items_order ON order_items(order_id);
CREATE INDEX idx_items_product ON order_items(product_id);
"""

FIRST = ["Aarav", "Priya", "Liam", "Emma", "Noah", "Olivia", "Mateo", "Sofia", "Yuki", "Hiro",
         "Amara", "Kwame", "Chen", "Mei", "Lucas", "Isabella", "Omar", "Fatima", "Ivan", "Anya"]
LAST = ["Sharma", "Patel", "Smith", "Johnson", "Garcia", "Martinez", "Tanaka", "Sato", "Okafor",
        "Mensah", "Wang", "Li", "Silva", "Rossi", "Khan", "Hassan", "Petrov", "Ivanova", "Brown", "Davis"]
PLACES = [("Mumbai", "India"), ("Kolkata", "India"), ("Delhi", "India"), ("New York", "USA"),
          ("Austin", "USA"), ("London", "UK"), ("Manchester", "UK"), ("Berlin", "Germany"),
          ("Tokyo", "Japan"), ("Sydney", "Australia"), ("Toronto", "Canada"), ("Paris", "France")]

PRODUCTS = [
    ("Wireless Earbuds", "Electronics", 59.99), ("Bluetooth Speaker", "Electronics", 39.50),
    ("4K Action Camera", "Electronics", 129.00), ("Smartwatch", "Electronics", 199.99),
    ("USB-C Hub", "Electronics", 34.90), ("Mechanical Keyboard", "Electronics", 89.00),
    ("Air Fryer", "Home & Kitchen", 79.95), ("Espresso Machine", "Home & Kitchen", 149.00),
    ("Cast Iron Skillet", "Home & Kitchen", 29.99), ("Robot Vacuum", "Home & Kitchen", 249.00),
    ("Chef's Knife", "Home & Kitchen", 49.50), ("Python Crash Course", "Books", 31.99),
    ("Data Science Handbook", "Books", 44.00), ("The Pragmatic Programmer", "Books", 39.95),
    ("Mystery Novel Box Set", "Books", 24.99), ("Cooking Basics Cookbook", "Books", 19.99),
    ("Running Shoes", "Clothing", 74.99), ("Denim Jacket", "Clothing", 64.00),
    ("Wool Sweater", "Clothing", 55.00), ("Rain Coat", "Clothing", 89.90),
    ("Yoga Mat", "Sports", 24.50), ("Dumbbell Set", "Sports", 99.00),
    ("Camping Tent", "Sports", 139.00), ("Cycling Helmet", "Sports", 45.00),
]


def seed(db_path: str, rng_seed: int = 42) -> dict[str, int]:
    """(Re)create the sample database. Deterministic for a given seed."""
    rng = random.Random(rng_seed)
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()

    con = sqlite3.connect(path)
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(DDL)

    # Customers (signup between 2023-06 and 2025-09)
    start, end = date(2023, 6, 1), date(2025, 9, 30)
    customers = []
    for i in range(1, 61):
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
        city, country = rng.choice(PLACES)
        signup = start + timedelta(days=rng.randint(0, (end - start).days))
        customers.append((i, name, f"{name.lower().replace(' ', '.')}{i}@example.com",
                          city, country, signup.isoformat()))
    con.executemany("INSERT INTO customers VALUES (?,?,?,?,?,?)", customers)

    # Products
    con.executemany(
        "INSERT INTO products VALUES (?,?,?,?,?)",
        [(i, n, c, p, rng.randint(5, 200)) for i, (n, c, p) in enumerate(PRODUCTS, start=1)],
    )

    # Orders: only the first 50 customers ever order (last 10 never do)
    last_day = date(2025, 12, 31)
    item_id = 0
    for order_id in range(1, 301):
        cust = rng.choice(customers[:50])
        signup = date.fromisoformat(cust[5])
        order_date = signup + timedelta(days=rng.randint(0, (last_day - signup).days))
        status = rng.choices(["delivered", "shipped", "pending", "cancelled"], [70, 10, 8, 12])[0]
        items, total = [], 0.0
        for pid in rng.sample(range(1, len(PRODUCTS) + 1), rng.randint(1, 4)):
            qty, price = rng.randint(1, 3), PRODUCTS[pid - 1][2]
            item_id += 1
            items.append((item_id, order_id, pid, qty, price))
            total += qty * price
        con.execute("INSERT INTO orders VALUES (?,?,?,?,?)",
                    (order_id, cust[0], order_date.isoformat(), status, round(total, 2)))
        con.executemany("INSERT INTO order_items VALUES (?,?,?,?,?)", items)

    con.commit()
    counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("customers", "products", "orders", "order_items")}
    con.close()
    return counts