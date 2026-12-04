// Dibuja los mensajes del servidor. `aplicar` está separada del transporte para que
// la etapa 2 pueda llamarla desde una línea de tiempo sincronizada con la voz.

const contenedor = () => document.getElementById("elementos");
const RETRASO_PASO_MS = 600;

import { temaActual } from "./tema.js";

const BASE_PLOTLY = {
  paper_bgcolor: "rgba(0,0,0,0)",
  plot_bgcolor: "rgba(0,0,0,0)",
  font: { family: '"Source Sans 3", "Segoe UI", sans-serif', size: 14 },
};

const PALETAS = {
  claro: { texto: "#1d2330", rejilla: "rgba(29,35,48,0.12)", cero: "rgba(29,35,48,0.45)", fondoEtiqueta: "#ffffff", bordeEtiqueta: "#cfc8b8" },
  oscuro: { texto: "#e7e3da", rejilla: "rgba(231,227,218,0.16)", cero: "rgba(231,227,218,0.5)", fondoEtiqueta: "#1e222a", bordeEtiqueta: "#4a5161" },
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

function latex(nodo, tex) {
  try {
    katex.render(tex, nodo, { displayMode: true, throwOnError: false });
  } catch {
    nodo.textContent = tex;
    nodo.classList.add("error-latex");
  }
}

function crearTarjeta(el) {
  const t = document.createElement("section");
  t.className = `tarjeta ${el.clase}`;
  t.dataset.id = el.id;
  if (el.titulo) {
    const h = document.createElement("h3");
    h.textContent = el.titulo;
    t.append(h);
  }
  return t;
}

function dibujarFormula(t, el) {
  const div = document.createElement("div");
  latex(div, el.latex);
  t.append(div);
}

function dibujarPasos(t, el, animar) {
  const ol = document.createElement("ol");
  t.append(ol);
  el.lineas.forEach((linea, i) => {
    const li = document.createElement("li");
    latex(li, linea);
    if (animar) {
      li.style.visibility = "hidden";
      setTimeout(() => {
        li.style.visibility = "";
        li.classList.add("aparece");
        li.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }, i * RETRASO_PASO_MS);
    }
    ol.append(li);
  });
}

function dibujarGrafica(t, el) {
  const div = document.createElement("div");
  const es3d = el.figura.data.some((d) => d.type === "surface");
  div.className = "lienzo" + (es3d ? " alto" : "");
  t.append(div);
  const layout = layoutTematizado(el.figura.layout, es3d);
  requestAnimationFrame(() =>
    Plotly.react(div, el.figura.data, layout, { responsive: true, displaylogo: false })
  );
}

function renderizar(el, animar) {
  const t = crearTarjeta(el);
  if (el.clase === "formula") dibujarFormula(t, el);
  else if (el.clase === "pasos") dibujarPasos(t, el, animar);
  else if (el.clase === "grafica") dibujarGrafica(t, el);
  return t;
}

function ponerElemento(el, animar) {
  const nueva = renderizar(el, animar);
  const vieja = contenedor().querySelector(`[data-id="${CSS.escape(el.id)}"]`);
  if (vieja) vieja.replaceWith(nueva);
  else contenedor().append(nueva);
  if (animar) nueva.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function pintarPlan(plan, actual) {
  const titulo = document.getElementById("plan-titulo");
  const lista = document.getElementById("plan-secciones");
  const vacio = document.getElementById("plan-vacio");
  lista.replaceChildren();
  if (!plan) {
    titulo.textContent = "Sin clase todavía";
    vacio.hidden = false;
    return;
  }
  titulo.textContent = plan.titulo;
  vacio.hidden = plan.secciones.length > 0;
  const idxActual = plan.secciones.findIndex((s) => s.id === actual);
  plan.secciones.forEach((s, i) => {
    const li = document.createElement("li");
    if (i === idxActual) li.className = "actual";
    else if (idxActual >= 0 && i < idxActual) li.className = "pasada";
    const nombre = document.createElement("span");
    nombre.className = "sec-titulo";
    nombre.textContent = s.titulo;
    li.append(nombre);
    if (s.objetivo) {
      const obj = document.createElement("span");
      obj.className = "sec-objetivo";
      obj.textContent = s.objetivo;
      li.append(obj);
    }
    lista.append(li);
  });
}

function resaltar(id) {
  const t = contenedor().querySelector(`[data-id="${CSS.escape(id)}"]`);
  if (!t) return;
  t.classList.remove("resaltada");
  void t.offsetWidth; // reinicia la animación
  t.classList.add("resaltada");
  t.scrollIntoView({ behavior: "smooth", block: "center" });
}

export function aplicar(msg) {
  switch (msg.tipo) {
    case "snapshot":
      pintarPlan(msg.plan, msg.seccion_actual);
      contenedor().replaceChildren(...msg.elementos.map((el) => renderizar(el, false)));
      break;
    case "plan":
      pintarPlan(msg.plan, msg.seccion_actual);
      break;
    case "elemento":
      ponerElemento(msg.elemento, true);
      break;
    case "resaltar":
      resaltar(msg.id);
      break;
    case "borrar":
      contenedor().querySelector(`[data-id="${CSS.escape(msg.id)}"]`)?.remove();
      break;
    case "limpiar":
      contenedor().replaceChildren();
      break;
  }
}
