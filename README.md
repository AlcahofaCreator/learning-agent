# learning-agent

Un tutor personal para estudiar, con el que platicas **por voz** y que va explicando con apoyo de un **pizarrón** (fórmulas, desarrollos paso a paso y gráficas 2D y 3D). Funciona como una clase particular: tú pides el tema, el tutor te propone un borrador de la clase, lo ajustas y empieza la clase. Puedes interrumpirlo con dudas, y al final te deja unos ejercicios de práctica.

> **Esta primera versión está enfocada en Probabilidad y Estadística y en Cálculo de varias variables.**

## Estado

En diseño. Todavía no hay código ejecutable. El diseño completo está en
[`docs/superpowers/specs/2026-12-01-tutor-voz-pizarron-design.md`](docs/superpowers/specs/2026-12-01-tutor-voz-pizarron-design.md).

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
