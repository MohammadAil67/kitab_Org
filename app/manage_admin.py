"""CLI helper for managing Dishari · দিশারী admin accounts safely from the terminal.

Examples:
    .\\.venv\\Scripts\\python -m app.manage_admin create-owner
    .\\.venv\\Scripts\\python -m app.manage_admin reset-password --email admin@ahlekitab.com
    .\\.venv\\Scripts\\python -m app.manage_admin list
    .\\.venv\\Scripts\\python -m app.manage_admin unlock
"""

import argparse
import getpass
import sys

from app.admin_auth import (
    clear_login_lockouts,
    create_admin_user,
    get_admin_user_by_email,
    list_admin_users,
    update_admin_password,
    validate_password_strength,
)
from app.config import ADMIN_PATH
from app.database import init_db


def _prompt_strong_password() -> str:
    while True:
        pw = getpass.getpass("Password (min 12 chars, upper + lower + number/symbol): ")
        err = validate_password_strength(pw)
        if err:
            print(f"  ✗ {err}")
            continue
        confirm = getpass.getpass("Confirm password: ")
        if pw != confirm:
            print("  ✗ Passwords do not match. Try again.")
            continue
        return pw


def cmd_create_owner(args: argparse.Namespace) -> None:
    email = args.email or input("Admin email: ").strip()
    name = args.name or input("Full name [Curator]: ").strip() or "Curator"
    password = args.password if args.password is not None else _prompt_strong_password()
    try:
        user_id = create_admin_user(email=email, full_name=name, password=password, role=args.role)
    except ValueError as exc:
        print(f"Error: {exc}")
        sys.exit(1)
    print(f"\n  ✓ Created {args.role} account #{user_id} ({email.lower()})")
    print(f"  ✓ Sign in at: http://127.0.0.1:8000{ADMIN_PATH}/login\n")


def cmd_reset_password(args: argparse.Namespace) -> None:
    email = args.email or input("Admin email to reset: ").strip()
    user = get_admin_user_by_email(email)
    if not user:
        print(f"Error: No admin account found for '{email}'.")
        sys.exit(1)
    password = args.password if args.password is not None else _prompt_strong_password()
    try:
        update_admin_password(user["id"], password)
    except ValueError as exc:
        print(f"Error: {exc}")
        sys.exit(1)
    clear_login_lockouts(user["email"])
    print(f"\n  ✓ Password updated for {user['email']} and all prior sessions revoked.\n")


def cmd_list(_args: argparse.Namespace) -> None:
    users = list_admin_users()
    if not users:
        print("No admin accounts found. Run: .\\.venv\\Scripts\\python -m app.manage_admin create-owner")
        return
    print(f"\n{'ID':<4} {'Role':<8} {'Active':<7} {'Email':<32} {'Name'}")
    print("-" * 74)
    for u in users:
        print(f"{u['id']:<4} {u['role']:<8} {'yes' if u['is_active'] else 'no':<7} {u['email']:<32} {u['full_name']}")
    print()


def cmd_unlock(args: argparse.Namespace) -> None:
    cleared = clear_login_lockouts(args.email or "")
    print(f"  ✓ Cleared {cleared} failed login attempt record(s).")


def main() -> None:
    init_db()
    parser = argparse.ArgumentParser(description="Dishari · দিশারী Admin Account Manager")
    sub = parser.add_subparsers(dest="command", required=True)

    p_create = sub.add_parser("create-owner", help="Create an admin account")
    p_create.add_argument("--email", default="", help="Admin email")
    p_create.add_argument("--name", default="", help="Display name")
    p_create.add_argument("--password", default=None, help="Strong password (optional; prompts securely if omitted)")
    p_create.add_argument("--role", default="owner", choices=["owner", "editor"])
    p_create.set_defaults(func=cmd_create_owner)

    p_reset = sub.add_parser("reset-password", help="Reset an admin password and revoke sessions")
    p_reset.add_argument("--email", default="", help="Admin email")
    p_reset.add_argument("--password", default=None, help="New strong password")
    p_reset.set_defaults(func=cmd_reset_password)

    p_list = sub.add_parser("list", help="List admin accounts")
    p_list.set_defaults(func=cmd_list)

    p_unlock = sub.add_parser("unlock", help="Clear failed login lockouts")
    p_unlock.add_argument("--email", default="", help="Optional specific email to unlock")
    p_unlock.set_defaults(func=cmd_unlock)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
