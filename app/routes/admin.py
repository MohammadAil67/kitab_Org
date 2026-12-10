import secrets
import shutil
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse

from app.admin_auth import (
    authenticate_admin,
    create_login_csrf_token,
    create_session,
    get_active_session,
    get_admin_user_by_id,
    get_client_ip,
    has_any_admin,
    is_https_request,
    list_active_sessions,
    list_audit_logs,
    log_audit,
    revoke_all_user_sessions,
    revoke_session_by_id,
    update_admin_password,
    verify_login_csrf,
    verify_password,
    verify_session_csrf,
)
from app.config import (
    ADMIN_LOGIN_CSRF_COOKIE,
    ADMIN_MIN_PASSWORD_LENGTH,
    ADMIN_PATH,
    ADMIN_SESSION_COOKIE,
    ADMIN_SESSION_IDLE_MINUTES,
    ADMIN_SESSION_MAX_HOURS,
    COVER_PALETTES,
    ORDER_STATUSES,
    UPLOAD_DIR,
)
from app.database import (
    create_author,
    create_category,
    create_publisher,
    delete_book,
    get_admin_stats,
    get_book_by_id,
    get_filter_options,
    list_orders,
    query_books,
    save_book,
    update_order_status,
)
from app.templating import templates

router = APIRouter(prefix=ADMIN_PATH)
ALLOWED_IMG_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


def _render_admin(
    request: Request,
    template_name: str,
    context: Dict[str, Any],
    session: Optional[Dict[str, Any]] = None,
    status_code: int = 200,
):
    merged = {
        "request": request,
        "admin_path": ADMIN_PATH,
        "admin_session": session,
        "csrf_token": session["csrf_token"] if session else "",
        **context,
    }
    return templates.TemplateResponse(request, template_name, merged, status_code=status_code)


def _redirect_to_login() -> RedirectResponse:
    resp = RedirectResponse(url=f"{ADMIN_PATH}/login", status_code=303)
    resp.delete_cookie(ADMIN_SESSION_COOKIE, path=ADMIN_PATH)
    return resp


def _save_upload(cover_file: Optional[UploadFile], fallback_url: str = "") -> str:
    if not cover_file or not cover_file.filename:
        return fallback_url
    ext = Path(cover_file.filename).suffix.lower()
    if ext not in ALLOWED_IMG_EXTS:
        return fallback_url
    filename = f"cover_{secrets.token_hex(8)}{ext}"
    dest = UPLOAD_DIR / filename
    with dest.open("wb") as out:
        shutil.copyfileobj(cover_file.file, out)
    return f"/static/uploads/{filename}"


def _parse_optional_sale_price(raw: Optional[str]) -> Optional[int]:
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    try:
        val = int(cleaned)
    except ValueError:
        return None
    return val if val > 0 else None


def _parse_sample_excerpt(raw: str):
    text = (raw or "").strip()
    if not text:
        return []
    chunks = [c.strip() for c in text.split("---") if c.strip()]
    pages = []
    for idx, chunk in enumerate(chunks, start=1):
        pages.append(
            {
                "heading_en": f"Excerpt — Page {idx}",
                "heading_bn": f"নির্বাচিত অংশ — পৃষ্ঠা {idx}",
                "text": chunk,
            }
        )
    return pages


# ---------------- Authentication Routes ----------------


@router.get("/login")
def admin_login_page(request: Request):
    if get_active_session(request):
        return RedirectResponse(url=ADMIN_PATH, status_code=303)
    nonce, signed_cookie = create_login_csrf_token()
    resp = _render_admin(
        request,
        "admin/login.html",
        {
            "error": "",
            "email_value": "",
            "login_csrf": nonce,
            "has_admin": has_any_admin(),
        },
    )
    resp.set_cookie(
        ADMIN_LOGIN_CSRF_COOKIE,
        signed_cookie,
        httponly=True,
        samesite="strict",
        secure=is_https_request(request),
        path=ADMIN_PATH,
        max_age=1800,
    )
    return resp


@router.post("/login")
def admin_login_submit(
    request: Request,
    email: str = Form(""),
    password: str = Form(""),
    csrf_token: str = Form(""),
):
    ip = get_client_ip(request)
    if not verify_login_csrf(request, csrf_token):
        nonce, signed_cookie = create_login_csrf_token()
        resp = _render_admin(
            request,
            "admin/login.html",
            {
                "error": "Your login form expired or failed security verification. Please try again.",
                "email_value": email.strip(),
                "login_csrf": nonce,
                "has_admin": has_any_admin(),
            },
            status_code=403,
        )
        resp.set_cookie(
            ADMIN_LOGIN_CSRF_COOKIE,
            signed_cookie,
            httponly=True,
            samesite="strict",
            secure=is_https_request(request),
            path=ADMIN_PATH,
            max_age=1800,
        )
        return resp

    user, err = authenticate_admin(email, password, ip)
    if not user:
        nonce, signed_cookie = create_login_csrf_token()
        status = 429 if err and "Too many" in err else 401
        resp = _render_admin(
            request,
            "admin/login.html",
            {
                "error": err or "Invalid email or password.",
                "email_value": email.strip(),
                "login_csrf": nonce,
                "has_admin": has_any_admin(),
            },
            status_code=status,
        )
        resp.set_cookie(
            ADMIN_LOGIN_CSRF_COOKIE,
            signed_cookie,
            httponly=True,
            samesite="strict",
            secure=is_https_request(request),
            path=ADMIN_PATH,
            max_age=1800,
        )
        return resp

    raw_token, _csrf = create_session(
        user_id=user["id"],
        ip_address=ip,
        user_agent=request.headers.get("user-agent", ""),
    )
    resp = RedirectResponse(url=ADMIN_PATH, status_code=303)
    resp.delete_cookie(ADMIN_LOGIN_CSRF_COOKIE, path=ADMIN_PATH)
    resp.set_cookie(
        ADMIN_SESSION_COOKIE,
        raw_token,
        httponly=True,
        samesite="strict",
        secure=is_https_request(request),
        path=ADMIN_PATH,
        max_age=ADMIN_SESSION_MAX_HOURS * 3600,
    )
    return resp


@router.post("/logout")
def admin_logout(request: Request, csrf_token: str = Form("")):
    session = get_active_session(request)
    if not session:
        return _redirect_to_login()
    verify_session_csrf(session, csrf_token)
    revoke_session_by_id(session["session_id"], session["user_id"])
    log_audit(session["user_id"], session["email"], "logout", "Signed out", get_client_ip(request))
    return _redirect_to_login()


# ---------------- Dashboard & Catalog CRUD ----------------


@router.get("")
@router.get("/")
def admin_dashboard(request: Request, tab: str = "books", msg: str = ""):
    session = get_active_session(request)
    if not session:
        return _redirect_to_login()
    stats = get_admin_stats()
    books = query_books(sort="newest")
    orders = list_orders()
    return _render_admin(
        request,
        "admin/dashboard.html",
        {
            "stats": stats,
            "books": books,
            "orders": orders,
            "order_statuses": ORDER_STATUSES,
            "active_tab": tab,
            "active_nav": "dashboard",
            "msg": msg,
        },
        session=session,
    )


@router.get("/books/new")
def new_book_form(request: Request):
    session = get_active_session(request)
    if not session:
        return _redirect_to_login()
    return _render_admin(
        request,
        "admin/book_form.html",
        {
            "book": None,
            "filters": get_filter_options(),
            "palettes": COVER_PALETTES,
            "sample_text": "",
            "active_nav": "new_book",
        },
        session=session,
    )


@router.post("/books/new")
def create_book_submit(
    request: Request,
    csrf_token: str = Form(""),
    title_en: str = Form(...),
    title_bn: str = Form(...),
    author_id: int = Form(...),
    category_id: int = Form(...),
    publisher_id: int = Form(...),
    price: Optional[str] = Form(None),
    original_price: int = Form(...),
    stock: int = Form(20),
    pages: int = Form(220),
    language: str = Form("Bangla"),
    binding: str = Form("Hardcover"),
    isbn: str = Form(""),
    publication_year: int = Form(2026),
    cover_palette: str = Form("oxblood"),
    synopsis_en: str = Form(""),
    synopsis_bn: str = Form(""),
    sample_excerpt: str = Form(""),
    curator_pick: Optional[str] = Form(None),
    is_bestseller: Optional[str] = Form(None),
    is_new_arrival: Optional[str] = Form(None),
    is_preorder: Optional[str] = Form(None),
    is_featured: Optional[str] = Form(None),
    cover_file: Optional[UploadFile] = File(None),
):
    session = get_active_session(request)
    if not session:
        return _redirect_to_login()
    verify_session_csrf(session, csrf_token)

    cover_url = _save_upload(cover_file, "")
    sale_price = _parse_optional_sale_price(price)
    book_id = save_book(
        {
            "isbn": isbn.strip(),
            "title_en": title_en.strip(),
            "title_bn": title_bn.strip(),
            "subtitle_en": "",
            "subtitle_bn": "",
            "author_id": author_id,
            "publisher_id": publisher_id,
            "category_id": category_id,
            "translator": "",
            "language": language,
            "binding": binding,
            "pages": pages,
            "publication_year": publication_year,
            "price": sale_price,
            "original_price": max(sale_price, original_price) if sale_price is not None else original_price,
            "stock": stock,
            "is_featured": 1 if is_featured else 0,
            "is_bestseller": 1 if is_bestseller else 0,
            "is_new_arrival": 1 if is_new_arrival else 0,
            "is_preorder": 1 if is_preorder else 0,
            "curator_pick": 1 if curator_pick else 0,
            "curator_note_en": "",
            "curator_note_bn": "",
            "cover_url": cover_url,
            "cover_palette": cover_palette if cover_palette in COVER_PALETTES else "oxblood",
            "synopsis_en": synopsis_en.strip(),
            "synopsis_bn": synopsis_bn.strip(),
            "sample_pages": _parse_sample_excerpt(sample_excerpt),
        }
    )
    log_audit(
        session["user_id"],
        session["email"],
        "book_created",
        f"#{book_id} {title_en.strip()}",
        get_client_ip(request),
    )
    return RedirectResponse(url=f"{ADMIN_PATH}?msg=Book+published+to+the+library.", status_code=303)


@router.get("/books/{book_id}/edit")
def edit_book_form(request: Request, book_id: int):
    session = get_active_session(request)
    if not session:
        return _redirect_to_login()
    book = get_book_by_id(book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    sample_text = "\n---\n".join(p.get("text", "") for p in book.get("sample_pages", []))
    return _render_admin(
        request,
        "admin/book_form.html",
        {
            "book": book,
            "filters": get_filter_options(),
            "palettes": COVER_PALETTES,
            "sample_text": sample_text,
            "active_nav": "dashboard",
        },
        session=session,
    )


@router.post("/books/{book_id}/edit")
def edit_book_submit(
    request: Request,
    book_id: int,
    csrf_token: str = Form(""),
    title_en: str = Form(...),
    title_bn: str = Form(...),
    author_id: int = Form(...),
    category_id: int = Form(...),
    publisher_id: int = Form(...),
    price: Optional[str] = Form(None),
    original_price: int = Form(...),
    stock: int = Form(20),
    pages: int = Form(220),
    language: str = Form("Bangla"),
    binding: str = Form("Hardcover"),
    isbn: str = Form(""),
    publication_year: int = Form(2026),
    cover_palette: str = Form("oxblood"),
    existing_cover_url: str = Form(""),
    synopsis_en: str = Form(""),
    synopsis_bn: str = Form(""),
    sample_excerpt: str = Form(""),
    curator_pick: Optional[str] = Form(None),
    is_bestseller: Optional[str] = Form(None),
    is_new_arrival: Optional[str] = Form(None),
    is_preorder: Optional[str] = Form(None),
    is_featured: Optional[str] = Form(None),
    cover_file: Optional[UploadFile] = File(None),
):
    session = get_active_session(request)
    if not session:
        return _redirect_to_login()
    verify_session_csrf(session, csrf_token)

    existing = get_book_by_id(book_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Book not found")

    cover_url = _save_upload(cover_file, existing_cover_url)
    sale_price = _parse_optional_sale_price(price)
    save_book(
        {
            "isbn": isbn.strip(),
            "title_en": title_en.strip(),
            "title_bn": title_bn.strip(),
            "subtitle_en": existing.get("subtitle_en", ""),
            "subtitle_bn": existing.get("subtitle_bn", ""),
            "author_id": author_id,
            "publisher_id": publisher_id,
            "category_id": category_id,
            "translator": existing.get("translator", ""),
            "language": language,
            "binding": binding,
            "pages": pages,
            "publication_year": publication_year,
            "price": sale_price,
            "original_price": max(sale_price, original_price) if sale_price is not None else original_price,
            "stock": stock,
            "is_featured": 1 if is_featured else 0,
            "is_bestseller": 1 if is_bestseller else 0,
            "is_new_arrival": 1 if is_new_arrival else 0,
            "is_preorder": 1 if is_preorder else 0,
            "curator_pick": 1 if curator_pick else 0,
            "curator_note_en": existing.get("curator_note_en", ""),
            "curator_note_bn": existing.get("curator_note_bn", ""),
            "cover_url": cover_url,
            "cover_palette": cover_palette if cover_palette in COVER_PALETTES else "oxblood",
            "synopsis_en": synopsis_en.strip(),
            "synopsis_bn": synopsis_bn.strip(),
            "sample_pages": _parse_sample_excerpt(sample_excerpt),
        },
        book_id=book_id,
    )
    log_audit(
        session["user_id"],
        session["email"],
        "book_updated",
        f"#{book_id} {title_en.strip()}",
        get_client_ip(request),
    )
    return RedirectResponse(url=f"{ADMIN_PATH}?msg=Book+details+updated.", status_code=303)


@router.post("/books/{book_id}/delete")
def delete_book_submit(request: Request, book_id: int, csrf_token: str = Form("")):
    session = get_active_session(request)
    if not session:
        return _redirect_to_login()
    verify_session_csrf(session, csrf_token)
    book = get_book_by_id(book_id)
    delete_book(book_id)
    log_audit(
        session["user_id"],
        session["email"],
        "book_deleted",
        f"#{book_id} {book['title_en'] if book else ''}".strip(),
        get_client_ip(request),
    )
    return RedirectResponse(url=f"{ADMIN_PATH}?msg=Book+removed+from+catalog.", status_code=303)


@router.post("/orders/{order_id}/status")
def update_order_status_submit(
    request: Request,
    order_id: int,
    status: str = Form(...),
    csrf_token: str = Form(""),
):
    session = get_active_session(request)
    if not session:
        return _redirect_to_login()
    verify_session_csrf(session, csrf_token)
    if status in ORDER_STATUSES:
        update_order_status(order_id, status)
        log_audit(
            session["user_id"],
            session["email"],
            "order_status_updated",
            f"Order #{order_id} -> {status}",
            get_client_ip(request),
        )
    return RedirectResponse(url=f"{ADMIN_PATH}?tab=orders&msg=Order+status+updated.", status_code=303)


@router.post("/authors/new")
def quick_add_author(
    request: Request,
    csrf_token: str = Form(""),
    name_en: str = Form(...),
    name_bn: str = Form(...),
    era_or_tag: str = Form(""),
    bio_en: str = Form(""),
):
    session = get_active_session(request)
    if not session:
        return _redirect_to_login()
    verify_session_csrf(session, csrf_token)
    create_author(name_en, name_bn, bio_en=bio_en, era_or_tag=era_or_tag)
    log_audit(session["user_id"], session["email"], "author_created", name_en.strip(), get_client_ip(request))
    return RedirectResponse(url=f"{ADMIN_PATH}?tab=entities", status_code=303)


@router.post("/publishers/new")
def quick_add_publisher(
    request: Request,
    csrf_token: str = Form(""),
    name_en: str = Form(...),
    name_bn: str = Form(...),
    location: str = Form("Dhaka"),
):
    session = get_active_session(request)
    if not session:
        return _redirect_to_login()
    verify_session_csrf(session, csrf_token)
    create_publisher(name_en, name_bn, location=location)
    log_audit(session["user_id"], session["email"], "publisher_created", name_en.strip(), get_client_ip(request))
    return RedirectResponse(url=f"{ADMIN_PATH}?tab=entities", status_code=303)


@router.post("/categories/new")
def quick_add_category(
    request: Request,
    csrf_token: str = Form(""),
    name_en: str = Form(...),
    name_bn: str = Form(...),
    description_en: str = Form(""),
):
    session = get_active_session(request)
    if not session:
        return _redirect_to_login()
    verify_session_csrf(session, csrf_token)
    create_category(name_en, name_bn, description_en=description_en)
    log_audit(session["user_id"], session["email"], "category_created", name_en.strip(), get_client_ip(request))
    return RedirectResponse(url=f"{ADMIN_PATH}?tab=entities", status_code=303)


# ---------------- Security, Active Sessions & Audit Log ----------------


@router.get("/security")
def admin_security_page(request: Request, msg: str = "", err: str = ""):
    session = get_active_session(request)
    if not session:
        return _redirect_to_login()
    return _render_admin(
        request,
        "admin/security.html",
        {
            "sessions": list_active_sessions(session["user_id"]),
            "audit_logs": list_audit_logs(40),
            "idle_minutes": ADMIN_SESSION_IDLE_MINUTES,
            "max_hours": ADMIN_SESSION_MAX_HOURS,
            "min_pw_len": ADMIN_MIN_PASSWORD_LENGTH,
            "msg": msg,
            "err": err,
            "active_nav": "security",
        },
        session=session,
    )


@router.post("/security/password")
def change_admin_password_submit(
    request: Request,
    csrf_token: str = Form(""),
    current_password: str = Form(...),
    new_password: str = Form(...),
    confirm_password: str = Form(...),
):
    session = get_active_session(request)
    if not session:
        return _redirect_to_login()
    verify_session_csrf(session, csrf_token)

    user = get_admin_user_by_id(session["user_id"])
    if not user or not verify_password(current_password, user["password_hash"]):
        return _render_admin(
            request,
            "admin/security.html",
            {
                "sessions": list_active_sessions(session["user_id"]),
                "audit_logs": list_audit_logs(40),
                "idle_minutes": ADMIN_SESSION_IDLE_MINUTES,
                "max_hours": ADMIN_SESSION_MAX_HOURS,
                "min_pw_len": ADMIN_MIN_PASSWORD_LENGTH,
                "msg": "",
                "err": "Current password is incorrect.",
                "active_nav": "security",
            },
            session=session,
            status_code=400,
        )

    if new_password != confirm_password:
        return _render_admin(
            request,
            "admin/security.html",
            {
                "sessions": list_active_sessions(session["user_id"]),
                "audit_logs": list_audit_logs(40),
                "idle_minutes": ADMIN_SESSION_IDLE_MINUTES,
                "max_hours": ADMIN_SESSION_MAX_HOURS,
                "min_pw_len": ADMIN_MIN_PASSWORD_LENGTH,
                "msg": "",
                "err": "New password and confirmation do not match.",
                "active_nav": "security",
            },
            session=session,
            status_code=400,
        )

    try:
        update_admin_password(session["user_id"], new_password, keep_session_id=session["session_id"])
    except ValueError as exc:
        return _render_admin(
            request,
            "admin/security.html",
            {
                "sessions": list_active_sessions(session["user_id"]),
                "audit_logs": list_audit_logs(40),
                "idle_minutes": ADMIN_SESSION_IDLE_MINUTES,
                "max_hours": ADMIN_SESSION_MAX_HOURS,
                "min_pw_len": ADMIN_MIN_PASSWORD_LENGTH,
                "msg": "",
                "err": str(exc),
                "active_nav": "security",
            },
            session=session,
            status_code=400,
        )

    log_audit(
        session["user_id"],
        session["email"],
        "password_changed",
        "Password rotated; other sessions revoked",
        get_client_ip(request),
    )
    return RedirectResponse(url=f"{ADMIN_PATH}/security?msg=Password+updated+and+other+sessions+signed+out.", status_code=303)


@router.post("/security/sessions/{session_id}/revoke")
def revoke_single_session(request: Request, session_id: int, csrf_token: str = Form("")):
    session = get_active_session(request)
    if not session:
        return _redirect_to_login()
    verify_session_csrf(session, csrf_token)
    revoke_session_by_id(session_id, session["user_id"])
    log_audit(session["user_id"], session["email"], "session_revoked", f"Session #{session_id}", get_client_ip(request))
    if session_id == session["session_id"]:
        return _redirect_to_login()
    return RedirectResponse(url=f"{ADMIN_PATH}/security?msg=Session+revoked.", status_code=303)


@router.post("/security/sessions/revoke-all")
def revoke_all_sessions(request: Request, csrf_token: str = Form("")):
    session = get_active_session(request)
    if not session:
        return _redirect_to_login()
    verify_session_csrf(session, csrf_token)
    revoke_all_user_sessions(session["user_id"])
    log_audit(session["user_id"], session["email"], "revoke_all_sessions", "All devices signed out", get_client_ip(request))
    return _redirect_to_login()
