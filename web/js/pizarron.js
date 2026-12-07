// Dibuja los mensajes del servidor. `aplicar` está separada del transporte para que
// el reproductor pueda llamarla en una línea de tiempo sincronizada con la voz.

import { temaActual } from "./tema.js";
import { Lienzo } from "./lienzo.js";
import { ajustarRenglones, dibujarRenglon } from "./renglones.js";

const contenedor = () => document.getElementById("elementos");
const RETRASO_PASO_MS = 600;

const porId = (id) => document.getElementById(id);
const lienzo = new Lienzo({
  vista: porId("pizarra"),
  mundo: contenedor(),
  acercar: porId("boton-acercar"),
  alejar: porId("boton-alejar"),
  verTodo: porId("boton-ver-todo"),
  volver: porId("boton-volver"),
  nivel: porId("nivel-zoom"),
  // Las burbujas que tapan el tablero: la cámara deja libre lo que cubren.
  cubiertas: [...document.querySelectorAll("[data-cubierta]")],
});

const BASE_PLOTLY = {
  paper_bgcolor: "rgba(0,0,0,0)",
  plot_bgcolor: "rgba(0,0,0,0)",
  font: { family: '"Source Sans 3", "Segoe UI", sans-serif', size: 14 },
};

const PALETAS = {
  claro: { texto: "#1d2330", rejilla: "rgba(29,35,48,0.12)", cero: "rgba(29,35,48,0.45)", fondoEtiqueta: "#ffffff", bordeEtiqueta: "#cfc8b8" },
  oscuro: { texto: "#e7e3da", rejilla: "rgba(231,227,218,0.16)", cero: "rgba(231,227,218,0.5)", fondoEtiqueta: "#1c1c1c", bordeEtiqueta: "#4a4a4a" },
};

function ejes(p) {
  return {
    gridcolor: p.rejilla, zerolinecolor: p.cero, linecolor: p.cero,
    tickfont: { color: p.texto }, title: { font: { color: p.texto } },
  };
}

// Los colores que dependen del tema, en el formato anidado de Plotly.
function coloresTema(tema, es3d) {
  const p = PALETAS[tema];
  const base = {
    font: { color: p.texto },
    legend: { font: { color: p.texto } },
    hoverlabel: { bgcolor: p.fondoEtiqueta, bordercolor: p.bordeEtiqueta, font: { color: p.texto } },
  };
  if (es3d) {
    const eje = { ...ejes(p), backgroundcolor: "rgba(0,0,0,0)" };
    base.scene = { xaxis: eje, yaxis: eje, zaxis: eje };
  } else {
    base.xaxis = ejes(p);
    base.yaxis = ejes(p);
  }
  return base;
}

function esObjeto(v) {
  return v && typeof v === "object" && !Array.isArray(v);
}

function fusionar(a, b) {
  const r = { ...a };
  for (const [k, v] of Object.entries(b)) r[k] = esObjeto(v) && esObjeto(r[k]) ? fusionar(r[k], v) : v;
  return r;
}

// {a: {b: 1}} -> {"a.b": 1}, el formato que pide Plotly.relayout.
function aplanar(obj, prefijo = "", salida = {}) {
  for (const [k, v] of Object.entries(obj)) {
    const clave = prefijo ? `${prefijo}.${k}` : k;
    if (esObjeto(v)) aplanar(v, clave, salida);
    else salida[clave] = v;
  }
  return salida;
}

function layoutTematizado(layout, es3d) {
  return fusionar(fusionar(layout, BASE_PLOTLY), coloresTema(temaActual(), es3d));
}

document.addEventListener("tema-cambiado", () => {
  contenedor().querySelectorAll(".grafica .lienzo").forEach((div) => {
    if (!div.data) return; // todavía no se ha dibujado
    Plotly.relayout(div, aplanar(coloresTema(temaActual(), div.classList.contains("alto"))));
  });
});

// Las letras de KaTeX se cargan la primera vez que se usan y cambian los anchos: se vuelve a
// revisar qué renglones caben (el lienzo reacomoda solo si una tarjeta cambió de tamaño).
document.fonts?.addEventListener("loadingdone", (e) => {
  if (e.fontfaces.some((f) => f.family.includes("KaTeX"))) ajustarRenglones(contenedor());
});

function crearTarjeta(el) {
  const t = document.createElement("section");
  t.className = `tarjeta ${el.clase}`;
  t.dataset.id = el.id;
  if (el.posicion) {
    t.dataset.relativoA = el.posicion.relativo_a;
    t.dataset.lado = el.posicion.lado;
  }
  if (el.grupo) t.dataset.grupo = el.grupo;
  if (el.titulo) {
    const h = document.createElement("h3");
    h.textContent = el.titulo;
    t.append(h);
  }
  return t;
}

function dibujarFormula(t, el) {
  const div = document.createElement("div");
  dibujarRenglon(div, el.latex);
  t.append(div);
}

// Las líneas ocultas con `visibility` ya ocupan su lugar: la tarjeta mide lo mismo
// desde el principio, así que se centra de una vez y el estudiante ve aparecer los pasos.
function dibujarPasos(t, el, animar) {
  const ol = document.createElement("ol");
  t.append(ol);
  el.lineas.forEach((linea, i) => {
    const li = document.createElement("li");
    dibujarRenglon(li, linea);
    if (animar) {
      li.style.visibility = "hidden";
      setTimeout(() => {
        li.style.visibility = "";
        li.classList.add("aparece");
      }, i * RETRASO_PASO_MS);
    }
    ol.append(li);
  });
}

// Devuelve la promesa de Plotly.react: la gráfica ya está dibujada cuando se cumple.
function dibujarGrafica(t, el) {
  const div = document.createElement("div");
  const es3d = el.figura.data.some((d) => d.type === "surface");
  div.className = "lienzo" + (es3d ? " alto" : "");
  // superficie con modo "ambos": 3D y contorno lado a lado necesitan más ancho.
  if (es3d && el.figura.data.some((d) => d.type === "contour")) t.classList.add("ancha");
  t.append(div);
  const layout = layoutTematizado(el.figura.layout, es3d);
  return new Promise((listo) =>
    requestAnimationFrame(() => {
      Promise.resolve()
        .then(() => div.isConnected && Plotly.react(div, el.figura.data, layout, { responsive: true, displaylogo: false }))
        .catch((e) => console.error(e))
        .then(() => listo());
    })
  );
}

// Libera las gráficas de Plotly dentro de `nodo` (su listener de resize y, en 3D, su
// contexto WebGL) antes de quitarlas del pizarrón; si no, se acumulan en una clase larga.
function soltarGraficas(nodo) {
  if (!nodo || !window.Plotly) return;
  for (const div of nodo.querySelectorAll(".lienzo")) Plotly.purge(div);
}

// {t: la tarjeta, listo: promesa que se cumple cuando terminó de dibujarse}
function renderizar(el, animar) {
  const t = crearTarjeta(el);
  let listo = Promise.resolve();
  if (el.clase === "formula") dibujarFormula(t, el);
  else if (el.clase === "pasos") dibujarPasos(t, el, animar);
  else if (el.clase === "grafica") listo = dibujarGrafica(t, el);
  return { t, listo };
}

function ponerElemento(el) {
  const { t, listo } = renderizar(el, true);
  const vieja = contenedor().querySelector(`[data-id="${CSS.escape(el.id)}"]`);
  if (vieja) {
    soltarGraficas(vieja);
    vieja.replaceWith(t);
  }
  else contenedor().append(t);
  ajustarRenglones(t);
  lienzo.acomodar();
  lienzo.enfocar(el.id, listo);
}

// El plan se ve arriba como pasos (título suave, puntitos, sección actual y "i/n") y
// completo en el panel que despliega ese botón.
function pintarPlan(plan, actual) {
  const titulo = document.getElementById("plan-titulo");
  const lista = document.getElementById("plan-secciones");
  const vacio = document.getElementById("plan-vacio");
  const puntos = document.getElementById("plan-puntos");
  const enCurso = document.getElementById("plan-actual");
  const boton = document.getElementById("boton-plan");
  const contador = boton?.querySelector(".plan-contador");
  lista.replaceChildren();
  puntos?.replaceChildren();
  const secciones = plan ? plan.secciones : [];
  const nombre = plan ? plan.titulo : "Sin clase todavía";
  titulo.textContent = nombre;
  titulo.title = plan ? nombre : "";
  vacio.hidden = secciones.length > 0;
  const idxActual = secciones.findIndex((s) => s.id === actual);
  const i0 = Math.max(0, idxActual); // sin sección marcada: la primera
  const hay = secciones.length > 0;
  if (puntos) puntos.hidden = !hay;
  if (contador) {
    contador.hidden = !hay;
    contador.textContent = hay ? `${i0 + 1}/${secciones.length}` : "";
  }
  if (enCurso) {
    enCurso.hidden = !hay;
    enCurso.textContent = hay ? secciones[i0].titulo : "";
    enCurso.title = enCurso.textContent;
  }
  if (boton) {
    const etiqueta = hay
      ? `Ver el plan de la clase (sección ${i0 + 1} de ${secciones.length})`
      : "Ver el plan de la clase";
    boton.setAttribute("aria-label", etiqueta);
    boton.title = etiqueta;
  }
  secciones.forEach((s, i) => {
    const li = document.createElement("li");
    if (i === idxActual) li.className = "actual";
    else if (idxActual >= 0 && i < idxActual) li.className = "pasada";
    const nombreSec = document.createElement("span");
    nombreSec.className = "sec-titulo";
    nombreSec.textContent = s.titulo;
    li.append(nombreSec);
    if (s.objetivo) {
      const obj = document.createElement("span");
      obj.className = "sec-objetivo";
      obj.textContent = s.objetivo;
      li.append(obj);
    }
    lista.append(li);
    if (puntos) {
      const p = document.createElement("span");
      p.className = i < i0 ? "pasada" : i === i0 ? "actual" : "";
      puntos.append(p);
    }
  });
}

function resaltar(id) {
  const t = contenedor().querySelector(`[data-id="${CSS.escape(id)}"]`);
  if (!t) return;
  t.classList.remove("resaltada");
  void t.offsetWidth; // reinicia la animación
  t.classList.add("resaltada");
  lienzo.enfocar(id);
}

export function aplicar(msg) {
  switch (msg.tipo) {
    case "snapshot": {
      pintarPlan(msg.plan, msg.seccion_actual);
      soltarGraficas(contenedor());
      const hechos = msg.elementos.map((el) => renderizar(el, false));
      contenedor().replaceChildren(...hechos.map((h) => h.t));
      ajustarRenglones(contenedor());
      lienzo.acomodar();
      const ultimo = msg.elementos.at(-1);
      if (ultimo) lienzo.enfocar(ultimo.id, Promise.all(hechos.map((h) => h.listo)), { instantaneo: true });
      break;
    }
    case "plan":
      pintarPlan(msg.plan, msg.seccion_actual);
      break;
    case "elemento":
      ponerElemento(msg.elemento);
      break;
    case "resaltar":
      resaltar(msg.id);
      break;
    case "borrar":
    {
      const t = contenedor().querySelector(`[data-id="${CSS.escape(msg.id)}"]`);
      soltarGraficas(t);
      t?.remove();
    }
      lienzo.acomodar(); // los que dependían de él se acomodan solos
      break;
    case "limpiar":
      soltarGraficas(contenedor());
      contenedor().replaceChildren();
      lienzo.reiniciar();
      break;
  }
}
