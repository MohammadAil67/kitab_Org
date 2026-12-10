import uvicorn

from app.admin_auth import has_any_admin
from app.config import ADMIN_PATH
from app.seed import seed_database


if __name__ == "__main__":
    seed_database()
    print("\n  ✦ Ahle Kitab (আহলে কিতাব) Storefront: http://127.0.0.1:8000")
    print(f"  ✦ Private Curator's Desk:             http://127.0.0.1:8000{ADMIN_PATH}/login")
    if not has_any_admin():
        print("  ! No admin account created yet. Create one via:")
        print("      .\\.venv\\Scripts\\python -m app.manage_admin create-owner\n")
    else:
        print("")
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True)
