// Tema claro/oscuro. El atributo data-tema ya lo puso el script de <head> antes de pintar.
const CLAVE = "tema";

export function temaActual() {
  return document.documentElement.dataset.tema === "oscuro" ? "oscuro" : "claro";
}

// El botón es un ícono (luna en oscuro, sol en claro; el CSS los cambia según data-tema):
// aquí solo se pone lo que hace al tocarlo, para lectores de pantalla y como tooltip.
function pintarBoton(boton) {
  const etiqueta = temaActual() === "oscuro" ? "Cambiar a modo claro" : "Cambiar a modo oscuro";
  boton.setAttribute("aria-label", etiqueta);
  boton.title = etiqueta;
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
