# learning-agent

Un tutor personal para estudiar, con el que platicas **por voz** y que va explicando con apoyo de un **pizarrón** (fórmulas, desarrollos paso a paso y gráficas 2D y 3D). Funciona como una clase particular: tú pides el tema, el tutor te propone un borrador de la clase, lo ajustas y empieza la clase. Puedes interrumpirlo con dudas, y al final te deja unos ejercicios de práctica.

> **Esta primera versión está enfocada en Probabilidad y Estadística y en Cálculo de varias variables.**

## Estado

**Etapa 2, tanda 1** (clase completa por voz en la página). Faltan para la tanda 2: subir PDFs desde la página, pausa y retomar una clase, compactación del contexto e indicador de consumo.
Diseño: [`docs/superpowers/specs/2026-12-01-tutor-voz-pizarron-design.md`](docs/superpowers/specs/2026-12-01-tutor-voz-pizarron-design.md).

## Cómo usar

1. Arranca el servidor (la primera vez instala las dependencias):
   ```
   uv run tutor
   ```
2. Abre **http://localhost:8765** en Chrome y permite el micrófono.
3. **Mantén presionada la barra espaciadora** (o el botón **Hablar (Espacio)**) mientras hablas y suéltala al terminar. Para escribir, toca el botón del teclado junto a "Hablar": se despliega la caja de texto.
   - Pide tu clase, por ejemplo: *"Quiero una clase de distribución normal y estandarización"*.
   - Para interrumpir al tutor, vuelve a presionar Espacio: se calla al instante, el pizarrón se pone al día y atiende tu duda.
   - El ícono de **conversación** (arriba a la derecha) muestra el historial de la clase.
   - Arriba al centro va el plan de la clase; el botón **"1/3"** lo despliega completo.

El servidor abre por su cuenta un Claude Code con **tu sesión iniciada (suscripción)**; nunca usa una API key. Si detecta que se usaría una, no arranca y te avisa en la página.

Opciones (variables de entorno):
- `TUTOR_VOZ`: voz del tutor (por defecto `es-MX-DaliaNeural`).
- `TUTOR_VELOCIDAD`: velocidad de la voz, por ejemplo `+10%`.
- `TUTOR_MODELO`: modelo de Claude (por defecto `sonnet`).
- `TUTOR_ESFUERZO`: esfuerzo de Claude (`low`, `medium`, `high`); menos esfuerzo responde más rápido.

El ícono de **luna/sol** (arriba a la derecha) cambia entre modo oscuro y claro. Si Dalia pronuncia mal alguna palabra o símbolo, agrégala a `datos/pronunciaciones.json` (por ejemplo `{"sigma": "sicma"}`) y reinicia el servidor. Más detalles en [`docs/etapa2-notas.md`](docs/etapa2-notas.md).

### Desde la terminal (como en la etapa 1)

Sigue funcionando: con el servidor corriendo, en otra terminal:
```
cd sesion
claude --setting-sources project,local
```
El pizarrón se actualiza igual; la voz de la página no se usa en este modo.

Tus datos (progreso por materia, material del profe y clases) quedan en `datos/`, que no se sube a git. Para que el tutor use material del profe, pon el PDF en `datos/material/` y menciónaselo.

Para ver el pizarrón con contenido de ejemplo, sin el tutor: `uv run python scripts/demo_pizarron.py` (con el servidor corriendo).

Pruebas: `uv run pytest`. Para probar la página sin gastar tu límite hay un Claude falso con guion: ver `docs/etapa2-notas.md`.

## Cómo funciona (resumen)

- **Cerebro:** [Claude Code](https://code.claude.com), usando **tu propia** sesión iniciada.
- **Pizarrón:** una página local (KaTeX + Plotly) que Claude controla mediante herramientas MCP.
- **Cálculo en código:** derivadas, integrales, distribuciones, etc. se calculan con SymPy/SciPy, sin gastar el límite del modelo y sin errores aritméticos.
- **Voz:** reconocimiento de voz del navegador (es-MX), y voz del tutor generada en el servidor (edge-tts por defecto, intercambiable).

## Requisitos previstos

- Claude Code instalado y con sesión iniciada (`claude` → `/login`).
- Python con [uv](https://docs.astral.sh/uv/).
- Google Chrome (o cualquier navegador basado en Chromium).

## Nota sobre el uso de Claude

Esta herramienta **no** maneja credenciales ni ofrece "inicia sesión con Claude". Ejecuta el Claude Code oficial, sin modificar, instalado en tu máquina y con **tu propia** sesión, para tu uso personal. Revisa la [política de autenticación y uso de credenciales de Anthropic](https://code.claude.com/docs/en/legal-and-compliance) antes de usarla.
