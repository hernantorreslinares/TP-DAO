"""Punto de entrada de la aplicación local Flet."""

import importlib.util
import sys
from pathlib import Path

from inventario.database import default_database_path, initialize_database


def main() -> None:
    database_path = default_database_path()
    initialize_database(database_path)
    if importlib.util.find_spec("flet") is None:
        local_dependencies = Path(__file__).resolve().parent / ".deps"
        if local_dependencies.is_dir():
            sys.path.insert(0, str(local_dependencies))
    from inventario.ui_flet import launch
    launch(database_path)


if __name__ == "__main__":
    main()
