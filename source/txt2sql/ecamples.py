"""Verified few-shot (question, SQL) pairs and loader."""
from __future__ import annotations

import json
from pathlib import Path

# Curated (question, verified SQL) pairs for the sample e-commerce database.
FEW_SHOT_EXAMPLES: list[tuple[str, str]] = [
    ("How many customers do we have?",
     "SELECT COUNT(*) AS customer_count FROM customers;"),
    ("What are the top 5 products by total revenue?",
     "SELECT p.name, ROUND(SUM(oi.quantity * oi.unit_price), 2) AS revenue\n"
     "FROM order_items oi\nJOIN products p ON p.product_id = oi.product_id\n"
     "JOIN orders o ON o.order_id = oi.order_id\nWHERE o.status != 'cancelled'\n"
     "GROUP BY p.product_id ORDER BY revenue DESC LIMIT 5;"),
    ("Show total revenue per month in 2025",
     "SELECT strftime('%Y-%m', order_date) AS month, ROUND(SUM(total_amount), 2) AS revenue\n"
     "FROM orders\nWHERE status != 'cancelled' AND order_date >= '2025-01-01' AND order_date < '2026-01-01'\n"
     "GROUP BY month ORDER BY month;"),
    ("Which customers have spent the most money?",
     "SELECT c.name, c.country, ROUND(SUM(o.total_amount), 2) AS total_spent\n"
     "FROM customers c JOIN orders o ON o.customer_id = c.customer_id\n"
     "WHERE o.status != 'cancelled'\nGROUP BY c.customer_id ORDER BY total_spent DESC LIMIT 10;"),
    ("How many orders are there in each status?",
     "SELECT status, COUNT(*) AS order_count FROM orders GROUP BY status ORDER BY order_count DESC;"),
    ("List customers who have never placed an order",
     "SELECT c.customer_id, c.name, c.email\nFROM customers c\n"
     "LEFT JOIN orders o ON o.customer_id = c.customer_id\nWHERE o.order_id IS NULL;"),
    ("What is the average order value by country?",
     "SELECT c.country, ROUND(AVG(o.total_amount), 2) AS avg_order_value\n"
     "FROM orders o JOIN customers c ON c.customer_id = o.customer_id\n"
     "WHERE o.status != 'cancelled'\nGROUP BY c.country ORDER BY avg_order_value DESC;"),
    ("Which product categories sell the most units?",
     "SELECT p.category, SUM(oi.quantity) AS units_sold\n"
     "FROM order_items oi JOIN products p ON p.product_id = oi.product_id\n"
     "JOIN orders o ON o.order_id = oi.order_id\nWHERE o.status != 'cancelled'\n"
     "GROUP BY p.category ORDER BY units_sold DESC;"),
    ("Which products are low in stock, with fewer than 20 units?",
     "SELECT name, category, stock FROM products WHERE stock < 20 ORDER BY stock ASC;"),
    ("How many new customers signed up each year?",
     "SELECT strftime('%Y', signup_date) AS year, COUNT(*) AS new_customers\n"
     "FROM customers GROUP BY year ORDER BY year;"),
    ("What is the best-selling product in each category?",
     "WITH units AS (\n  SELECT p.category, p.name, SUM(oi.quantity) AS units_sold\n"
     "  FROM order_items oi JOIN products p ON p.product_id = oi.product_id\n"
     "  JOIN orders o ON o.order_id = oi.order_id WHERE o.status != 'cancelled'\n"
     "  GROUP BY p.product_id\n), ranked AS (\n"
     "  SELECT *, ROW_NUMBER() OVER (PARTITION BY category ORDER BY units_sold DESC) AS rn FROM units\n)\n"
     "SELECT category, name, units_sold FROM ranked WHERE rn = 1 ORDER BY category;"),
    ("Show the 10 most recent orders with the customer name",
     "SELECT o.order_id, c.name AS customer, o.order_date, o.status, o.total_amount\n"
     "FROM orders o JOIN customers c ON c.customer_id = o.customer_id\n"
     "ORDER BY o.order_date DESC, o.order_id DESC LIMIT 10;"),
    ("Which customers placed more than 6 orders?",
     "SELECT c.name, COUNT(o.order_id) AS order_count\n"
     "FROM customers c JOIN orders o ON o.customer_id = c.customer_id\n"
     "GROUP BY c.customer_id HAVING COUNT(o.order_id) > 6 ORDER BY order_count DESC;"),
    ("What percentage of orders were cancelled?",
     "SELECT ROUND(100.0 * SUM(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END) / COUNT(*), 2)\n"
     "  AS cancellation_rate_pct\nFROM orders;"),
]

SAMPLE_TABLES = {"customers", "products", "orders", "order_items"}


def load_examples(examples_path: str, table_names: list[str]) -> list[tuple[str, str]]:
    """Custom JSON file ([{"question":..,"sql":..}]) wins; else bundled pairs if the sample schema is present."""
    if examples_path:
        data = json.loads(Path(examples_path).read_text(encoding="utf-8"))
        return [(d["question"], d["sql"]) for d in data]
    if SAMPLE_TABLES <= {t.lower() for t in table_names}:
        return list(FEW_SHOT_EXAMPLES)
    return []
