// WebSocket con reconexión (espera creciente 0.5 s → máx. 5 s).
// Devuelve { enviar(obj) }: manda JSON si el socket está abierto.
export function conectar(onMensaje, onEstado) {
  let espera = 500;
  let ws = null;
  const abrir = () => {
    ws = new WebSocket(`ws://${location.host}/ws`);
    ws.onopen = () => { espera = 500; onEstado(true); };
    ws.onmessage = (e) => {
      let msg;
      try {
        msg = JSON.parse(e.data);
      } catch (error) {
        console.error("Llegó un mensaje que no se puede leer; lo ignoro.", error);
        return;
      }
      onMensaje(msg);
    };
    ws.onclose = () => {
      onEstado(false);
      setTimeout(abrir, espera);
      espera = Math.min(espera * 2, 5000);
    };
    ws.onerror = () => ws.close();
  };
  abrir();
  return {
    enviar(obj) {
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify(obj));
        return true;
      }
      return false;
    },
  };
}
