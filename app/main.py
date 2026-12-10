import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles

from app.admin_auth import create_admin_user, get_admin_user_by_email
from app.config import ADMIN_PATH, STATIC_DIR
from app.demo_reset import seed_demo_orders_if_empty
from app.routes import admin, orders, storefront
from app.seed import seed_database


def _bootstrap_env_admin() -> None:
    """Optionally bootstrap an admin account from env vars for headless cloud deploys (e.g., Render)."""
    email = (os.getenv("DEMO_ADMIN_EMAIL") or "").strip().lower()
    password = os.getenv("DEMO_ADMIN_PASSWORD") or ""
    name = (os.getenv("DEMO_ADMIN_NAME") or "Curator").strip()
    if not email or not password:
        return
    if get_admin_user_by_email(email):
        return
    try:
        create_admin_user(email=email, full_name=name, password=password, role="owner")
    except ValueError:
        pass


@asynccontextmanager
async def lifespan(_app: FastAPI):
    seed_database()
    if os.getenv("DEMO_SEED_ORDERS", "").strip() in ("1", "true", "yes"):
        seed_demo_orders_if_empty()
    _bootstrap_env_admin()
    yield


app = FastAPI(
    title="Ahle Kitab · আহলে কিতাব",
    description="Warm Literary Bangla & English Online Bookstore",
    lifespan=lifespan,
)


@app.middleware("http")
async def admin_security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path == ADMIN_PATH or path.startswith(f"{ADMIN_PATH}/"):
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
        response.headers["Pragma"] = "no-cache"
    return response


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

app.include_router(storefront.router)
app.include_router(orders.router)
app.include_router(admin.router)


@app.get("/healthz")
def healthz():
    return {"status": "ok"}
