// Detalle del reporte: mientras la IA analiza, consulta el estado y recarga al terminar.
(() => {
  const caja = document.getElementById("analisis");
  if (!caja || caja.dataset.pendiente !== "si") return;

  let intentos = 0;
  const MAX = 75; // ~5 minutos (cada 4 s)
  const id = setInterval(async () => {
    if (++intentos > MAX) { clearInterval(id); return; }
    try {
      const r = await fetch(caja.dataset.estadoUrl, { credentials: "same-origin" });
      const j = await r.json();
      if (j.ok && j.ia_estado !== "pendiente") { clearInterval(id); window.location.reload(); }
    } catch { /* sin conexión: reintenta en el siguiente ciclo */ }
  }, 4000);
})();
