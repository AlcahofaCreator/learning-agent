// Cola de reproducción: frases (audio o speechSynthesis), dibujos sincronizados
// con el final de la frase anterior y muletillas.
export class Reproductor {
  constructor({ aplicar, alEstado = () => {}, alFrase = () => {} }) {
    this.aplicar = aplicar;
    this.alEstado = alEstado;
    this.alFrase = alFrase;
    this.turno = 0;
    this.cola = [];
    this.sonando = null;      // item que suena ahora
    this.token = 0;           // invalida callbacks viejos tras interrumpir
    this.audio = null;
    this.ultimaFrase = null;
    this.interrumpido = false;
    this.finDeTurno = true;
    this.estado = "listo";
  }

  _estado(nuevo) {
    if (nuevo !== this.estado) {
      this.estado = nuevo;
      this.alEstado(nuevo);
    }
  }

  recibir(msg) {
    if (typeof msg.turno === "number" && msg.turno < this.turno) return; // turno viejo
    if (msg.tipo === "turno_inicio") {
      this.turno = msg.turno;
      this.interrumpido = false;
      this.finDeTurno = false;
      this.ultimaFrase = null;
      if (!this.sonando) this._estado("pensando");
      return;
    }
    if (this.interrumpido && msg.turno <= this.turno) return; // rezagados tras interrumpir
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
    const fin = () => {
      if (hecho || token !== this.token) return;
      hecho = true;
      this.audio = null;
      this.sonando = null;
      this._avanzar();
    };
    const hablar = () => {
      if (hecho || token !== this.token) return;
      const ss = globalThis.speechSynthesis;
      if (esMuletilla || !ss || typeof SpeechSynthesisUtterance === "undefined") {
        fin();
        return;
      }
      try {
        const u = new SpeechSynthesisUtterance(it.texto);
        u.lang = "es-MX";
        const voz = (ss.getVoices?.() || []).find(
          (v) => v.lang && v.lang.replace("_", "-").toLowerCase() === "es-mx");
        if (voz) u.voice = voz;
        u.onend = fin;
        u.onerror = fin;
        ss.speak(u);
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
    if (this.audio) {
      this.audio.onended = null;
      this.audio.onerror = null;
      try { this.audio.pause(); } catch (e) { /* nada */ }
      this.audio = null;
    }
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
