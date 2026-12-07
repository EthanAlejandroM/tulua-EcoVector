// Detalle de un reporte (Control de riesgo): cambio de estado + mini mapa.
(() => {
  const $ = (id) => document.getElementById(id);

  // ------------------------------------------------------------- mini mapa
  const mini = $("mini-mapa");
  if (mini && typeof L !== "undefined") {
    const COLOR = { alto: "#C8421A", medio: "#E0A21B", bajo: "#1F7A5C", sinclasificar: "#9DB5A9" };
    const pos = [+mini.dataset.lat, +mini.dataset.lng];
    const m = L.map(mini, {
      zoomControl: false, dragging: false, scrollWheelZoom: false, doubleClickZoom: false,
      boxZoom: false, keyboard: false, touchZoom: false,
    }).setView(pos, 16);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(m);
    const color = COLOR[mini.dataset.nivel] || COLOR.sinclasificar;
    L.circle(pos, { radius: 80, stroke: false, fillColor: color, fillOpacity: 0.2 }).addTo(m);
    L.circleMarker(pos, { radius: 8, color: "#fff", weight: 2, fillColor: color, fillOpacity: 1 }).addTo(m);
  }

  // ------------------------------------------------------ gestión de estado
  const form = $("form-estado");
  if (!form) return;
  const actual = form.dataset.actual;
  const radios = [...form.querySelectorAll('input[name="estado"]')];
  const elegido = () => radios.find((r) => r.checked).value;

  function mostrar(texto) {
    const c = $("msg-estado");
    c.textContent = texto;
    c.hidden = false;
  }

  function actualizar() {
    const resuelto = elegido() === "resuelto";
    $("bloque-foto").hidden = !resuelto;
    $("guardar").textContent = resuelto ? "Marcar como resuelto" : "Guardar estado";
    $("nota-opc").textContent = resuelto ? "(opcional · nota de cierre)" : "(opcional)";
    if (!resuelto) { $("foto_cierre").value = ""; $("foto-cierre-nombre").textContent = ""; }
  }
  radios.forEach((r) => r.addEventListener("change", () => { $("msg-estado").hidden = true; actualizar(); }));
  actualizar();

  $("foto_cierre").addEventListener("change", (ev) => {
    const f = ev.target.files[0];
    if (!f) { $("foto-cierre-nombre").textContent = ""; return; }
    if (!f.type.startsWith("image/") || f.size > 10 * 1024 * 1024) {
      ev.target.value = "";
      $("foto-cierre-nombre").textContent = "";
      return mostrar("La foto debe ser una imagen de máximo 10 MB.");
    }
    $("msg-estado").hidden = true;
    $("foto-cierre-nombre").textContent = f.name;
  });

  // Otra persona de Control de riesgo pudo cambiar el estado: el formulario NO se reemplaza solo
  // (se perdería lo que se esté escribiendo), así que se avisa.
  document.addEventListener("vivo:actualizado", (ev) => {
    const nuevo = ev.detail.doc.getElementById("form-estado");
    const aviso = $("aviso-cambio");
    if (!nuevo || !aviso || nuevo.dataset.actual === actual) return;
    const nombre = ev.detail.doc.getElementById("chip-estado")?.textContent.trim() || nuevo.dataset.actual;
    aviso.textContent = "";
    aviso.append(`Otra persona cambió el estado a «${nombre}». `);
    const b = document.createElement("button");
    b.type = "button"; b.className = "enlace"; b.textContent = "Actualizar";
    b.addEventListener("click", () => window.location.reload());
    aviso.append(b);
    aviso.hidden = false;
  });

  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    $("msg-estado").hidden = true;
    const hayFoto = $("foto_cierre").files.length > 0;
    if (elegido() === actual && !$("nota").value.trim() && !hayFoto) {
      return mostrar("Elige otro estado o escribe una nota.");
    }
    const boton = $("guardar");
    const texto = boton.textContent;
    boton.disabled = true;
    boton.textContent = "Guardando…";
    try {
      const r = await fetch(form.dataset.url, { method: "POST", body: new FormData(form), credentials: "same-origin" });
      const j = await r.json().catch(() => ({}));
      if (r.ok && j.ok) { window.location.reload(); return; }
      mostrar(j.mensaje || "No se pudo guardar. Intenta de nuevo.");
    } catch {
      mostrar("No hay conexión. Revisa tu internet e intenta de nuevo.");
    }
    boton.disabled = false;
    boton.textContent = texto;
  });
})();
