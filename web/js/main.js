import { conectar } from "./conexion.js";
import { aplicar } from "./pizarron.js";
import { Reproductor } from "./reproductor.js";
import { iniciarVoz } from "./voz.js";
import { iniciarTema } from "./tema.js";

const $ = (id) => document.getElementById(id);
const estadoConexion = $("estado");
const estadoVoz = $("estado-voz");
const reloj = $("reloj");
const subActual = $("sub-actual");
const subPrevio = $("sub-previo");
const aviso = $("aviso");
const avisoTexto = $("aviso-texto");
const panel = $("historial");
const lista = $("historial-lista");
const boton = $("boton-voz");
const formulario = $("formulario");
const caja = $("caja-texto");
const botonEscribir = $("boton-escribir");
const etiquetaVoz = boton.querySelector(".boton-voz-texto") || boton;
iniciarTema($("boton-tema"));

let escuchando = false;
let estadoRepro = "listo";
let inicioSesion = null;

function pintarEstado() {
  let texto = "Listo";
  let clase = "";
  if (escuchando) { texto = "Te escucho"; clase = "escuchando"; }
  else if (estadoRepro === "pensando") { texto = "Pensando…"; clase = "pensando"; }
  else if (estadoRepro === "hablando") { texto = "El tutor está hablando"; clase = "hablando"; }
  estadoVoz.textContent = texto;
  estadoVoz.className = `estado-voz ${clase}`;
  boton.classList.toggle("activo", escuchando);
  boton.setAttribute("aria-pressed", String(escuchando));
  if (!boton.disabled) {
    etiquetaVoz.textContent = escuchando ? "Te escucho… suelta" : "Hablar (Espacio)";
  }
  if (escuchando) {
    if (!guardado) {
      guardado = {
        previo: subPrevio.textContent, oculto: subPrevio.hidden,
        texto: subActual.dataset.texto || "", muletilla: subActual.dataset.muletilla === "1",
      };
    }
    subPrevio.textContent = "Tú · el tutor se calló para escucharte";
    subPrevio.className = "sub-previo escuchando";
    subPrevio.hidden = false;
  } else if (guardado) {
    // Si no se envió nada, se restauran los subtítulos de antes de escuchar.
    subPrevio.textContent = guardado.previo;
    subPrevio.className = "sub-previo";
    subPrevio.hidden = guardado.oculto;
    if (guardado.texto) pintarActual(guardado.texto, guardado.muletilla);
    else { subActual.textContent = ""; subActual.dataset.texto = ""; subActual.classList.remove("parcial"); }
    guardado = null;
  }
}

let guardado = null;

function subtitulo(texto, esMuletilla) {
  if (subActual.dataset.texto && subActual.dataset.muletilla !== "1") {
    subPrevio.textContent = subActual.dataset.texto;
    subPrevio.hidden = false;
  }
  pintarActual(texto, esMuletilla);
}

function pintarActual(texto, esMuletilla) {
  subActual.dataset.texto = texto;
  subActual.dataset.muletilla = esMuletilla ? "1" : "0";
  subActual.textContent = "";
  if (esMuletilla) {
    const et = document.createElement("span");
    et.className = "etiqueta-muletilla";
    et.textContent = "muletilla";
    subActual.append(texto, et);
  } else {
    subActual.append(texto);
  }
  subActual.classList.remove("parcial");
}

function mostrarParcial(texto) {
  subActual.dataset.texto = "";
  subActual.dataset.muletilla = "0";
  subActual.classList.add("parcial");
  subActual.textContent = texto;
}

function marcarEnviado(texto) {
  subPrevio.textContent = `Tú: ${texto}`;
  subPrevio.className = "sub-previo";
  subPrevio.hidden = false;
  subActual.dataset.texto = "";
  subActual.dataset.muletilla = "0";
  subActual.classList.remove("parcial");
  subActual.textContent = "";
}

const reproductor = new Reproductor({
  aplicar,
  alEstado: (e) => { estadoRepro = e; pintarEstado(); },
  alFrase: subtitulo,
});

function agregarEntrada({ quien, texto }) {
  const li = document.createElement("li");
  li.className = quien === "tu" ? "tu" : "tutor";
  const q = document.createElement("strong");
  q.textContent = quien === "tu" ? "Tú" : "Tutor";
  const p = document.createElement("span");
  p.textContent = texto;
  li.append(q, p);
  lista.append(li);
  lista.scrollTop = lista.scrollHeight;
}

function pintarReloj() {
  if (inicioSesion == null) { reloj.textContent = "0 min"; return; }
  const s = Math.max(0, Math.floor(Date.now() / 1000 - inicioSesion));
  reloj.textContent = `${Math.floor(s / 60)} min`;
}
setInterval(pintarReloj, 1000);

function mostrarAviso(nivel, texto) {
  aviso.hidden = false;
  aviso.classList.toggle("error", nivel === "error");
  aviso.classList.toggle("info", nivel !== "error");
  avisoTexto.textContent = texto;
}
$("aviso-cerrar").addEventListener("click", () => { aviso.hidden = true; });

function ponerHistorial(abierto) {
  panel.hidden = !abierto;
  $("boton-historial").setAttribute("aria-expanded", String(abierto));
}
$("boton-historial").addEventListener("click", () => ponerHistorial(panel.hidden));
$("historial-cerrar").addEventListener("click", () => ponerHistorial(false));

// Plan: la burbuja de arriba muestra los pasos; "1/3" despliega el plan completo.
// Se cierra con el mismo botón, con Escape o con un clic fuera.
const botonPlan = $("boton-plan");
const panelPlan = $("plan-panel");
function ponerPlan(abierto) {
  panelPlan.hidden = !abierto;
  botonPlan.setAttribute("aria-expanded", String(abierto));
}
botonPlan.addEventListener("click", () => ponerPlan(panelPlan.hidden));
document.addEventListener("pointerdown", (e) => {
  if (!panelPlan.hidden && !panelPlan.contains(e.target) && !botonPlan.contains(e.target)) ponerPlan(false);
}, true);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !panelPlan.hidden) ponerPlan(false);
});

// Escribir: el botón de teclado despliega la caja dentro de la burbuja de voz y la enfoca.
// Se repliega al enviar o con Escape si está vacía; al replegarse la caja suelta el foco
// para que Espacio vuelva a ser "hablar". Sin voz en el navegador se queda abierta.
let formularioFijo = false;
function ponerFormulario(abierto, enfocar = abierto) {
  if (!abierto && formularioFijo) { caja.blur(); return; }
  formulario.hidden = !abierto;
  botonEscribir.setAttribute("aria-expanded", String(abierto));
  if (abierto && enfocar) caja.focus();
  else if (!abierto) caja.blur();
}
botonEscribir.addEventListener("click", () => ponerFormulario(formulario.hidden));
caja.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !caja.value.trim()) { e.preventDefault(); ponerFormulario(false); }
});

// Tras un clic el botón conserva el foco y Espacio lo "pulsaría" en vez de hablar: se le quita.
document.querySelectorAll("button").forEach((b) => {
  if (b !== boton) b.addEventListener("click", (e) => { if (e.detail > 0) b.blur(); }); // solo clics de ratón
});

let conexion = null;
const enviar = (obj) => (conexion ? conexion.enviar(obj) : false);

function interrumpirSiHaceFalta() {
  if (estadoRepro !== "listo") {
    enviar({ tipo: "interrumpir", ultima_frase: reproductor.interrumpir() });
  }
}

function alMensaje(msg) {
  switch (msg.tipo) {
    case "turno_inicio": case "frase": case "dibujo": case "muletilla": case "turno_fin":
      reproductor.recibir(msg);
      break;
    case "historial":
      lista.textContent = "";
      msg.entradas.forEach(agregarEntrada);
      break;
    case "historial_agregar":
      agregarEntrada(msg.entrada);
      break;
    case "sesion":
      inicioSesion = msg.inicio;
      pintarReloj();
      break;
    case "aviso":
      mostrarAviso(msg.nivel, msg.texto);
      break;
    default:
      aplicar(msg); // mensajes del hub (snapshot, plan, elemento, ...)
  }
}

formulario.addEventListener("submit", (e) => {
  e.preventDefault();
  const texto = caja.value.trim();
  if (!texto) return;
  interrumpirSiHaceFalta();
  if (enviar({ tipo: "mensaje", texto, origen: "texto" })) {
    caja.value = "";
    ponerFormulario(false); // se repliega y suelta el foco: Espacio vuelve a ser "hablar"
    marcarEnviado(texto);
  } else {
    mostrarAviso("error", "Sin conexión con el tutor; reintentando… Tu mensaje sigue en la caja de texto.");
  }
});

iniciarVoz({
  boton,
  alEmpezar: () => {
    escuchando = true;
    pintarEstado();
    interrumpirSiHaceFalta();
  },
  alParcial: mostrarParcial,
  alError: (texto) => mostrarAviso("error", texto),
  alDesactivar: () => { formularioFijo = true; ponerFormulario(true, false); },
  alTerminar: (t) => {
    escuchando = false;
    pintarEstado();
    if (!t.trim()) return;
    if (enviar({ tipo: "mensaje", texto: t, origen: "voz" })) marcarEnviado(t);
    else mostrarAviso("error", `Sin conexión con el tutor; reintentando… No se envió: «${t}»`);
  },
});

function cuandoListo(fn) {
  // KaTeX y Plotly se cargan con `defer`; esperamos a que existan.
  if (window.katex && window.Plotly) fn();
  else setTimeout(() => cuandoListo(fn), 50);
}

cuandoListo(() => {
  conexion = conectar(alMensaje, (ok) => {
    if (ok) reproductor.reiniciar(); // el servidor pudo reiniciarse: turnos desde cero
    estadoConexion.textContent = ok ? "Conectado" : "Reconectando…";
    estadoConexion.title = estadoConexion.textContent; // solo se ve el punto de color
    estadoConexion.classList.toggle("conectado", ok);
    estadoConexion.classList.toggle("desconectado", !ok);
  });
});
pintarEstado();
