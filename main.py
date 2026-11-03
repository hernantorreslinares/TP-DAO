"""Punto de entrada de la aplicación local Flet."""

import importlib.util
import argparse
import sys
from pathlib import Path

from inventario.database import default_database_path, initialize_database


def main() -> None:
    parser = argparse.ArgumentParser(description="Sistema local de ventas e inventario")
    parser.add_argument("--demo", action="store_true", help="abrir la base de demostración independiente")
    args = parser.parse_args()
    database_path = default_database_path().with_name("inventario_demo.sqlite3") if args.demo else default_database_path()
    if args.demo and not database_path.is_file():
        parser.error("Primero generá la base de demostración con python scripts/seed_comercial.py")
    initialize_database(database_path)
    if importlib.util.find_spec("flet") is None:
        local_dependencies = Path(__file__).resolve().parent / ".deps"
        if local_dependencies.is_dir():
            sys.path.insert(0, str(local_dependencies))
    from inventario.ui_flet import launch
    launch(database_path)


if __name__ == "__main__":
    main()
