# learning-agent

Un tutor personal para estudiar, con el que platicas **por voz** y que va explicando con apoyo de un **pizarrón** (fórmulas, desarrollos paso a paso y gráficas 2D y 3D). Funciona como una clase particular: tú pides el tema, el tutor te propone un borrador de la clase, lo ajustas y empieza la clase. Puedes interrumpirlo con dudas, y al final te deja unos ejercicios de práctica.

> **Esta primera versión está enfocada en Probabilidad y Estadística y en Cálculo de varias variables.**

## Estado

**Etapa 1** (pizarrón, cálculo y tutor desde Claude Code). La voz completa llega en la etapa 2.
Diseño: [`docs/superpowers/specs/2026-12-01-tutor-voz-pizarron-design.md`](docs/superpowers/specs/2026-12-01-tutor-voz-pizarron-design.md).

## Cómo usar (etapa 1)

1. Arranca el servidor del pizarrón (la primera vez instala las dependencias):
   ```
   uv run tutor
   ```
2. Abre **http://localhost:8765** en Chrome.
3. En otra terminal, abre Claude Code en la carpeta de sesión. Con `--setting-sources project,local` no se carga tu configuración global (plugins, hooks, CLAUDE.md global), así que cada sesión gasta menos de tu límite:
   ```
   cd sesion
   claude --setting-sources project,local
   ```
   La primera vez, acepta confiar en la carpeta y aprueba el servidor MCP `pizarron`.
4. Pide tu clase, por ejemplo: *"Quiero una clase de distribución normal y estandarización"*. Puedes dictar con `/voice`.

Tus datos (progreso por materia, material del profe y clases) quedan en `datos/`, que no se sube a git. Para que el tutor use material del profe, pon el PDF en `datos/material/` y menciónaselo.

Para ver el pizarrón con contenido de ejemplo, sin el tutor: `uv run python scripts/demo_pizarron.py` (con el servidor corriendo).

Pruebas: `uv run pytest`.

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
