"""Prepare ignored local files without overwriting an existing configuration."""
import os
from pathlib import Path
import secrets


def main():
    root = Path(__file__).resolve().parent.parent
    (root / "var").mkdir(exist_ok=True, mode=0o700)
    env_path = root / ".env"
    try:
        descriptor = os.open(env_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        print("La configuración .env ya existe; se conserva.")
        return
    with os.fdopen(descriptor, "w") as env_file:
        env_file.write(
            f"DJANGO_SECRET_KEY={secrets.token_urlsafe(64)}\n"
            "DJANGO_DEBUG=true\n"
            "DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,[::1]\n"
            "DB_ENGINE=sqlite\n"
        )
    print("Configuración local creada. La clave privada permanece fuera de Git.")


if __name__ == "__main__":
    main()
