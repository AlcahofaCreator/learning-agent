// Tema claro/oscuro. El atributo data-tema ya lo puso el script de <head> antes de pintar.
const CLAVE = "tema";

export function temaActual() {
  return document.documentElement.dataset.tema === "oscuro" ? "oscuro" : "claro";
}

function pintarBoton(boton) {
  const oscuro = temaActual() === "oscuro";
  boton.textContent = oscuro ? "Modo claro" : "Modo oscuro";
  boton.setAttribute("aria-pressed", String(oscuro));
}

export function iniciarTema(boton) {
  pintarBoton(boton);
  boton.addEventListener("click", () => {
    const nuevo = temaActual() === "oscuro" ? "claro" : "oscuro";
    document.documentElement.dataset.tema = nuevo;
    try { localStorage.setItem(CLAVE, nuevo); } catch { /* sin almacenamiento: solo dura esta visita */ }
    pintarBoton(boton);
    document.dispatchEvent(new CustomEvent("tema-cambiado", { detail: nuevo }));
  });
}
