// WebSocket con reconexión (espera creciente 0.5 s → máx. 5 s).
export function conectar(onMensaje, onEstado) {
  let espera = 500;
  const abrir = () => {
    const ws = new WebSocket(`ws://${location.host}/ws`);
    ws.onopen = () => { espera = 500; onEstado(true); };
    ws.onmessage = (e) => onMensaje(JSON.parse(e.data));
    ws.onclose = () => {
      onEstado(false);
      setTimeout(abrir, espera);
      espera = Math.min(espera * 2, 5000);
    };
    ws.onerror = () => ws.close();
  };
  abrir();
}
