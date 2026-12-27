"""Create a random JWT_SECRET in the untracked .env file if there is none."""

import secrets

from app.config import REPO_ROOT, get_settings


def main() -> None:
    settings = get_settings()
    if settings.jwt_secret and settings.jwt_secret.get_secret_value():
        print("JWT_SECRET is already set.")
        return
    path = REPO_ROOT / ".env"
    existing = path.read_text(encoding="utf-8-sig") if path.exists() else ""
    lines = [line for line in existing.splitlines() if not line.startswith("JWT_SECRET=")]
    lines.append(f"JWT_SECRET={secrets.token_urlsafe(48)}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("A new JWT_SECRET was written to .env (not tracked by Git).")


if __name__ == "__main__":
    main()
