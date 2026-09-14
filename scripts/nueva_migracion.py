"""Helper para crear una nueva revisión alembic incremental.

Uso:  venv/bin/python scripts/nueva_migracion.py "descripcion corta"

La revisión hereda automáticamente el head actual como down_revision.
El archivo generado se debe completar (upgrade/downgrade) a mano.
"""
import subprocess
import sys

sys.path.insert(0, ".")
from database import ENV, load_dotenv  # noqa: E402


def main() -> None:
    if len(sys.argv) < 2:
        print("Uso: venv/bin/python scripts/nueva_migracion.py \"<mensaje>\"")
        sys.exit(1)
    mensaje = " ".join(sys.argv[1:])
    load_dotenv(".env.prod" if ENV == "production" else ".env")
    result = subprocess.run(
        ["venv/bin/alembic", "revision", "-m", mensaje],
        capture_output=True,
        text=True,
    )
    print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="")
    sys.exit(result.returncode)


if __name__ == "__main__":
    main()