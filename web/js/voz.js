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

  let rec = null;
  let presionado = false;
  let finales = "";
  let parcial = "";
  let bloqueado = false;

  const empezar = () => {
    if (presionado || bloqueado) return;
    presionado = true;
    finales = "";
    parcial = "";
    alEmpezar();
    const r = new API();
    rec = r;
    r.lang = "es-MX";
    r.continuous = true;
    r.interimResults = true;
    r.onresult = (e) => {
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
      presionado = false;
      alTerminar((finales + parcial).trim());
    };
    try {
      r.start();
    } catch (e) {
      rec = null;
      presionado = false;
      alTerminar("");
    }
  };

  const soltar = () => {
    if (!presionado) return;
    presionado = false;
    if (rec) { try { rec.stop(); } catch (e) { /* nada */ } }
  };

  const enCampoDeTexto = () => {
    const el = document.activeElement;
    if (!el) return false;
    return el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.isContentEditable;
  };

  window.addEventListener("keydown", (e) => {
    if (e.code !== "Space" || e.repeat || enCampoDeTexto()) return;
    e.preventDefault(); // evita desplazar la página o "hacer clic" en un botón enfocado
    empezar();
  });
  window.addEventListener("keyup", (e) => {
    if (e.code !== "Space" || enCampoDeTexto()) return;
    e.preventDefault();
    soltar();
  });
  boton.addEventListener("pointerdown", (e) => { e.preventDefault(); empezar(); });
  boton.addEventListener("pointerup", soltar);
  boton.addEventListener("pointerleave", soltar);
  boton.addEventListener("pointercancel", soltar);
  return { activo: true };
}
