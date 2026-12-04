// Cola de reproducción: frases (audio o speechSynthesis), dibujos sincronizados
// con el final de la frase anterior y muletillas.
const VIGILANCIA = {
  vozPorCaracter: 90,     // ms por carácter para una frase hablada
  vozBase: 3000,          // ms de margen para la voz del navegador
  audioMargen: 5000,      // ms extra sobre la duración conocida del audio
  audioSinDuracion: 30000, // ms si aún no se conoce la duración
  audioAtorado: 8000,     // ms sin avanzar tras "stalled" antes de usar la voz del navegador
};

function liberarAudio(a) {
  if (!a) return;
  a.onended = a.onerror = a.onabort = a.onstalled = a.onloadedmetadata = a.ontimeupdate = null;
  try { a.pause(); } catch (e) { /* nada */ }
  try { a.removeAttribute?.("src"); a.load?.(); } catch (e) { /* nada */ }
}

export class Reproductor {
  constructor({ aplicar, alEstado = () => {}, alFrase = () => {}, vigilancia = {} }) {
    this.aplicar = aplicar;
    this.alEstado = alEstado;
    this.alFrase = alFrase;
    this.vig = { ...VIGILANCIA, ...vigilancia };
    this.reiniciar();
  }

  // Estado de turno limpio (también al reconectar: el servidor pudo reiniciarse).
  reiniciar() {
    for (const it of this.cola || []) {
      if (it.tipo === "dibujo") {
        try { this.aplicar(it.mensaje); } catch (e) { console.error(e); }
      }
    }
    this.token = (this.token || 0) + 1;
    clearTimeout(this.vigilante);
    this.vigilante = null;
    liberarAudio(this.audio);
    this.audio = null;
    try { globalThis.speechSynthesis?.cancel(); } catch (e) { /* nada */ }
    this.turno = 0;
    this.cola = [];
    this.sonando = null;
    this.ultimaFrase = null;
    this.interrumpido = false;
    this.finDeTurno = true;
    this._estado("listo");
  }

  _estado(nuevo) {
    if (nuevo !== this.estado) {
      this.estado = nuevo;
      this.alEstado(nuevo);
    }
  }

  recibir(msg) {
    if (msg.tipo === "turno_inicio") {
      // Un turno menor que el actual significa que el servidor se reinició.
      if (msg.turno < this.turno) this.reiniciar();
      this.turno = msg.turno;
      this.interrumpido = false;
      this.finDeTurno = false;
      this.ultimaFrase = null;
      if (!this.sonando) this._estado("pensando");
      return;
    }
    const viejo = typeof msg.turno === "number" && msg.turno < this.turno;
    const rezagado = this.interrumpido && msg.turno <= this.turno;
    if (viejo || rezagado) {
      // Un dibujo tardío ya cuenta como enviado en el servidor: se aplica de una vez, no se pierde.
      if (msg.tipo === "dibujo") {
        try { this.aplicar(msg.mensaje); } catch (e) { console.error(e); }
      }
      return; // el resto (frases, muletillas, fin) de un turno viejo o interrumpido se ignora
    }
    if (typeof msg.turno === "number" && msg.turno > this.turno) {
      this.turno = msg.turno;
      this.interrumpido = false;
      this.finDeTurno = false;
    }
    switch (msg.tipo) {
      case "frase":
      case "dibujo":
        this.cola.push(msg);
        this._avanzar();
        break;
      case "muletilla":
        if (this.sonando || this.cola.length) return;
        this.cola.push(msg);
        this._avanzar();
        break;
      case "turno_fin":
        if (msg.interrumpido === true && msg.turno === this.turno) {
          this.interrumpir(); // otra pestaña interrumpió este turno: aquí también se calla
          break;
        }
        this.finDeTurno = true;
        if (!this.sonando && !this.cola.length) this._estado("listo");
        break;
    }
  }

  _avanzar() {
    if (this.sonando) return;
    while (this.cola.length) {
      const it = this.cola.shift();
      if (it.tipo === "dibujo") {
        try { this.aplicar(it.mensaje); } catch (e) { console.error(e); }
        continue;
      }
      this._reproducir(it);
      return;
    }
    this._estado(this.finDeTurno ? "listo" : "pensando");
  }

  _reproducir(it) {
    const esMuletilla = it.tipo === "muletilla";
    const token = ++this.token;
    this.sonando = it;
    if (!esMuletilla) this.ultimaFrase = it.texto;
    this._estado("hablando");
    this.alFrase(it.texto, esMuletilla);
    let hecho = false;
    let hablado = false;
    const vigilar = (ms, accion) => {
      clearTimeout(this.vigilante);
      this.vigilante = setTimeout(accion, ms);
    };
    const fin = () => {
      if (hecho || token !== this.token) return;
      hecho = true;
      clearTimeout(this.vigilante);
      this.vigilante = null;
      liberarAudio(this.audio);
      this.audio = null;
      this.sonando = null;
      clearTimeout(this._atorado);
      this._avanzar();
    };
    const hablar = () => {
      if (hablado || hecho || token !== this.token) return;
      hablado = true;
      liberarAudio(this.audio);
      this.audio = null;
      const ss = globalThis.speechSynthesis;
      if (esMuletilla || !ss || typeof SpeechSynthesisUtterance === "undefined") {
        fin();
        return;
      }
      try {
        const u = new SpeechSynthesisUtterance(it.voz ?? it.texto);
        u.lang = "es-MX";
        const voz = (ss.getVoices?.() || []).find(
          (v) => v.lang && v.lang.replace("_", "-").toLowerCase() === "es-mx");
        if (voz) u.voice = voz;
        u.onend = fin;
        u.onerror = fin;
        ss.cancel(); // limpia una cola atorada; nada nuestro está hablando
        ss.speak(u);
        vigilar(it.texto.length * this.vig.vozPorCaracter + this.vig.vozBase, () => {
          try { ss.cancel(); } catch (e) { /* nada */ }
          fin();
        });
      } catch (e) {
        console.error(e);
        fin();
      }
    };
    if (it.audio) {
      try {
        const a = new Audio(it.audio);
        this.audio = a;
        a.onended = fin;
        a.onerror = hablar;
        a.onabort = hablar;
        a.onloadedmetadata = () => {
          if (isFinite(a.duration) && a.duration > 0) {
            vigilar(a.duration * 1000 + this.vig.audioMargen, fin);
          }
        };
        a.ontimeupdate = () => {
          if (this._atorado) { clearTimeout(this._atorado); this._atorado = null; }
        };
        a.onstalled = () => {
          clearTimeout(this._atorado);
          this._atorado = setTimeout(hablar, this.vig.audioAtorado);
        };
        vigilar(this.vig.audioSinDuracion, fin);
        const p = a.play();
        if (p && p.catch) p.catch(hablar);
      } catch (e) {
        hablar();
      }
    } else {
      hablar();
    }
  }

  // Corta todo, aplica ya los dibujos pendientes y devuelve la última frase dicha.
  interrumpir() {
    this.token++;
    clearTimeout(this.vigilante);
    this.vigilante = null;
    clearTimeout(this._atorado);
    liberarAudio(this.audio);
    this.audio = null;
    try { globalThis.speechSynthesis?.cancel(); } catch (e) { /* nada */ }
    const pendientes = this.cola;
    this.cola = [];
    this.sonando = null;
    for (const it of pendientes) {
      if (it.tipo === "dibujo") {
        try { this.aplicar(it.mensaje); } catch (e) { console.error(e); }
      }
    }
    const ultima = this.ultimaFrase;
    this.ultimaFrase = null;
    this.interrumpido = true;
    this.finDeTurno = true;
    this._estado("listo");
    return ultima;
  }
}
