"""`uv run tutor`: inicializa los datos y arranca el servidor del pizarrón."""

from __future__ import annotations

import uvicorn

from .app import crear_app
from .config import cargar_config
from .datos import inicializar_datos


# Tope en bytes de un mensaje de la página. El más pesado que se acepta completo (MAX_TEXTO
# caracteres, aunque todos vayan escapados en el JSON) no llega a 50 000.
MAX_MENSAJE_WS = 65536


def main() -> None:
    config = cargar_config()
    inicializar_datos(config.datos)
    print(f"Pizarrón en http://localhost:{config.puerto}", flush=True)
    print(f"Datos en {config.datos}", flush=True)
    uvicorn.run(
        crear_app(), host="127.0.0.1", port=config.puerto, log_level="warning", ws_max_size=MAX_MENSAJE_WS
    )


if __name__ == "__main__":
    main()
