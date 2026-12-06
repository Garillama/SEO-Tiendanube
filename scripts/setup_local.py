"""Prepare ignored local files without overwriting an existing configuration."""
import os
import base64
from pathlib import Path
import secrets


def main():
    root = Path(__file__).resolve().parent.parent
    (root / "var").mkdir(exist_ok=True, mode=0o700)
    env_path = root / ".env"
    try:
        descriptor = os.open(env_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        env_path.chmod(0o600)
        content = env_path.read_text()
        values = dict(line.split("=", 1) for line in content.splitlines() if "=" in line and not line.startswith("#"))
        for name in ("TIENDANUBE_ENCRYPTION_KEY", "GOOGLE_SEARCH_ENCRYPTION_KEY", "GOOGLE_ANALYTICS_ENCRYPTION_KEY"):
            if not values.get(name):
                key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
                with env_path.open("a") as output:
                    output.write(f"\n{name}={key}\n")
        print("La configuración .env se conserva; se prepararon las claves de cifrado ausentes.")
        return
    with os.fdopen(descriptor, "w") as env_file:
        env_file.write(
            f"DJANGO_SECRET_KEY={secrets.token_urlsafe(64)}\n"
            "DJANGO_DEBUG=true\n"
            "DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,[::1]\n"
            "DB_ENGINE=sqlite\n"
            f"TIENDANUBE_ENCRYPTION_KEY={base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()}\n"
            f"GOOGLE_SEARCH_ENCRYPTION_KEY={base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()}\n"
            f"GOOGLE_ANALYTICS_ENCRYPTION_KEY={base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()}\n"
        )
    print("Configuración local creada. La clave privada permanece fuera de Git.")


if __name__ == "__main__":
    main()
