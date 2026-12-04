// Reconocimiento de voz de "mantener para hablar" (Espacio o botón).
export function iniciarVoz({ boton, alEmpezar, alParcial, alTerminar }) {
  const API = window.SpeechRecognition || window.webkitSpeechRecognition;
  const desactivar = (texto) => {
    boton.disabled = true;
    boton.setAttribute("aria-disabled", "true");
    boton.textContent = texto;
  };
  if (!API) {
    desactivar("Voz no disponible en este navegador; escribe tu mensaje");
    return { activo: false };
  }

  let rec = null;        // reconocedor en curso (hasta su onend)
  let sostenido = false; // la tecla o el botón siguen presionados
  let viaEspacio = false;
  let bloqueado = false;

  const arrancar = () => {
    if (rec || !sostenido || bloqueado) return;
    // Cada reconocedor lleva su propio texto: un onend tardío no pisa al siguiente.
    let finales = "";
    let parcial = "";
    const r = new API();
    rec = r;
    r.lang = "es-MX";
    r.continuous = true;
    r.interimResults = true;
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
      alParcial((finales + parcial).trim());
    };
    r.onerror = (e) => {
      if (e.error === "not-allowed" || e.error === "service-not-allowed") {
        bloqueado = true;
        desactivar("Sin permiso de micrófono; escribe tu mensaje");
      }
    };
    r.onend = () => {
      if (rec === r) rec = null;
      alTerminar((finales + parcial).trim());
      arrancar(); // si volvió a presionar mientras terminaba el anterior
    };
    alEmpezar();
    try {
      r.start();
    } catch (e) {
      rec = null;
      alTerminar("");
    }
  };

  const presionar = (porEspacio) => {
    if (sostenido) return;
    sostenido = true;
    viaEspacio = porEspacio;
    arrancar();
  };

  const soltar = () => {
    if (!sostenido) return;
    sostenido = false;
    viaEspacio = false;
    if (rec) { try { rec.stop(); } catch (e) { /* nada */ } }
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
