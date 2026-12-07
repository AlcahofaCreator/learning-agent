# learning-agent

Un tutor personal con el que platicas **por voz** y que te explica con apoyo de un **pizarrón**: fórmulas, desarrollos paso a paso y gráficas 2D y 3D. Funciona como una clase particular: pides un tema, el tutor te propone un plan, lo ajustas y empieza la clase. Puedes interrumpirlo con dudas, y al final te deja ejercicios de práctica.

![El pizarrón con una fórmula, un desarrollo, una campana sombreada y una superficie 3D](web/captura.png)

Por ahora da clases de **Probabilidad y Estadística** y de **Cálculo de varias variables**, en español de México. Corre en tu computadora y usa tu propio [Claude Code](https://code.claude.com).

## Qué necesitas

- **Claude Code 2.1.314 o posterior**, con sesión iniciada en una **suscripción de Claude**. Las clases gastan del límite de tu plan. No funciona con API key.
- **[uv](https://docs.astral.sh/uv/)**, que instala Python y las dependencias.
- **Google Chrome**, por el reconocimiento de voz.
- **Internet** durante la clase.

Está probado en **Windows 11**. En macOS y Linux no se ha probado.

## Instalación

1. Instala Claude Code como explica [su guía](https://code.claude.com/docs/es/setup), ejecuta `claude` en una terminal e inicia sesión. En Windows conviene el instalador nativo en lugar de npm.
2. Descarga el proyecto y arráncalo. La primera vez tarda más, porque instala las dependencias:
   ```
   git clone https://github.com/AlcahofaCreator/learning-agent.git
   cd learning-agent
   uv run tutor
   ```
3. Abre **http://localhost:8765** en Chrome y permite el micrófono.

Para cerrarlo, presiona `Ctrl+C` en la terminal.

## Tu primera clase

1. Toca la **barra espaciadora** (o el botón **Hablar**), pide tu clase y vuelve a tocarla para enviar. Por ejemplo: *"Quiero una clase de distribución normal y estandarización"*.
2. El tutor te propone un plan. Pídele cambios o dile que empiece.
3. Para interrumpirlo, toca Espacio: se calla y escucha tu duda.
4. Al final, resuelve los ejercicios. El tutor guarda qué temas viste y qué sigue flojo, y lo toma en cuenta la próxima vez.

En la página también puedes:

- **Escribir** en lugar de hablar, con el botón del teclado.
- **Ver el plan completo** con el botón `1/3`, arriba al centro.
- **Leer la conversación** y cambiar entre **modo claro y oscuro**, arriba a la derecha.
- **Mover y acercar** el pizarrón. **Volver a lo último** te regresa a donde va el tutor.

### Usar el material de tu profe

Pon el PDF o la imagen en `datos/material/` y menciónaselo al tutor. Lo resume una vez y sigue su notación.

## Opciones

Se configuran con variables de entorno antes de arrancar:

| Variable | Para qué sirve | Si no la pones |
|---|---|---|
| `TUTOR_VOZ` | Voz del tutor, de las de edge-tts | `es-MX-DaliaNeural` |
| `TUTOR_VELOCIDAD` | Velocidad de la voz, como `+10%` o `-5%` | `+0%` |
| `TUTOR_MODELO` | Modelo de Claude | `sonnet` |
| `TUTOR_ESFUERZO` | `low`, `medium` o `high`; con menos, responde más rápido | el de Claude Code |
| `TUTOR_PUERTO` | Puerto de la página | `8765` |

Por ejemplo, en PowerShell:

```
$env:TUTOR_VELOCIDAD = "+10%"
uv run tutor
```

En macOS o Linux sería `TUTOR_VELOCIDAD=+10% uv run tutor`.

**Pronunciación:** si la voz dice mal una palabra o un símbolo, crea `datos/pronunciaciones.json` con cómo debe leerse, por ejemplo `{"sigma": "sicma"}`, y reinicia el tutor. Los subtítulos no cambian.

## Privacidad y seguridad

- **Tus datos** (progreso, clases y material) se guardan en `datos/`, que git ignora.
- **Lo que sale de tu computadora:**
  - La conversación y el material que uses van a Claude, con tu cuenta.
  - Lo que dice el tutor va a un servicio de voz de Microsoft, por medio de [edge-tts](https://github.com/rany2/edge-tts). No es una API oficial y puede fallar.
  - El audio del micrófono va al servicio de reconocimiento de voz de Chrome.
- **Claude Code guarda las conversaciones** en su carpeta, `~/.claude/projects/`.
- **El tutor tiene permisos limitados.** Solo lee `sesion/` y `datos/`, y solo escribe tu progreso, tus clases y los resúmenes del material. No usa la terminal ni navega por internet.
- **El servidor solo escucha en tu computadora** y rechaza conexiones de otras páginas web. No lo expongas a internet: no tiene contraseña.

## Problemas comunes

- **"No encontré Claude Code":** instálalo, comprueba que `claude` funcione en una terminal nueva y arranca el tutor desde ahí.
- **Avisa que no se usaría tu suscripción:** ejecuta `claude`, escribe `/login` y entra con la cuenta de tu suscripción.
- **No te escucha:** usa Chrome y revisa que la página tenga permiso de micrófono.
- **La voz cambia o se corta:** el servicio de voz falló. La clase sigue con la voz del navegador.
- **Error por caracteres como `&` o `%`:** pasa con el Claude Code de npm en Windows si la ruta del proyecto los tiene. Cambia el nombre de la carpeta o usa el instalador nativo.
- **El puerto está ocupado:** arranca con otro `TUTOR_PUERTO`.

## Usarlo desde la terminal

Puedes dar la clase por escrito en Claude Code y ver el pizarrón en la página. Con el tutor corriendo, abre otra terminal en la carpeta del proyecto:

```
cd sesion
claude --setting-sources project,local --add-dir ../datos
```

En este modo, Claude Code te pide permiso antes de guardar. Revisa qué archivo quiere escribir antes de aceptar.

## Cómo funciona

- **Claude Code** es el cerebro. El servidor lo abre con tu sesión y las instrucciones de `sesion/`.
- **Un servidor MCP** le da herramientas para dibujar en el pizarrón y calcular.
- **SymPy y SciPy** hacen las cuentas (derivadas, integrales, distribuciones), para que los resultados no dependan del modelo.
- **La página** dibuja con KaTeX y Plotly, y sincroniza los dibujos con la voz.

| Carpeta | Qué tiene |
|---|---|
| `src/tutor/` | Servidor, herramientas MCP, cálculo y voz |
| `web/` | La página del pizarrón |
| `sesion/` | Instrucciones, permisos y subagentes del tutor |
| `tests/` | Pruebas |

## Desarrollo

Las pruebas no usan tu cuenta de Claude. Las de la página necesitan Node.js:

```
uv run pytest
node --test "tests/web/*.test.mjs"
```

Para ver el pizarrón con contenido de ejemplo, con el tutor corriendo:

```
uv run python scripts/demo_pizarron.py
```

También puedes probar la página con un Claude falso, que sigue un guion y no gasta tu límite. La ruta del proyecto no debe tener espacios. En PowerShell:

```
$env:TUTOR_COMANDO_CLAUDE = "$PWD\.venv\Scripts\python.exe $PWD\tests\falsos\claude_falso.py --guion @$PWD\tests\falsos\guion_demo.json --mcp-url http://127.0.0.1:8765/mcp-voz"
uv run tutor
```

Cada mensaje que mandes avanza un turno del guion. Para volver al Claude real, abre otra terminal.

## Futuras features

- Subir material desde la página.
- Pausar una clase y retomarla después.
- Clases muy largas, resumiendo lo anterior.
- Ver cuánto llevas gastado de tu límite.
- Elegir otros motores de voz.

## Sobre el uso de Claude

Este proyecto no es de Anthropic. No maneja credenciales ni ofrece iniciar sesión con Claude: ejecuta el Claude Code oficial que instalaste, con tu propia sesión y para tu uso personal. Antes de usarlo, revisa la [política de Anthropic](https://code.claude.com/docs/en/legal-and-compliance).
