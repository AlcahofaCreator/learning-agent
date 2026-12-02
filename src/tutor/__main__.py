"""`uv run tutor`: inicializa los datos y arranca el servidor del pizarrón."""

from __future__ import annotations

import uvicorn

from .app import crear_app
from .config import cargar_config
from .datos import inicializar_datos


def main() -> None:
    config = cargar_config()
    inicializar_datos(config.datos)
    print(f"Pizarrón en http://localhost:{config.puerto}", flush=True)
    print(f"Datos en {config.datos}", flush=True)
    uvicorn.run(crear_app(), host="127.0.0.1", port=config.puerto, log_level="warning")


if __name__ == "__main__":
    main()
