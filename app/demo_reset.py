"""Reset Dishari · দিশারী to a clean, polished showcase state before a client demo.

Preserves existing `admin_users` accounts so you don't need to re-create your login,
re-seeds the 16 curated Bangla & English books (with both sale and MRP-only editions),
and adds 2 realistic showcase orders for live Order Tracking & Admin Order demos.

Usage:
    .\\.venv\\Scripts\\python -m app.demo_reset
"""

from app.admin_auth import has_any_admin
from app.config import ADMIN_PATH
from app.database import get_book_by_slug, get_conn, init_db
from app.seed import seed_database


def seed_demo_orders_if_empty() -> None:
    """Insert 2 showcase orders if the orders table is currently empty."""
    with get_conn() as conn:
        cnt = conn.execute("SELECT COUNT(*) AS c FROM orders").fetchone()["c"]
        if cnt > 0:
            return

    b1 = get_book_by_slug("sesher-kobita-collector-edition")
    b2 = get_book_by_slug("alchemy-of-happiness-kimiya-e-saadat")
    b3 = get_book_by_slug("deshe-bideshe")

    with get_conn() as conn:
        if b1 and b2:
            sub1 = b1["price"] + b2["price"]
            disc1 = round(sub1 * 0.10)
            ship1 = 60
            tot1 = sub1 - disc1 + ship1
            cur1 = conn.execute(
                """
                INSERT INTO orders (
                    order_number, customer_name, phone, email, city, address,
                    delivery_zone, payment_method, payment_ref, promo_code, notes,
                    subtotal, shipping_fee, discount_amount, total, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "AK-DEMO-1001",
                    "Farhana Rahman",
                    "01711000001",
                    "farhana@example.com",
                    "Dhaka",
                    "House 14, Road 7, Dhanmondi",
                    "dhaka",
                    "bKash",
                    "BKH948210",
                    "KITAB10",
                    "Please include kraft gift wrap",
                    sub1,
                    ship1,
                    disc1,
                    tot1,
                    "Shipped",
                ),
            )
            oid1 = cur1.lastrowid
            for b in (b1, b2):
                conn.execute(
                    """
                    INSERT INTO order_items (
                        order_id, book_id, book_slug, book_title_en, book_title_bn,
                        author_name, cover_palette, cover_url, unit_price, quantity
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                    """,
                    (
                        oid1,
                        b["id"],
                        b["slug"],
                        b["title_en"],
                        b["title_bn"],
                        b["author_name_en"],
                        b["cover_palette"],
                        b["cover_url"],
                        b["price"],
                    ),
                )

        if b3:
            sub2 = b3["price"] * 2
            ship2 = 110
            tot2 = sub2 + ship2
            cur2 = conn.execute(
                """
                INSERT INTO orders (
                    order_number, customer_name, phone, email, city, address,
                    delivery_zone, payment_method, payment_ref, promo_code, notes,
                    subtotal, shipping_fee, discount_amount, total, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "AK-DEMO-1002",
                    "Mahmudul Hasan",
                    "01711000002",
                    "mahmud@example.com",
                    "Chattogram",
                    "24 Nasirabad Housing Society",
                    "outside",
                    "Cash on Delivery",
                    "",
                    "",
                    "Call before delivery",
                    sub2,
                    ship2,
                    0,
                    tot2,
                    "Pending",
                ),
            )
            oid2 = cur2.lastrowid
            conn.execute(
                """
                INSERT INTO order_items (
                    order_id, book_id, book_slug, book_title_en, book_title_bn,
                    author_name, cover_palette, cover_url, unit_price, quantity
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 2)
                """,
                (
                    oid2,
                    b3["id"],
                    b3["slug"],
                    b3["title_en"],
                    b3["title_bn"],
                    b3["author_name_en"],
                    b3["cover_palette"],
                    b3["cover_url"],
                    b3["price"],
                ),
            )


def reset_for_demo() -> None:
    init_db()
    with get_conn() as conn:
        conn.executescript(
            """
            DELETE FROM order_items;
            DELETE FROM orders;
            DELETE FROM reviews;
            DELETE FROM books;
            DELETE FROM authors;
            DELETE FROM publishers;
            DELETE FROM categories;
            DELETE FROM sqlite_sequence
            WHERE name IN ('order_items', 'orders', 'reviews', 'books', 'authors', 'publishers', 'categories');
            """
        )

    seed_database()
    seed_demo_orders_if_empty()

    print("\n  ✦ Dishari · দিশারী reset to clean Client Demo state!")
    print("  ✦ Catalog: 16 curated Bangla & English titles (14 discounted + 2 regular MRP)")
    print("  ✦ Demo Orders:")
    print("      • AK-DEMO-1001 | Phone: 01711000001 | Status: Shipped  (great for /track-order)")
    print("      • AK-DEMO-1002 | Phone: 01711000002 | Status: Pending  (great for Curator's Desk update)")
    print("  ✦ Promo Codes: KITAB10 (10% off), READER15 (15% off), BOI100 (৳100 off)")
    print(f"  ✦ Private Admin: http://127.0.0.1:8000{ADMIN_PATH}/login")
    if not has_any_admin():
        print("  ! Reminder: Create your admin login before the demo:")
        print("      .\\.venv\\Scripts\\python -m app.manage_admin create-owner")
    print()


if __name__ == "__main__":
    reset_for_demo()
