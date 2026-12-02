import { conectar } from "./conexion.js";
import { aplicar } from "./pizarron.js";

const estado = document.getElementById("estado");

function cuandoListo(fn) {
  // KaTeX y Plotly se cargan con `defer`; esperamos a que existan.
  if (window.katex && window.Plotly) fn();
  else setTimeout(() => cuandoListo(fn), 50);
}

cuandoListo(() =>
  conectar(aplicar, (ok) => {
    estado.textContent = ok ? "Conectado" : "Reconectando…";
    estado.classList.toggle("conectado", ok);
    estado.classList.toggle("desconectado", !ok);
  })
);
