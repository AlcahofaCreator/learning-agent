// Pizarrón 2D: el acomodo de las tarjetas (función pura, sin DOM) y la cámara
// (mover, zoom, seguir al tutor). Las tarjetas viven en un "mundo" con posición
// absoluta; la cámara mueve el mundo con `transform: translate() scale()`.
//
// Plotly dentro del mundo escalado (plotly.js 2.35):
// - Las tarjetas miden lo mismo con cualquier zoom (el transform no cambia el tamaño
//   de diseño), así que no hace falta llamar a `Plotly.Plots.resize` al hacer zoom.
// - Gráficas 2D: Plotly recalcula la inversa del transform de sus ancestros en cada
//   hover/arrastre (`_calcInverseTransform`), así que el hover es exacto a escala 1 y
//   debería seguir alineado con otro zoom.
// - Gráficas 3D (WebGL): el giro funciona con cualquier zoom (usa desplazamientos
//   relativos del ratón); a escala 1 el hover y el giro son exactos, pero con zoom
//   distinto de 1 la etiqueta de hover puede quedar desalineada del punto. Es una
//   limitación conocida; la cámara vuelve a escala 1 al enfocar si el elemento cabe.

export const SEPARACION = 28; // px entre tarjetas; igual a la cuadrícula del fondo
const EPS = 0.5;

// Rectángulo que contiene a todos los de la lista.
function unir(rects) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const r of rects) {
    x0 = Math.min(x0, r.x); y0 = Math.min(y0, r.y);
    x1 = Math.max(x1, r.x + r.w); y1 = Math.max(y1, r.y + r.h);
  }
  return { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
}

// Acomodo determinista. `elementos`: lista ordenada (orden del snapshot) de
// {id, w, h, posicion, grupo} con posicion = {relativo_a, lado: "derecha" | "abajo"} | null.
// Devuelve {id: {x, y, w, h}} en coordenadas del mundo (px a escala 1).
//
// Cada grupo es un bloque: sus tarjetas se acomodan entre sí y luego el bloque se coloca
// como si fuera una sola, en el lugar de la primera. Así nada ajeno queda en medio.
export function acomodar(elementos, altoUtil, separacion = SEPARACION) {
  const bloques = new Map(); // clave -> tarjetas; una sin grupo es un bloque de una
  const claveDe = new Map(); // id -> clave de su bloque
  for (const e of elementos) {
    if (!e || e.id == null || claveDe.has(e.id)) continue;
    const clave = e.grupo ? `grupo ${e.grupo}` : `tarjeta ${e.id}`;
    claveDe.set(e.id, clave);
    if (!bloques.has(clave)) bloques.set(clave, []);
    bloques.get(clave).push(e);
  }
  const adentro = new Map(); // clave -> {id: rect dentro del bloque}
  const items = [];
  for (const [clave, tarjetas] of bloques) {
    // Las posiciones hacia fuera del grupo no existen aquí: cuentan como sin posición.
    const pos = colocarEnOrden(tarjetas, altoUtil, separacion);
    adentro.set(clave, pos);
    const { w, h } = unir(Object.values(pos));
    // Hacia fuera manda la posición de la primera, respecto al bloque entero del referido.
    const p = tarjetas[0].posicion;
    const ref = p ? claveDe.get(p.relativo_a) : null;
    items.push({ id: clave, w, h, posicion: ref && ref !== clave ? { relativo_a: ref, lado: p.lado } : null });
  }
  const afuera = colocarEnOrden(items, altoUtil, separacion);
  const final = {};
  for (const [id, clave] of claveDe) {
    const r = adentro.get(clave)[id];
    final[id] = { ...r, x: afuera[clave].x + r.x, y: afuera[clave].y + r.y };
  }
  return final;
}

// En columnas, de arriba abajo; los que tienen posición, junto a su referencia.
function colocarEnOrden(elementos, altoUtil, separacion) {
  const sep = separacion;
  const porId = new Map();
  for (const e of elementos) if (e && e.id != null && !porId.has(e.id)) porId.set(e.id, e);
  const pos = {};
  const puestos = [];
  let columna = null; // {x, ultimo: rect}: dónde cae el siguiente sin posición
  let derechaMax = 0;

  const tamano = (v) => (Number.isFinite(v) && v > 0 ? v : 0);

  // Primer hueco libre en esa x, bajando desde y (nunca sube).
  function bajar(x, y, w, h) {
    for (let vuelta = 0; vuelta <= puestos.length; vuelta++) {
      let fondo = null;
      for (const r of puestos) {
        const chocaX = x < r.x + r.w + sep - EPS && r.x < x + w + sep - EPS;
        const chocaY = y < r.y + r.h + sep - EPS && r.y < y + h + sep - EPS;
        if (chocaX && chocaY) fondo = Math.max(fondo ?? -Infinity, r.y + r.h + sep);
      }
      if (fondo == null) return y;
      y = fondo;
    }
    return y;
  }

  // `visitando` evita la recursión infinita si llegara un ciclo (el servidor los rechaza).
  function colocar(e, visitando) {
    if (pos[e.id]) return true;
    if (visitando.has(e.id)) return false;
    visitando.add(e.id);
    const w = tamano(e.w);
    const h = tamano(e.h);
    const p = e.posicion;
    let ref = null;
    if (p && (p.lado === "derecha" || p.lado === "abajo") && p.relativo_a !== e.id && porId.has(p.relativo_a)) {
      // Referencia hacia adelante (un reemplazo conserva su lugar en el orden): se coloca
      // primero el referido. Referencia inexistente (borrado): como si no tuviera posición.
      if (colocar(porId.get(p.relativo_a), visitando)) ref = pos[p.relativo_a];
    }
    let x;
    let y;
    let auto = false;
    if (ref) {
      if (p.lado === "derecha") { x = ref.x + ref.w + sep; y = ref.y; }
      else { x = ref.x; y = ref.y + ref.h + sep; }
    } else if (!columna) {
      x = 0; y = 0;
    } else {
      auto = true;
      x = columna.x;
      y = columna.ultimo.y + columna.ultimo.h + sep;
      if (y + h > altoUtil) { x = derechaMax + sep; y = 0; } // columna nueva, arriba
    }
    y = bajar(x, y, w, h);
    // Si al bajar por un choque ya no cabe, también abre columna nueva (una sola vez: a la
    // derecha de todo no hay nada con qué chocar). Solo para los que no tienen posición:
    // "junto a" y "debajo de" se quedan junto a su referencia.
    if (auto && y > 0 && y + h > altoUtil) {
      x = derechaMax + sep;
      y = bajar(x, 0, w, h);
    }
    const r = { x, y, w, h };
    pos[e.id] = r;
    puestos.push(r);
    derechaMax = Math.max(derechaMax, x + w);
    columna = { x, ultimo: r };
    return true;
  }

  for (const e of porId.values()) colocar(e, new Set());
  return pos;
}

// ---------------------------------------------------------------- cámara (DOM)

// Márgenes de la cámara sin `cubiertas` (fijos). Con `cubiertas`, arriba y abajo salen de
// las burbujas que tapan el tablero (ver _margenes) y los lados quedan en LADO.
const MARGEN = { arriba: 32, derecha: 32, abajo: 88, izquierda: 32 };
const LADO = 32;
const AIRE = 16; // entre una burbuja y lo que la cámara encuadra
const ESCALA_MIN = 0.2;
const ESCALA_MAX = 2.5;
const PASO_ZOOM = 1.25;
const DURACION_MS = 450;
const CUADRO = 28; // tamaño de la cuadrícula del fondo (estilos.css)
const ALTO_POR_OMISION = 640;

const limitar = (s) => Math.min(ESCALA_MAX, Math.max(ESCALA_MIN, s));
const suave = (k) => (k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2);
const sinMovimiento = () => globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
const cuadro = (frame) => new Promise((r) => requestAnimationFrame(() => r(frame)));
const claveRect = (r) => (r ? `${r.x},${r.y},${r.w},${r.h}` : "");
const claveMargen = (m) => `${m.arriba},${m.derecha},${m.abajo},${m.izquierda}`;
const mismaCam = (a, b) => a && b && Math.abs(a.x - b.x) < 0.5 && Math.abs(a.y - b.y) < 0.5 && Math.abs(a.s - b.s) < 1e-4;

export class Lienzo {
  // `cubiertas`: elementos que flotan sobre la vista (las burbujas de vidrio). La cámara
  // encuadra en el espacio libre entre las de arriba y las de abajo.
  constructor({ vista, mundo, acercar, alejar, verTodo, volver, nivel, cubiertas = null }) {
    this.vista = vista;
    this.cubiertas = cubiertas && cubiertas.length ? [...cubiertas] : null;
    this.mundo = mundo;
    this.botonVolver = volver;
    this.nivel = nivel;
    this.rects = new Map();
    this.grupos = new Map(); // id -> grupo, de las tarjetas que tienen uno
    this.observados = new Set();
    this.altoUtil = 0;
    this.siguiendo = true;
    this.ultimo = null;    // lo último que puso o resaltó el tutor
    this.enfocado = null;  // {id, clave}: lo que la cámara centró por última vez
    this.pedido = 0;       // solo el enfoque más reciente se ejecuta
    this.raf = 0;
    this.arrastre = null;
    this.presionados = new Set(); // punteros apretados dentro del pizarrón (p. ej. girando un 3D)
    this.pendiente = null;        // centrado pospuesto hasta que se suelten
    this.cam = this._origen();

    this.obs = new ResizeObserver(() => this.acomodar());
    // Si cambia el tamaño de la vista (la ventana): si hay un centrado en curso se redirige
    // suave al nuevo destino; si no, se ajusta de inmediato.
    this.obsVista = new ResizeObserver(() => {
      if (this.siguiendo && this.enfocado) this._centrar(this.enfocado.id, this.raf !== 0);
      else this._pintar();
    });
    this.obsVista.observe(vista);
    // Si una burbuja cambia de tamaño (un aviso, subtítulos de 2 líneas, la caja de texto)
    // y con eso cambian los márgenes, lo enfocado se recentra con animación para que no
    // quede debajo; si ya va en camino al mismo destino, no se reinicia.
    if (this.cubiertas) {
      this.margenVisto = claveMargen(this._margenes());
      this.obsCubiertas = new ResizeObserver(() => {
        const clave = claveMargen(this._margenes());
        if (clave === this.margenVisto) return;
        this.margenVisto = clave;
        if (this.siguiendo && this.enfocado) this._centrar(this.enfocado.id, true);
      });
      for (const c of this.cubiertas) this.obsCubiertas.observe(c);
    }

    acercar.addEventListener("click", () => this._zoomBoton(PASO_ZOOM));
    alejar.addEventListener("click", () => this._zoomBoton(1 / PASO_ZOOM));
    verTodo.addEventListener("click", () => this.verTodo());
    volver.addEventListener("click", () => this.volver());
    this._eventos();
    this._pintar();
  }

  // --- acomodo -------------------------------------------------------------

  _tarjetas() {
    return [...this.mundo.children].filter((t) => t.classList.contains("tarjeta"));
  }

  _medirAlto() {
    // La altura útil se mide al cargar (y tras limpiar), no en cada cambio de ventana:
    // así el acomodo no se reordena solo mientras el estudiante mira.
    if (this.altoUtil > 0) return this.altoUtil;
    // Si la primera medida sale muy chica, se guarda la de omisión: así los acomodos
    // siguientes no reordenan las columnas.
    const m = this._margenes();
    const alto = this.vista.clientHeight - m.arriba - m.abajo; // entre las burbujas de arriba y las de abajo
    this.altoUtil = alto >= 240 ? alto : ALTO_POR_OMISION;
    return this.altoUtil;
  }

  acomodar() {
    const tarjetas = this._tarjetas();
    const items = tarjetas.map((t) => ({
      id: t.dataset.id,
      w: t.offsetWidth,
      h: t.offsetHeight,
      posicion: t.dataset.relativoA ? { relativo_a: t.dataset.relativoA, lado: t.dataset.lado } : null,
      grupo: t.dataset.grupo || null,
    }));
    const pos = acomodar(items, this._medirAlto(), SEPARACION);
    this.rects = new Map();
    this.grupos = new Map(items.filter((i) => i.grupo).map((i) => [i.id, i.grupo]));
    const nuevas = [];
    for (const t of tarjetas) {
      const r = pos[t.dataset.id];
      if (!r) continue;
      this.rects.set(t.dataset.id, r);
      t.style.left = `${r.x}px`;
      t.style.top = `${r.y}px`;
      if (!t.classList.contains("colocada")) nuevas.push(t);
    }
    // Una tarjeta nueva (o reemplazada) aparece directo en su lugar: la transición de
    // left/top solo se activa después de su primera posición, para los reacomodos.
    if (nuevas.length) {
      void this.mundo.offsetWidth; // fija left/top antes de activar la transición
      for (const t of nuevas) t.classList.add("colocada");
    }
    // Observa las tarjetas nuevas y suelta las que ya no están.
    const vivas = new Set(tarjetas);
    for (const t of this.observados) if (!vivas.has(t)) { this.obs.unobserve(t); this.observados.delete(t); }
    for (const t of tarjetas) if (!this.observados.has(t)) { this.obs.observe(t); this.observados.add(t); }
    // Si lo enfocado cambió de tamaño o de lugar (Plotly que termina, fuentes), se vuelve a centrar.
    if (this.siguiendo && this.enfocado) {
      const r = this._rectDe(this.enfocado.id);
      if (r && claveRect(r) !== this.enfocado.clave) this._centrar(this.enfocado.id, true);
    }
  }

  // --- seguir al tutor -----------------------------------------------------

  // Centra `id` cuando `listo` se cumpla (fin del dibujo) y el acomodo se asiente.
  enfocar(id, listo = Promise.resolve(), { instantaneo = false } = {}) {
    this.ultimo = id;
    const pedido = ++this.pedido;
    Promise.resolve(listo)
      .catch(() => {})
      .then(() => cuadro())
      .then(() => {
        if (pedido !== this.pedido || !this.siguiendo) return;
        this.acomodar();
        this._centrar(id, !instantaneo);
      });
  }

  reiniciar() {
    cancelAnimationFrame(this.raf);
    this.raf = 0;
    this.pedido++;
    this.rects = new Map();
    this.grupos = new Map();
    for (const t of this.observados) this.obs.unobserve(t);
    this.observados.clear();
    this.ultimo = null;
    this.enfocado = null;
    this.pendiente = null;
    this.altoUtil = 0;
    this._seguir(true);
    this.cam = this._origen();
    this._pintar();
  }

  volver() {
    this._seguir(true);
    const id = this.rects.has(this.ultimo) ? this.ultimo : this._tarjetas().at(-1)?.dataset.id;
    if (id) this._centrar(id, true);
    else this._animar(this._origen());
  }

  verTodo() {
    this._pausar();
    if (!this.rects.size) { this._animar(this._origen()); return; }
    this._animar(this._encuadre(unir(this.rects.values())));
  }

  _seguir(si) {
    this.siguiendo = si;
    this.botonVolver.hidden = si;
  }

  _pausar() {
    this.pedido++; // los enfoques pendientes ya no mueven la cámara
    this.pendiente = null;
    cancelAnimationFrame(this.raf);
    this.raf = 0;
    if (this.siguiendo) this._seguir(false);
  }

  // --- cámara --------------------------------------------------------------

  // Márgenes de la vista que quedan libres de burbujas (px). Arriba: el borde inferior de
  // las burbujas de la mitad superior + AIRE; abajo: lo que ocupan las de la mitad inferior
  // + AIRE. Las ocultas (aviso cerrado, "Volver a lo último" sin pausa) no cuentan.
  _margenes() {
    if (!this.cubiertas) return MARGEN;
    const caja = this.vista.getBoundingClientRect();
    const mitad = caja.top + caja.height / 2;
    let arriba = LADO;
    let abajo = LADO;
    for (const c of this.cubiertas) {
      const r = c.getBoundingClientRect();
      if (!r.width || !r.height) continue;
      if (r.top + r.height / 2 < mitad) arriba = Math.max(arriba, r.bottom - caja.top + AIRE);
      else abajo = Math.max(abajo, caja.bottom - r.top + AIRE);
    }
    return { arriba: Math.round(arriba), derecha: LADO, abajo: Math.round(abajo), izquierda: LADO };
  }

  _origen() {
    const m = this._margenes();
    return { x: m.izquierda, y: m.arriba, s: 1 };
  }

  // Cámara que muestra `r` completo y centrado en el espacio libre: escala 1 si cabe; si
  // no, lo justo menos.
  _encuadre(r) {
    const m = this._margenes();
    const W = this.vista.clientWidth;
    const H = this.vista.clientHeight;
    const aw = Math.max(80, W - m.izquierda - m.derecha);
    const ah = Math.max(80, H - m.arriba - m.abajo);
    const s = limitar(Math.min(1, aw / (r.w || 1), ah / (r.h || 1)));
    const cx = m.izquierda + aw / 2;
    const cy = m.arriba + ah / 2;
    return { s, x: cx - (r.x + r.w / 2) * s, y: cy - (r.y + r.h / 2) * s };
  }

  // Lo que se encuadra al enfocar `id`: su grupo completo o, si no tiene, la tarjeta sola.
  _rectDe(id) {
    const grupo = this.grupos.get(id);
    if (!grupo || !this.rects.has(id)) return this.rects.get(id);
    return unir([...this.rects].filter(([otro]) => this.grupos.get(otro) === grupo).map(([, r]) => r));
  }

  _centrar(id, animado) {
    if (this.presionados.size) { this.pendiente = id; return; } // no mover bajo el puntero
    const r = this._rectDe(id);
    if (!r) return;
    this.enfocado = { id, clave: claveRect(r) };
    const destino = this._encuadre(r);
    if (animado) {
      if (mismaCam(this.raf ? this.destino : this.cam, destino)) return; // ya está o ya va
      this._animar(destino);
    }
    else { cancelAnimationFrame(this.raf); this.raf = 0; this.cam = destino; this._pintar(); }
  }

  // Transición suave: interpola el punto del mundo en el centro de la vista y la escala
  // en logaritmo, para que el zoom no "se desvíe" a medio camino.
  _animar(destino, ms = DURACION_MS) {
    cancelAnimationFrame(this.raf);
    this.raf = 0;
    this.destino = destino;
    if (ms <= 0 || sinMovimiento()) { this.cam = destino; this._pintar(); return; }
    const W = this.vista.clientWidth / 2;
    const H = this.vista.clientHeight / 2;
    const a = this.cam;
    const c0 = { x: (W - a.x) / a.s, y: (H - a.y) / a.s };
    const c1 = { x: (W - destino.x) / destino.s, y: (H - destino.y) / destino.s };
    const l0 = Math.log(a.s);
    const l1 = Math.log(destino.s);
    const t0 = performance.now();
    const paso = (t) => {
      const k = Math.min(1, (t - t0) / ms);
      const e = suave(k);
      const s = Math.exp(l0 + (l1 - l0) * e);
      this.cam = { s, x: W - (c0.x + (c1.x - c0.x) * e) * s, y: H - (c0.y + (c1.y - c0.y) * e) * s };
      if (k >= 1) { this.cam = destino; this.raf = 0; }
      else this.raf = requestAnimationFrame(paso);
      this._pintar();
    };
    this.raf = requestAnimationFrame(paso);
  }

  _pintar() {
    // En reposo a escala 1, píxeles enteros: el texto se ve nítido.
    if (!this.raf && this.cam.s === 1) this.cam = { s: 1, x: Math.round(this.cam.x), y: Math.round(this.cam.y) };
    const { x, y, s } = this.cam;
    this.mundo.style.transform = `translate(${x}px, ${y}px) scale(${s})`;
    // La cuadrícula se mueve y escala con el mundo.
    this.vista.style.backgroundPosition = `${x}px ${y}px`;
    this.vista.style.backgroundSize = `${CUADRO * s}px ${CUADRO * s}px`;
    if (this.nivel) this.nivel.textContent = `${Math.round(s * 100)} %`;
  }

  // Zoom alrededor de un punto de la vista (px relativos a la vista).
  _zoomEn(factor, px, py, base = this.cam) {
    const { x, y, s } = base;
    const s2 = limitar(s * factor);
    const k = s2 / s;
    return { s: s2, x: px - (px - x) * k, y: py - (py - y) * k };
  }

  _zoomBoton(factor) {
    const base = this.raf ? this.destino : this.cam; // dos clics seguidos se acumulan
    this._pausar();
    this._animar(this._zoomEn(factor, this.vista.clientWidth / 2, this.vista.clientHeight / 2, base), 200);
  }

  _mover(dx, dy) {
    this._pausar();
    this.cam = { ...this.cam, x: this.cam.x + dx, y: this.cam.y + dy };
    this._pintar();
  }

  // --- controles -----------------------------------------------------------

  _eventos() {
    const v = this.vista;
    // Mientras haya un puntero apretado en el pizarrón (girar un 3D, seleccionar texto,
    // arrastrar) la cámara no se mueve sola; al soltar se hace el centrado pendiente.
    // Fase de captura y en window: Plotly no puede ocultarnos estos eventos.
    v.addEventListener("pointerdown", (e) => this.presionados.add(e.pointerId), true);
    const liberar = (id) => {
      if (!this.presionados.delete(id) || this.presionados.size) return;
      const id2 = this.pendiente;
      this.pendiente = null;
      if (id2 && this.siguiendo) this._centrar(id2, true);
    };
    window.addEventListener("pointerup", (e) => liberar(e.pointerId), true);
    window.addEventListener("pointercancel", (e) => liberar(e.pointerId), true);
    window.addEventListener("pointermove", (e) => {
      if (e.buttons === 0 && this.presionados.has(e.pointerId)) liberar(e.pointerId); // se soltó fuera
    }, true);
    window.addEventListener("blur", () => { for (const id of [...this.presionados]) liberar(id); });
    // Arrastrar el fondo (o una tarjeta) mueve el pizarrón. Nunca dentro de una gráfica:
    // ahí el arrastre es de Plotly (zoom 2D, giro 3D).
    v.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 || this.arrastre) return;
      const t = e.target;
      if (t.closest(".lienzo, .burbuja, button, input, a")) return; // las burbujas no son hijas, por si acaso
      if (t.closest(".katex, .pasos li, .error-latex")) return; // texto seleccionable (copiar fórmulas)
      const kd = t.closest(".katex-display");
      if (kd && kd.scrollWidth > kd.clientWidth + 1) return; // fórmula con barra de desplazamiento
      this.arrastre = { id: e.pointerId, x0: e.clientX, y0: e.clientY, cx: this.cam.x, cy: this.cam.y, movido: false };
      // Sin preventDefault: un clic en el pizarrón debe quitarle el foco a la caja de texto
      // para que Espacio vuelva a ser "hablar". El fondo no se selecciona (CSS).
      v.setPointerCapture(e.pointerId);
    });
    v.addEventListener("pointermove", (e) => {
      const a = this.arrastre;
      if (!a || a.id !== e.pointerId) return;
      const dx = e.clientX - a.x0;
      const dy = e.clientY - a.y0;
      if (!a.movido) {
        if (Math.hypot(dx, dy) < 4) return; // un clic no pausa el seguimiento
        a.movido = true;
        this._pausar();
        v.classList.add("arrastrando");
        // La cámara pudo moverse sola desde el pointerdown: se toma la base de ahora.
        Object.assign(a, { x0: e.clientX, y0: e.clientY, cx: this.cam.x, cy: this.cam.y });
        return;
      }
      this.cam = { ...this.cam, x: a.cx + dx, y: a.cy + dy };
      this._pintar();
    });
    const soltar = (e) => {
      if (!this.arrastre || this.arrastre.id !== e.pointerId) return;
      this.arrastre = null;
      v.classList.remove("arrastrando");
      if (v.hasPointerCapture?.(e.pointerId)) v.releasePointerCapture(e.pointerId);
    };
    v.addEventListener("pointerup", soltar);
    v.addEventListener("pointercancel", soltar);
    v.addEventListener("lostpointercapture", soltar);

    const escalaDelta = (e) => (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? v.clientHeight : 1);
    // Ctrl + rueda (o pellizco del trackpad, que Chrome manda así) = zoom del pizarrón en el
    // cursor. En fase de captura y sin propagarse: sobre una gráfica, Plotly no hace zoom también.
    v.addEventListener("wheel", (e) => {
      if (!e.ctrlKey) return;
      e.preventDefault();
      e.stopPropagation();
      const caja = v.getBoundingClientRect();
      const factor = Math.exp(-e.deltaY * escalaDelta(e) * 0.0025);
      this._pausar();
      this.cam = this._zoomEn(factor, e.clientX - caja.left, e.clientY - caja.top);
      this._pintar();
    }, { passive: false, capture: true });
    // La rueda sola desplaza; en una gráfica 3D es el zoom de la escena de Plotly.
    v.addEventListener("wheel", (e) => {
      if (e.ctrlKey || e.target.closest(".lienzo.alto")) return;
      e.preventDefault();
      let dx = e.deltaX * escalaDelta(e);
      let dy = e.deltaY * escalaDelta(e);
      if (e.shiftKey && !dx) { dx = dy; dy = 0; }
      this._mover(-dx, -dy);
    }, { passive: false });

    // Atajos (Espacio queda libre: es "toca para hablar").
    document.addEventListener("keydown", (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented) return;
      if (e.target?.closest?.("input, textarea, select, [contenteditable]")) return;
      const paso = 80;
      switch (e.key) {
        case "+": case "=": this._zoomBoton(PASO_ZOOM); break;
        case "-": case "_": this._zoomBoton(1 / PASO_ZOOM); break;
        case "0": this.verTodo(); break;
        case "Home": this.volver(); break;
        case "ArrowLeft": this._mover(paso, 0); break;
        case "ArrowRight": this._mover(-paso, 0); break;
        case "ArrowUp": this._mover(0, paso); break;
        case "ArrowDown": this._mover(0, -paso); break;
        default: return;
      }
      e.preventDefault();
    });
  }
}
