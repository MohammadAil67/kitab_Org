import json
import random
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from app.config import COVER_PALETTES, DB_PATH, FREE_SHIPPING_THRESHOLD, PROMO_CODES, SHIPPING_RATES


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9\s-]", "", text.lower()).strip()
    slug = re.sub(r"[-\s]+", "-", cleaned)
    return slug or f"item-{random.randint(1000, 9999)}"


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT UNIQUE NOT NULL,
                name_en TEXT NOT NULL,
                name_bn TEXT NOT NULL,
                description_en TEXT DEFAULT '',
                description_bn TEXT DEFAULT '',
                icon TEXT DEFAULT 'book',
                sort_order INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS authors (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT UNIQUE NOT NULL,
                name_en TEXT NOT NULL,
                name_bn TEXT NOT NULL,
                bio_en TEXT DEFAULT '',
                bio_bn TEXT DEFAULT '',
                era_or_tag TEXT DEFAULT '',
                initials TEXT DEFAULT 'AK',
                accent_color TEXT DEFAULT '#7A2822',
                featured INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS publishers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT UNIQUE NOT NULL,
                name_en TEXT NOT NULL,
                name_bn TEXT NOT NULL,
                location TEXT DEFAULT 'Dhaka',
                established_year INTEGER DEFAULT 2000,
                description_en TEXT DEFAULT '',
                description_bn TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS books (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT UNIQUE NOT NULL,
                isbn TEXT DEFAULT '',
                title_en TEXT NOT NULL,
                title_bn TEXT NOT NULL,
                subtitle_en TEXT DEFAULT '',
                subtitle_bn TEXT DEFAULT '',
                author_id INTEGER NOT NULL REFERENCES authors(id) ON DELETE RESTRICT,
                publisher_id INTEGER NOT NULL REFERENCES publishers(id) ON DELETE RESTRICT,
                category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE RESTRICT,
                translator TEXT DEFAULT '',
                language TEXT DEFAULT 'Bangla',
                binding TEXT DEFAULT 'Hardcover',
                pages INTEGER DEFAULT 220,
                publication_year INTEGER DEFAULT 2024,
                price INTEGER DEFAULT NULL,
                original_price INTEGER NOT NULL,
                stock INTEGER DEFAULT 20,
                is_featured INTEGER DEFAULT 0,
                is_bestseller INTEGER DEFAULT 0,
                is_new_arrival INTEGER DEFAULT 0,
                is_preorder INTEGER DEFAULT 0,
                curator_pick INTEGER DEFAULT 0,
                curator_note_en TEXT DEFAULT '',
                curator_note_bn TEXT DEFAULT '',
                cover_url TEXT DEFAULT '',
                cover_palette TEXT DEFAULT 'oxblood',
                synopsis_en TEXT DEFAULT '',
                synopsis_bn TEXT DEFAULT '',
                sample_pages_json TEXT DEFAULT '[]',
                rating REAL DEFAULT 4.8,
                review_count INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
                reader_name TEXT NOT NULL,
                rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
                comment TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_number TEXT UNIQUE NOT NULL,
                customer_name TEXT NOT NULL,
                phone TEXT NOT NULL,
                email TEXT DEFAULT '',
                city TEXT NOT NULL,
                address TEXT NOT NULL,
                delivery_zone TEXT NOT NULL DEFAULT 'dhaka',
                payment_method TEXT NOT NULL DEFAULT 'Cash on Delivery',
                payment_ref TEXT DEFAULT '',
                promo_code TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                subtotal INTEGER NOT NULL,
                shipping_fee INTEGER NOT NULL,
                discount_amount INTEGER DEFAULT 0,
                total INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'Pending',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
                book_id INTEGER REFERENCES books(id) ON DELETE SET NULL,
                book_slug TEXT DEFAULT '',
                book_title_en TEXT NOT NULL,
                book_title_bn TEXT NOT NULL,
                author_name TEXT DEFAULT '',
                cover_palette TEXT DEFAULT 'oxblood',
                cover_url TEXT DEFAULT '',
                unit_price INTEGER NOT NULL,
                quantity INTEGER NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_books_category ON books(category_id);
            CREATE INDEX IF NOT EXISTS idx_books_author ON books(author_id);
            CREATE INDEX IF NOT EXISTS idx_books_publisher ON books(publisher_id);
            CREATE INDEX IF NOT EXISTS idx_orders_number ON orders(order_number);

            CREATE TABLE IF NOT EXISTS admin_users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                full_name TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'owner',
                password_hash TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS admin_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES admin_users(id) ON DELETE CASCADE,
                token_hash TEXT UNIQUE NOT NULL,
                csrf_token TEXT NOT NULL,
                ip_address TEXT DEFAULT '',
                user_agent TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                last_seen_at TEXT DEFAULT CURRENT_TIMESTAMP,
                expires_at TEXT NOT NULL,
                revoked INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS admin_login_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL,
                ip_address TEXT NOT NULL,
                succeeded INTEGER NOT NULL DEFAULT 0,
                attempted_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS admin_audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER REFERENCES admin_users(id) ON DELETE SET NULL,
                actor_email TEXT DEFAULT '',
                action TEXT NOT NULL,
                target TEXT DEFAULT '',
                ip_address TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE INDEX IF NOT EXISTS idx_admin_sessions_token ON admin_sessions(token_hash);
            CREATE INDEX IF NOT EXISTS idx_admin_attempts_lookup ON admin_login_attempts(ip_address, email, attempted_at);
            CREATE INDEX IF NOT EXISTS idx_admin_audit_created ON admin_audit_log(created_at);
            """
        )
    _migrate_nullable_sale_price()


def _migrate_nullable_sale_price() -> None:
    """Migrate existing books table so `price` (sale price) accepts NULL."""
    conn = sqlite3.connect(DB_PATH, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        cols = {r["name"]: dict(r) for r in conn.execute("PRAGMA table_info(books)").fetchall()}
        if "price" not in cols or cols["price"]["notnull"] == 0:
            return

        conn.execute("PRAGMA foreign_keys = OFF;")
        conn.execute("BEGIN;")
        conn.executescript(
            """
            CREATE TABLE books_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT UNIQUE NOT NULL,
                isbn TEXT DEFAULT '',
                title_en TEXT NOT NULL,
                title_bn TEXT NOT NULL,
                subtitle_en TEXT DEFAULT '',
                subtitle_bn TEXT DEFAULT '',
                author_id INTEGER NOT NULL REFERENCES authors(id) ON DELETE RESTRICT,
                publisher_id INTEGER NOT NULL REFERENCES publishers(id) ON DELETE RESTRICT,
                category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE RESTRICT,
                translator TEXT DEFAULT '',
                language TEXT DEFAULT 'Bangla',
                binding TEXT DEFAULT 'Hardcover',
                pages INTEGER DEFAULT 220,
                publication_year INTEGER DEFAULT 2024,
                price INTEGER DEFAULT NULL,
                original_price INTEGER NOT NULL,
                stock INTEGER DEFAULT 20,
                is_featured INTEGER DEFAULT 0,
                is_bestseller INTEGER DEFAULT 0,
                is_new_arrival INTEGER DEFAULT 0,
                is_preorder INTEGER DEFAULT 0,
                curator_pick INTEGER DEFAULT 0,
                curator_note_en TEXT DEFAULT '',
                curator_note_bn TEXT DEFAULT '',
                cover_url TEXT DEFAULT '',
                cover_palette TEXT DEFAULT 'oxblood',
                synopsis_en TEXT DEFAULT '',
                synopsis_bn TEXT DEFAULT '',
                sample_pages_json TEXT DEFAULT '[]',
                rating REAL DEFAULT 4.8,
                review_count INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            INSERT INTO books_new SELECT * FROM books;
            DROP TABLE books;
            ALTER TABLE books_new RENAME TO books;
            CREATE INDEX IF NOT EXISTS idx_books_category ON books(category_id);
            CREATE INDEX IF NOT EXISTS idx_books_author ON books(author_id);
            CREATE INDEX IF NOT EXISTS idx_books_publisher ON books(publisher_id);
            """
        )
        conn.execute("COMMIT;")
        conn.execute("PRAGMA foreign_keys = ON;")
    except Exception:
        conn.execute("ROLLBACK;")
        raise
    finally:
        conn.close()


def _hydrate_book(row: sqlite3.Row) -> Dict[str, Any]:
    book = dict(row)
    raw_sale = book.get("price")
    orig = int(book.get("original_price") or 0)

    if raw_sale is not None and int(raw_sale) > 0:
        sale_price: Optional[int] = int(raw_sale)
        effective_price = sale_price
    else:
        sale_price = None
        effective_price = orig

    book["sale_price"] = sale_price
    book["price"] = effective_price

    if sale_price is not None and orig > sale_price and orig > 0:
        book["discount_percent"] = round(((orig - sale_price) / orig) * 100)
        book["savings"] = orig - sale_price
    else:
        book["discount_percent"] = 0
        book["savings"] = 0

    palette_key = book.get("cover_palette") or "oxblood"
    book["palette"] = COVER_PALETTES.get(palette_key, COVER_PALETTES["oxblood"])

    try:
        book["sample_pages"] = json.loads(book.get("sample_pages_json") or "[]")
    except (ValueError, TypeError):
        book["sample_pages"] = []
    return book


BOOK_SELECT = """
    SELECT
        b.*,
        a.name_en AS author_name_en,
        a.name_bn AS author_name_bn,
        a.slug AS author_slug,
        a.era_or_tag AS author_era,
        p.name_en AS publisher_name_en,
        p.name_bn AS publisher_name_bn,
        p.slug AS publisher_slug,
        c.name_en AS category_name_en,
        c.name_bn AS category_name_bn,
        c.slug AS category_slug
    FROM books b
    JOIN authors a ON b.author_id = a.id
    JOIN publishers p ON b.publisher_id = p.id
    JOIN categories c ON b.category_id = c.id
"""


def get_home_data() -> Dict[str, Any]:
    with get_conn() as conn:
        hero_row = conn.execute(
            f"{BOOK_SELECT} WHERE b.is_featured = 1 ORDER BY b.id DESC LIMIT 1"
        ).fetchone()
        if not hero_row:
            hero_row = conn.execute(f"{BOOK_SELECT} ORDER BY b.id DESC LIMIT 1").fetchone()

        curator_picks = [
            _hydrate_book(r)
            for r in conn.execute(
                f"{BOOK_SELECT} WHERE b.curator_pick = 1 ORDER BY b.id DESC LIMIT 4"
            ).fetchall()
        ]
        bestsellers = [
            _hydrate_book(r)
            for r in conn.execute(
                f"{BOOK_SELECT} WHERE b.is_bestseller = 1 ORDER BY b.id DESC, b.rating DESC LIMIT 8"
            ).fetchall()
        ]
        new_arrivals = [
            _hydrate_book(r)
            for r in conn.execute(
                f"{BOOK_SELECT} WHERE b.is_new_arrival = 1 OR b.is_preorder = 1 ORDER BY b.id DESC LIMIT 8"
            ).fetchall()
        ]
        categories = [
            dict(r)
            for r in conn.execute(
                """
                SELECT c.*, COUNT(b.id) AS book_count
                FROM categories c
                LEFT JOIN books b ON b.category_id = c.id
                GROUP BY c.id
                ORDER BY c.sort_order ASC, c.id ASC
                """
            ).fetchall()
        ]
        featured_authors = [
            dict(r)
            for r in conn.execute(
                """
                SELECT a.*, COUNT(b.id) AS book_count
                FROM authors a
                LEFT JOIN books b ON b.author_id = a.id
                WHERE a.featured = 1
                GROUP BY a.id
                ORDER BY book_count DESC, a.id ASC
                LIMIT 6
                """
            ).fetchall()
        ]
        publishers = [
            dict(r)
            for r in conn.execute(
                """
                SELECT p.*, COUNT(b.id) AS book_count
                FROM publishers p
                LEFT JOIN books b ON b.publisher_id = p.id
                GROUP BY p.id
                ORDER BY book_count DESC, p.id ASC
                """
            ).fetchall()
        ]
        stats = dict(
            conn.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM books) AS total_books,
                    (SELECT COUNT(*) FROM authors) AS total_authors,
                    (SELECT COUNT(*) FROM publishers) AS total_publishers
                """
            ).fetchone()
        )
    return {
        "hero_book": _hydrate_book(hero_row) if hero_row else None,
        "curator_picks": curator_picks,
        "bestsellers": bestsellers,
        "new_arrivals": new_arrivals,
        "categories": categories,
        "featured_authors": featured_authors,
        "publishers": publishers,
        "stats": stats,
    }


def query_books(
    q: str = "",
    category: str = "",
    author: str = "",
    publisher: str = "",
    language: str = "",
    binding: str = "",
    price_range: str = "",
    in_stock: bool = False,
    shelf: str = "",
    sort: str = "featured",
) -> List[Dict[str, Any]]:
    where: List[str] = []
    params: List[Any] = []

    if q and q.strip():
        like = f"%{q.strip()}%"
        where.append(
            """(
                b.title_en LIKE ? OR b.title_bn LIKE ?
                OR b.subtitle_en LIKE ? OR b.subtitle_bn LIKE ?
                OR b.isbn LIKE ?
                OR a.name_en LIKE ? OR a.name_bn LIKE ?
                OR p.name_en LIKE ? OR p.name_bn LIKE ?
                OR c.name_en LIKE ? OR c.name_bn LIKE ?
            )"""
        )
        params.extend([like] * 11)

    if category:
        where.append("c.slug = ?")
        params.append(category)

    if author:
        where.append("a.slug = ?")
        params.append(author)

    if publisher:
        where.append("p.slug = ?")
        params.append(publisher)

    if language:
        where.append("b.language = ?")
        params.append(language)

    if binding:
        where.append("b.binding = ?")
        params.append(binding)

    if price_range == "under-350":
        where.append("COALESCE(b.price, b.original_price) < 350")
    elif price_range == "350-550":
        where.append("COALESCE(b.price, b.original_price) BETWEEN 350 AND 550")
    elif price_range == "over-550":
        where.append("COALESCE(b.price, b.original_price) > 550")

    if in_stock:
        where.append("b.stock > 0")

    if shelf == "curator":
        where.append("b.curator_pick = 1")
    elif shelf == "bestsellers":
        where.append("b.is_bestseller = 1")
    elif shelf == "new":
        where.append("(b.is_new_arrival = 1 OR b.is_preorder = 1)")
    elif shelf == "preorder":
        where.append("b.is_preorder = 1")

    order_map = {
        "featured": "b.curator_pick DESC, b.is_featured DESC, b.is_bestseller DESC, b.id DESC",
        "price_asc": "COALESCE(b.price, b.original_price) ASC",
        "price_desc": "COALESCE(b.price, b.original_price) DESC",
        "discount": "CASE WHEN b.price IS NOT NULL AND b.original_price > b.price THEN CAST((b.original_price - b.price) AS REAL) / NULLIF(b.original_price, 0) ELSE 0 END DESC",
        "rating": "b.rating DESC, b.review_count DESC",
        "newest": "b.publication_year DESC, b.id DESC",
    }
    order_sql = order_map.get(sort, order_map["featured"])
    where_sql = f"WHERE {' AND '.join(where)}" if where else ""

    with get_conn() as conn:
        rows = conn.execute(f"{BOOK_SELECT} {where_sql} ORDER BY {order_sql}", params).fetchall()
    return [_hydrate_book(r) for r in rows]


def search_quick(q: str) -> Dict[str, List[Dict[str, Any]]]:
    term = (q or "").strip()
    if len(term) < 1:
        return {"books": [], "authors": []}
    like = f"%{term}%"
    with get_conn() as conn:
        book_rows = conn.execute(
            f"""
            {BOOK_SELECT}
            WHERE b.title_en LIKE ? OR b.title_bn LIKE ?
               OR a.name_en LIKE ? OR a.name_bn LIKE ?
               OR b.isbn LIKE ? OR c.name_en LIKE ? OR c.name_bn LIKE ?
            ORDER BY b.is_bestseller DESC, b.rating DESC
            LIMIT 5
            """,
            [like] * 7,
        ).fetchall()
        author_rows = conn.execute(
            """
            SELECT a.*, COUNT(b.id) AS book_count
            FROM authors a
            LEFT JOIN books b ON b.author_id = a.id
            WHERE a.name_en LIKE ? OR a.name_bn LIKE ?
            GROUP BY a.id
            LIMIT 3
            """,
            [like, like],
        ).fetchall()
    return {
        "books": [_hydrate_book(r) for r in book_rows],
        "authors": [dict(r) for r in author_rows],
    }


def get_book_by_slug(slug: str) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute(f"{BOOK_SELECT} WHERE b.slug = ?", (slug,)).fetchone()
        if not row:
            return None
        book = _hydrate_book(row)
        reviews = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM reviews WHERE book_id = ? ORDER BY id DESC", (book["id"],)
            ).fetchall()
        ]
        related = [
            _hydrate_book(r)
            for r in conn.execute(
                f"""
                {BOOK_SELECT}
                WHERE b.id != ? AND (b.category_id = ? OR b.author_id = ?)
                ORDER BY (b.author_id = ?) DESC, b.rating DESC
                LIMIT 4
                """,
                (book["id"], book["category_id"], book["author_id"], book["author_id"]),
            ).fetchall()
        ]
        book["reviews"] = reviews
        book["related_books"] = related
    return book


def get_book_by_id(book_id: int) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute(f"{BOOK_SELECT} WHERE b.id = ?", (book_id,)).fetchone()
    return _hydrate_book(row) if row else None


def get_filter_options() -> Dict[str, List[Dict[str, Any]]]:
    with get_conn() as conn:
        categories = [
            dict(r)
            for r in conn.execute(
                """
                SELECT c.*, COUNT(b.id) AS book_count
                FROM categories c
                LEFT JOIN books b ON b.category_id = c.id
                GROUP BY c.id
                ORDER BY c.sort_order ASC, c.id ASC
                """
            ).fetchall()
        ]
        authors = [
            dict(r)
            for r in conn.execute(
                """
                SELECT a.*, COUNT(b.id) AS book_count
                FROM authors a
                LEFT JOIN books b ON b.author_id = a.id
                GROUP BY a.id
                ORDER BY a.name_en ASC
                """
            ).fetchall()
        ]
        publishers = [
            dict(r)
            for r in conn.execute(
                """
                SELECT p.*, COUNT(b.id) AS book_count
                FROM publishers p
                LEFT JOIN books b ON b.publisher_id = p.id
                GROUP BY p.id
                ORDER BY p.name_en ASC
                """
            ).fetchall()
        ]
    return {"categories": categories, "authors": authors, "publishers": publishers}


def get_author_by_slug(slug: str) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM authors WHERE slug = ?", (slug,)).fetchone()
        if not row:
            return None
        author = dict(row)
        books = [
            _hydrate_book(r)
            for r in conn.execute(
                f"{BOOK_SELECT} WHERE b.author_id = ? ORDER BY b.publication_year DESC",
                (author["id"],),
            ).fetchall()
        ]
        author["books"] = books
    return author


def get_publisher_by_slug(slug: str) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM publishers WHERE slug = ?", (slug,)).fetchone()
        if not row:
            return None
        publisher = dict(row)
        books = [
            _hydrate_book(r)
            for r in conn.execute(
                f"{BOOK_SELECT} WHERE b.publisher_id = ? ORDER BY b.rating DESC",
                (publisher["id"],),
            ).fetchall()
        ]
        publisher["books"] = books
    return publisher


def add_review(book_id: int, reader_name: str, rating: int, comment: str) -> Dict[str, Any]:
    rating_clamped = max(1, min(5, int(rating)))
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO reviews (book_id, reader_name, rating, comment) VALUES (?, ?, ?, ?)",
            (book_id, reader_name.strip()[:80], rating_clamped, comment.strip()[:1000]),
        )
        stats = conn.execute(
            "SELECT AVG(rating) AS avg_rating, COUNT(*) AS cnt FROM reviews WHERE book_id = ?",
            (book_id,),
        ).fetchone()
        conn.execute(
            "UPDATE books SET rating = ?, review_count = ? WHERE id = ?",
            (round(float(stats["avg_rating"]), 1), int(stats["cnt"]), book_id),
        )
        review = dict(conn.execute("SELECT * FROM reviews WHERE id = ?", (cur.lastrowid,)).fetchone())
    return review


def calculate_discount(subtotal: int, promo_code: str) -> Tuple[int, str]:
    code = (promo_code or "").strip().upper()
    if not code or code not in PROMO_CODES:
        return 0, ""
    promo = PROMO_CODES[code]
    if promo["type"] == "percent":
        return int(round(subtotal * promo["value"])), code
    return min(subtotal, int(promo["value"])), code


def create_order(
    customer_name: str,
    phone: str,
    email: str,
    city: str,
    address: str,
    delivery_zone: str,
    payment_method: str,
    payment_ref: str,
    promo_code: str,
    notes: str,
    cart_items: List[Dict[str, Any]],
) -> Dict[str, Any]:
    if not cart_items:
        raise ValueError("Your book bag is empty.")

    zone = delivery_zone if delivery_zone in SHIPPING_RATES else "dhaka"

    with get_conn() as conn:
        resolved_items: List[Dict[str, Any]] = []
        subtotal = 0

        for item in cart_items:
            book_id = int(item.get("id", 0))
            qty = max(1, min(25, int(item.get("qty", 1))))
            row = conn.execute(f"{BOOK_SELECT} WHERE b.id = ?", (book_id,)).fetchone()
            if not row:
                continue
            book = _hydrate_book(row)
            line_price = int(book["price"])
            subtotal += line_price * qty
            resolved_items.append(
                {
                    "book_id": book["id"],
                    "book_slug": book["slug"],
                    "book_title_en": book["title_en"],
                    "book_title_bn": book["title_bn"],
                    "author_name": book["author_name_en"],
                    "cover_palette": book["cover_palette"],
                    "cover_url": book["cover_url"],
                    "unit_price": line_price,
                    "quantity": qty,
                }
            )

        if not resolved_items:
            raise ValueError("No valid books found in your bag.")

        discount_amount, valid_code = calculate_discount(subtotal, promo_code)
        shipping_fee = 0 if subtotal >= FREE_SHIPPING_THRESHOLD else SHIPPING_RATES[zone]
        total = max(0, subtotal - discount_amount + shipping_fee)

        stamp = datetime.now().strftime("%y%m%d")
        order_number = f"AK-{stamp}-{random.randint(1000, 9999)}"

        cur = conn.execute(
            """
            INSERT INTO orders (
                order_number, customer_name, phone, email, city, address,
                delivery_zone, payment_method, payment_ref, promo_code, notes,
                subtotal, shipping_fee, discount_amount, total, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending')
            """,
            (
                order_number,
                customer_name.strip(),
                phone.strip(),
                email.strip(),
                city.strip(),
                address.strip(),
                zone,
                payment_method.strip() or "Cash on Delivery",
                payment_ref.strip(),
                valid_code,
                notes.strip(),
                subtotal,
                shipping_fee,
                discount_amount,
                total,
            ),
        )
        order_id = cur.lastrowid

        for line in resolved_items:
            conn.execute(
                """
                INSERT INTO order_items (
                    order_id, book_id, book_slug, book_title_en, book_title_bn,
                    author_name, cover_palette, cover_url, unit_price, quantity
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    order_id,
                    line["book_id"],
                    line["book_slug"],
                    line["book_title_en"],
                    line["book_title_bn"],
                    line["author_name"],
                    line["cover_palette"],
                    line["cover_url"],
                    line["unit_price"],
                    line["quantity"],
                ),
            )
            conn.execute(
                "UPDATE books SET stock = MAX(0, stock - ?) WHERE id = ?",
                (line["quantity"], line["book_id"]),
            )

    return get_order_by_number(order_number)


def get_order_by_number(order_number: str) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM orders WHERE UPPER(order_number) = UPPER(?)",
            (order_number.strip(),),
        ).fetchone()
        if not row:
            return None
        order = dict(row)
        items = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM order_items WHERE order_id = ? ORDER BY id ASC",
                (order["id"],),
            ).fetchall()
        ]
        order["line_items"] = items
    return order


def track_order(order_number: str, phone: str) -> Optional[Dict[str, Any]]:
    order = get_order_by_number(order_number)
    if not order:
        return None
    norm_input = re.sub(r"\D", "", phone or "")
    norm_saved = re.sub(r"\D", "", order.get("phone") or "")
    if norm_input and norm_saved and norm_input[-6:] == norm_saved[-6:]:
        return order
    return None


# ---------------- Admin Helpers ----------------

def get_admin_stats() -> Dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM books) AS total_books,
                (SELECT COUNT(*) FROM books WHERE stock <= 5) AS low_stock_books,
                (SELECT COUNT(*) FROM orders) AS total_orders,
                (SELECT COUNT(*) FROM orders WHERE status = 'Pending') AS pending_orders,
                (SELECT COALESCE(SUM(total), 0) FROM orders WHERE status != 'Cancelled') AS total_revenue
            """
        ).fetchone()
    return dict(row)


def list_orders(status: str = "") -> List[Dict[str, Any]]:
    with get_conn() as conn:
        if status:
            rows = conn.execute(
                "SELECT * FROM orders WHERE status = ? ORDER BY id DESC", (status,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()

        orders: List[Dict[str, Any]] = []
        for r in rows:
            od = dict(r)
            od["line_items"] = [
                dict(i)
                for i in conn.execute(
                    "SELECT * FROM order_items WHERE order_id = ?", (od["id"],)
                ).fetchall()
            ]
            orders.append(od)
    return orders


def update_order_status(order_id: int, status: str) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))


def save_book(data: Dict[str, Any], book_id: Optional[int] = None) -> int:
    sample_pages = data.get("sample_pages", [])
    sample_json = json.dumps(sample_pages, ensure_ascii=False)

    with get_conn() as conn:
        if book_id:
            conn.execute(
                """
                UPDATE books SET
                    isbn = ?, title_en = ?, title_bn = ?, subtitle_en = ?, subtitle_bn = ?,
                    author_id = ?, publisher_id = ?, category_id = ?, translator = ?,
                    language = ?, binding = ?, pages = ?, publication_year = ?,
                    price = ?, original_price = ?, stock = ?,
                    is_featured = ?, is_bestseller = ?, is_new_arrival = ?,
                    is_preorder = ?, curator_pick = ?,
                    curator_note_en = ?, curator_note_bn = ?,
                    cover_url = ?, cover_palette = ?,
                    synopsis_en = ?, synopsis_bn = ?, sample_pages_json = ?
                WHERE id = ?
                """,
                (
                    data["isbn"],
                    data["title_en"],
                    data["title_bn"],
                    data["subtitle_en"],
                    data["subtitle_bn"],
                    data["author_id"],
                    data["publisher_id"],
                    data["category_id"],
                    data["translator"],
                    data["language"],
                    data["binding"],
                    data["pages"],
                    data["publication_year"],
                    data["price"],
                    data["original_price"],
                    data["stock"],
                    data["is_featured"],
                    data["is_bestseller"],
                    data["is_new_arrival"],
                    data["is_preorder"],
                    data["curator_pick"],
                    data["curator_note_en"],
                    data["curator_note_bn"],
                    data["cover_url"],
                    data["cover_palette"],
                    data["synopsis_en"],
                    data["synopsis_bn"],
                    sample_json,
                    book_id,
                ),
            )
            return book_id

        base_slug = slugify(data["title_en"])
        slug = base_slug
        n = 2
        while conn.execute("SELECT 1 FROM books WHERE slug = ?", (slug,)).fetchone():
            slug = f"{base_slug}-{n}"
            n += 1

        cur = conn.execute(
            """
            INSERT INTO books (
                slug, isbn, title_en, title_bn, subtitle_en, subtitle_bn,
                author_id, publisher_id, category_id, translator,
                language, binding, pages, publication_year,
                price, original_price, stock,
                is_featured, is_bestseller, is_new_arrival,
                is_preorder, curator_pick,
                curator_note_en, curator_note_bn,
                cover_url, cover_palette,
                synopsis_en, synopsis_bn, sample_pages_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                slug,
                data["isbn"],
                data["title_en"],
                data["title_bn"],
                data["subtitle_en"],
                data["subtitle_bn"],
                data["author_id"],
                data["publisher_id"],
                data["category_id"],
                data["translator"],
                data["language"],
                data["binding"],
                data["pages"],
                data["publication_year"],
                data["price"],
                data["original_price"],
                data["stock"],
                data["is_featured"],
                data["is_bestseller"],
                data["is_new_arrival"],
                data["is_preorder"],
                data["curator_pick"],
                data["curator_note_en"],
                data["curator_note_bn"],
                data["cover_url"],
                data["cover_palette"],
                data["synopsis_en"],
                data["synopsis_bn"],
                sample_json,
            ),
        )
        return int(cur.lastrowid)


def delete_book(book_id: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM books WHERE id = ?", (book_id,))


def create_author(name_en: str, name_bn: str, bio_en: str = "", bio_bn: str = "", era_or_tag: str = "") -> int:
    slug = slugify(name_en)
    words = [w[0].upper() for w in name_en.split() if w][:2]
    initials = "".join(words) or "AK"
    with get_conn() as conn:
        existing = conn.execute("SELECT id FROM authors WHERE slug = ?", (slug,)).fetchone()
        if existing:
            return int(existing["id"])
        cur = conn.execute(
            """
            INSERT INTO authors (slug, name_en, name_bn, bio_en, bio_bn, era_or_tag, initials, featured)
            VALUES (?, ?, ?, ?, ?, ?, ?, 0)
            """,
            (slug, name_en.strip(), name_bn.strip() or name_en.strip(), bio_en.strip(), bio_bn.strip(), era_or_tag.strip(), initials),
        )
        return int(cur.lastrowid)


def create_publisher(name_en: str, name_bn: str, location: str = "Dhaka") -> int:
    slug = slugify(name_en)
    with get_conn() as conn:
        existing = conn.execute("SELECT id FROM publishers WHERE slug = ?", (slug,)).fetchone()
        if existing:
            return int(existing["id"])
        cur = conn.execute(
            "INSERT INTO publishers (slug, name_en, name_bn, location) VALUES (?, ?, ?, ?)",
            (slug, name_en.strip(), name_bn.strip() or name_en.strip(), location.strip() or "Dhaka"),
        )
        return int(cur.lastrowid)


def create_category(name_en: str, name_bn: str, description_en: str = "", description_bn: str = "") -> int:
    slug = slugify(name_en)
    with get_conn() as conn:
        existing = conn.execute("SELECT id FROM categories WHERE slug = ?", (slug,)).fetchone()
        if existing:
            return int(existing["id"])
        cur = conn.execute(
            """
            INSERT INTO categories (slug, name_en, name_bn, description_en, description_bn)
            VALUES (?, ?, ?, ?, ?)
            """,
            (slug, name_en.strip(), name_bn.strip() or name_en.strip(), description_en.strip(), description_bn.strip()),
        )
        return int(cur.lastrowid)
