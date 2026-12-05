// Reconocimiento de voz de "mantener para hablar" (Espacio o botón).
// Una pulsación lógica = un alEmpezar y un alTerminar(textoTotal) al soltar.
// Si el navegador corta el reconocedor con la tecla aún presionada, se reinicia
// en silencio y se sigue acumulando el texto.
const MAX_REINICIOS = 5;

export function iniciarVoz({ boton, alEmpezar, alParcial, alTerminar, alError = () => {}, alDesactivar = () => {} }) {
  const API = window.SpeechRecognition || window.webkitSpeechRecognition;
  // El texto va en su <span> para no borrar el ícono del micrófono; el detalle, en el tooltip.
  const desactivar = (texto, detalle) => {
    boton.disabled = true;
    boton.setAttribute("aria-disabled", "true");
    (boton.querySelector(".boton-voz-texto") || boton).textContent = texto;
    boton.title = detalle;
    alDesactivar();
  };
  if (!API) {
    desactivar("Sin voz en este navegador", "Voz no disponible en este navegador; escribe tu mensaje con el botón de teclado");
    return { activo: false };
  }

  let rec = null;          // reconocedor en curso
  let actual = null;       // pulsación en curso: { acumulado, reinicios, liberada, esperando }
  let sostenido = false;   // la tecla o el botón siguen presionados
  let viaEspacio = false;
  let pendiente = false;   // se volvió a presionar mientras terminaba la pulsación anterior
  let bloqueado = false;

  const terminar = (p) => {
    if (actual !== p) return;
    actual = null;
    alTerminar(p.acumulado.trim());
    if (pendiente) {
      pendiente = false;
      if (sostenido) iniciar();
    }
  };

  const arrancar = (p) => {
    let finales = "";
    let parcial = "";
    let fatal = false;
    const r = new API();
    rec = r;
    r.lang = "es-MX";
    r.continuous = true;
    r.interimResults = true;
    const total = () => `${p.acumulado} ${finales} ${parcial}`.replace(/\s+/g, " ").trim();
    r.onresult = (e) => {
      if (rec !== r) return;
      let fin = "";
      let par = "";
      for (let i = 0; i < e.results.length; i++) {
        const res = e.results[i];
        if (res.isFinal) fin += res[0].transcript;
        else par += res[0].transcript;
      }
      finales = fin;
      parcial = par;
      alParcial(total());
    };
    r.onerror = (e) => {
      if (e.error === "no-speech" || e.error === "aborted") return; // se reinicia
      fatal = true;
      if (e.error === "not-allowed" || e.error === "service-not-allowed") {
        bloqueado = true;
        desactivar("Sin permiso de micrófono", "Sin permiso de micrófono; escribe tu mensaje con el botón de teclado");
      } else {
        alError(`No pude usar el micrófono (error: ${e.error}). Escribe tu mensaje o vuelve a intentar.`);
      }
    };
    r.onend = () => {
      if (rec === r) rec = null;
      p.acumulado = total();
      if (p.liberada) { terminar(p); return; }
      if (!fatal && p.reinicios < MAX_REINICIOS) {
        p.reinicios++;
        arrancar(p); // corte del navegador con la tecla presionada: seguir en silencio
        return;
      }
      if (!fatal) alError("El reconocimiento de voz se detuvo; suelta para enviar lo que alcancé a oír.");
      p.esperando = true; // se entrega al soltar
    };
    try {
      r.start();
    } catch (e) {
      rec = null;
      fatal = true;
      p.esperando = true;
      alError("No pude usar el micrófono. Escribe tu mensaje o vuelve a intentar.");
    }
  };

  const iniciar = () => {
    if (bloqueado) return;
    const p = { acumulado: "", reinicios: 0, liberada: false, esperando: false };
    actual = p;
    alEmpezar();
    arrancar(p);
  };

  const presionar = (porEspacio) => {
    if (sostenido) return;
    sostenido = true;
    viaEspacio = porEspacio;
    if (actual) { pendiente = true; return; } // espera a que termine la anterior
    iniciar();
  };

  const soltar = () => {
    if (!sostenido) return;
    sostenido = false;
    viaEspacio = false;
    pendiente = false;
    const p = actual;
    if (!p) return;
    p.liberada = true;
    if (rec) { try { rec.stop(); } catch (e) { /* nada */ } }
    else if (p.esperando) terminar(p);
  };

  const focoQueUsaEspacio = () => {
    const el = document.activeElement;
    if (!el || el === boton) return false;
    const t = el.tagName;
    return t === "INPUT" || t === "TEXTAREA" || t === "SELECT" || t === "BUTTON" || t === "A" || el.isContentEditable;
  };

  window.addEventListener("keydown", (e) => {
    if (e.code !== "Space" || e.repeat || focoQueUsaEspacio()) return;
    e.preventDefault();
    presionar(true);
  });
  window.addEventListener("keyup", (e) => {
    // Termina una pulsación de Espacio aunque el foco haya cambiado a mitad.
    if (e.code !== "Space" || !(sostenido && viaEspacio)) return;
    e.preventDefault();
    soltar();
  });
  window.addEventListener("blur", soltar);
  document.addEventListener("visibilitychange", () => { if (document.hidden) soltar(); });

  const primario = (e) => e.button === 0 && e.isPrimary !== false;
  boton.addEventListener("pointerdown", (e) => {
    if (!primario(e)) return;
    e.preventDefault();
    presionar(false);
  });
  boton.addEventListener("pointerup", (e) => { if (primario(e)) soltar(); });
  boton.addEventListener("pointerleave", soltar);
  boton.addEventListener("pointercancel", soltar);
  return { activo: true };
}
