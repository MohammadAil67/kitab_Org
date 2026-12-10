import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, Request
from itsdangerous import BadSignature, SignatureExpired, TimestampSigner

from app.config import (
    ADMIN_LOCKOUT_WINDOW_MINUTES,
    ADMIN_LOGIN_CSRF_COOKIE,
    ADMIN_MAX_FAILED_ATTEMPTS,
    ADMIN_MIN_PASSWORD_LENGTH,
    ADMIN_SESSION_COOKIE,
    ADMIN_SESSION_IDLE_MINUTES,
    ADMIN_SESSION_MAX_HOURS,
    SECRET_KEY,
)
from app.database import get_conn

SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32

_login_csrf_signer = TimestampSigner(SECRET_KEY, salt="ak-login-csrf")
# Static dummy hash used to equalize timing when a login email does not exist
_DUMMY_SCRYPT_HASH = (
    "scrypt$16384$8$1$00112233445566778899aabbccddeeff$"
    "0000000000000000000000000000000000000000000000000000000000000000"
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _fmt_dt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _parse_dt(raw: str) -> datetime:
    return datetime.strptime(raw, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").strip()
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    if request.client and request.client.host:
        return str(request.client.host)[:64]
    return "unknown"


def is_https_request(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", "").lower()
    return request.url.scheme == "https" or proto == "https"


# ---------------- Password Hashing & Strength ----------------


def validate_password_strength(password: str) -> Optional[str]:
    if not password or len(password) < ADMIN_MIN_PASSWORD_LENGTH:
        return f"Password must be at least {ADMIN_MIN_PASSWORD_LENGTH} characters long."
    if not re.search(r"[A-Z]", password):
        return "Password must include at least one uppercase letter."
    if not re.search(r"[a-z]", password):
        return "Password must include at least one lowercase letter."
    if not re.search(r"[0-9!@#$%^&*()_+\-=\[\]{};':\",.<>/?\\|`~]", password):
        return "Password must include at least one number or symbol."
    return None


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, n_s, r_s, p_s, salt_hex, dk_hex = stored_hash.split("$")
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(dk_hex)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


# ---------------- Admin Accounts ----------------


def has_any_admin() -> bool:
    with get_conn() as conn:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM admin_users WHERE is_active = 1").fetchone()
    return bool(row and row["cnt"] > 0)


def create_admin_user(email: str, full_name: str, password: str, role: str = "owner") -> int:
    clean_email = (email or "").strip().lower()
    if not clean_email or "@" not in clean_email:
        raise ValueError("Please provide a valid email address.")
    err = validate_password_strength(password)
    if err:
        raise ValueError(err)
    pw_hash = hash_password(password)
    with get_conn() as conn:
        existing = conn.execute(
            "SELECT id FROM admin_users WHERE LOWER(email) = ?", (clean_email,)
        ).fetchone()
        if existing:
            raise ValueError(f"An admin account with email '{clean_email}' already exists.")
        cur = conn.execute(
            """
            INSERT INTO admin_users (email, full_name, role, password_hash, is_active)
            VALUES (?, ?, ?, ?, 1)
            """,
            (clean_email, (full_name or "Curator").strip()[:80], role, pw_hash),
        )
        return int(cur.lastrowid)


def update_admin_password(user_id: int, new_password: str, keep_session_id: Optional[int] = None) -> None:
    err = validate_password_strength(new_password)
    if err:
        raise ValueError(err)
    pw_hash = hash_password(new_password)
    with get_conn() as conn:
        conn.execute("UPDATE admin_users SET password_hash = ? WHERE id = ?", (pw_hash, user_id))
        if keep_session_id is not None:
            conn.execute(
                "UPDATE admin_sessions SET revoked = 1 WHERE user_id = ? AND id != ?",
                (user_id, keep_session_id),
            )
        else:
            conn.execute("UPDATE admin_sessions SET revoked = 1 WHERE user_id = ?", (user_id,))


def get_admin_user_by_email(email: str) -> Optional[Dict[str, Any]]:
    clean_email = (email or "").strip().lower()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM admin_users WHERE LOWER(email) = ?", (clean_email,)
        ).fetchone()
    return dict(row) if row else None


def get_admin_user_by_id(user_id: int) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM admin_users WHERE id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def list_admin_users() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, email, full_name, role, is_active, created_at FROM admin_users ORDER BY id ASC"
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------- Brute-Force Lockout ----------------


def check_login_lockout(email: str, ip_address: str) -> Tuple[bool, int]:
    clean_email = (email or "").strip().lower()
    cutoff = _fmt_dt(_utc_now() - timedelta(minutes=ADMIN_LOCKOUT_WINDOW_MINUTES))
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT attempted_at
            FROM admin_login_attempts
            WHERE succeeded = 0
              AND attempted_at >= ?
              AND (ip_address = ? OR (LOWER(email) = ? AND ? != ''))
            ORDER BY attempted_at ASC
            """,
            (cutoff, ip_address, clean_email, clean_email),
        ).fetchall()
    if len(rows) >= ADMIN_MAX_FAILED_ATTEMPTS:
        oldest = _parse_dt(rows[0]["attempted_at"])
        unlock_at = oldest + timedelta(minutes=ADMIN_LOCKOUT_WINDOW_MINUTES)
        remaining = max(1, int((unlock_at - _utc_now()).total_seconds() // 60) + 1)
        return True, remaining
    return False, 0


def record_login_attempt(email: str, ip_address: str, succeeded: bool) -> None:
    clean_email = (email or "").strip().lower()[:120]
    now_str = _fmt_dt(_utc_now())
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO admin_login_attempts (email, ip_address, succeeded, attempted_at)
            VALUES (?, ?, ?, ?)
            """,
            (clean_email, ip_address, 1 if succeeded else 0, now_str),
        )
        if succeeded:
            # Clear prior failed attempts for this email+IP pair after valid authentication
            conn.execute(
                "DELETE FROM admin_login_attempts WHERE succeeded = 0 AND LOWER(email) = ? AND ip_address = ?",
                (clean_email, ip_address),
            )


def clear_login_lockouts(email: str = "") -> int:
    with get_conn() as conn:
        if email.strip():
            cur = conn.execute(
                "DELETE FROM admin_login_attempts WHERE succeeded = 0 AND LOWER(email) = ?",
                (email.strip().lower(),),
            )
        else:
            cur = conn.execute("DELETE FROM admin_login_attempts WHERE succeeded = 0")
        return cur.rowcount


def authenticate_admin(email: str, password: str, ip_address: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    locked, mins = check_login_lockout(email, ip_address)
    if locked:
        log_audit(None, email.strip().lower(), "login_locked", f"Lockout ({mins}m remaining)", ip_address)
        return None, f"Too many failed sign-in attempts. Please wait {mins} minute(s) before trying again."

    user = get_admin_user_by_email(email)
    if not user or not user.get("is_active"):
        # Equalize response timing with a dummy scrypt computation
        verify_password(password or "", _DUMMY_SCRYPT_HASH)
        record_login_attempt(email, ip_address, succeeded=False)
        log_audit(None, email.strip().lower(), "login_failed", "Invalid credentials", ip_address)
        return None, "Invalid email or password."

    if not verify_password(password or "", user["password_hash"]):
        record_login_attempt(email, ip_address, succeeded=False)
        log_audit(user["id"], user["email"], "login_failed", "Wrong password", ip_address)
        return None, "Invalid email or password."

    record_login_attempt(user["email"], ip_address, succeeded=True)
    log_audit(user["id"], user["email"], "login_success", "Signed in", ip_address)
    return user, None


# ---------------- Pre-Login CSRF ----------------


def create_login_csrf_token() -> Tuple[str, str]:
    nonce = secrets.token_urlsafe(24)
    signed = _login_csrf_signer.sign(nonce).decode("utf-8")
    return nonce, signed


def verify_login_csrf(request: Request, submitted_token: str) -> bool:
    cookie_val = request.cookies.get(ADMIN_LOGIN_CSRF_COOKIE, "")
    if not cookie_val or not submitted_token:
        return False
    try:
        unsigned = _login_csrf_signer.unsign(cookie_val, max_age=1800).decode("utf-8")
        return hmac.compare_digest(unsigned, submitted_token)
    except (BadSignature, SignatureExpired):
        return False


# ---------------- Revocable Server-Side Sessions ----------------


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_session(user_id: int, ip_address: str, user_agent: str) -> Tuple[str, str]:
    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_token(raw_token)
    csrf_token = secrets.token_urlsafe(32)
    now = _utc_now()
    expires = now + timedelta(hours=ADMIN_SESSION_MAX_HOURS)
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO admin_sessions (
                user_id, token_hash, csrf_token, ip_address, user_agent,
                created_at, last_seen_at, expires_at, revoked
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
            """,
            (
                user_id,
                token_hash,
                csrf_token,
                ip_address[:64],
                (user_agent or "")[:200],
                _fmt_dt(now),
                _fmt_dt(now),
                _fmt_dt(expires),
            ),
        )
    return raw_token, csrf_token


def get_active_session(request: Request) -> Optional[Dict[str, Any]]:
    raw_token = request.cookies.get(ADMIN_SESSION_COOKIE)
    if not raw_token:
        return None
    token_hash = _hash_token(raw_token)
    now = _utc_now()
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT
                s.id AS session_id,
                s.user_id,
                s.csrf_token,
                s.ip_address,
                s.user_agent,
                s.created_at,
                s.last_seen_at,
                s.expires_at,
                s.revoked,
                u.email,
                u.full_name,
                u.role,
                u.is_active
            FROM admin_sessions s
            JOIN admin_users u ON u.id = s.user_id
            WHERE s.token_hash = ?
            """,
            (token_hash,),
        ).fetchone()
        if not row:
            return None
        sess = dict(row)
        if sess["revoked"] or not sess["is_active"]:
            return None

        expires_at = _parse_dt(sess["expires_at"])
        last_seen_at = _parse_dt(sess["last_seen_at"])
        idle_limit = timedelta(minutes=ADMIN_SESSION_IDLE_MINUTES)

        if now >= expires_at or (now - last_seen_at) > idle_limit:
            conn.execute("UPDATE admin_sessions SET revoked = 1 WHERE id = ?", (sess["session_id"],))
            return None

        conn.execute(
            "UPDATE admin_sessions SET last_seen_at = ? WHERE id = ?",
            (_fmt_dt(now), sess["session_id"]),
        )
    return sess


def verify_session_csrf(session: Dict[str, Any], submitted_token: str) -> None:
    expected = session.get("csrf_token") or ""
    if not submitted_token or not expected or not hmac.compare_digest(expected, submitted_token):
        raise HTTPException(status_code=403, detail="Invalid or missing CSRF token.")


def revoke_session_by_id(session_id: int, user_id: int) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE admin_sessions SET revoked = 1 WHERE id = ? AND user_id = ?",
            (session_id, user_id),
        )


def revoke_all_user_sessions(user_id: int) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE admin_sessions SET revoked = 1 WHERE user_id = ?", (user_id,))


def list_active_sessions(user_id: int) -> List[Dict[str, Any]]:
    now_str = _fmt_dt(_utc_now())
    idle_cutoff = _fmt_dt(_utc_now() - timedelta(minutes=ADMIN_SESSION_IDLE_MINUTES))
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, ip_address, user_agent, created_at, last_seen_at, expires_at
            FROM admin_sessions
            WHERE user_id = ? AND revoked = 0 AND expires_at > ? AND last_seen_at >= ?
            ORDER BY last_seen_at DESC
            """,
            (user_id, now_str, idle_cutoff),
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------- Audit Log ----------------


def log_audit(
    user_id: Optional[int],
    actor_email: str,
    action: str,
    target: str = "",
    ip_address: str = "",
) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO admin_audit_log (user_id, actor_email, action, target, ip_address, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, (actor_email or "")[:120], action[:64], target[:200], ip_address[:64], _fmt_dt(_utc_now())),
        )


def list_audit_logs(limit: int = 40) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, user_id, actor_email, action, target, ip_address, created_at
            FROM admin_audit_log
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]
