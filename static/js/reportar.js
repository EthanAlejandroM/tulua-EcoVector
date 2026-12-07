// Formulario "Reportar un posible criadero": foto, descripción y ubicación.
(() => {
  const form = document.getElementById("form-reporte");
  if (!form || typeof L === "undefined") return;
  const $ = (id) => document.getElementById(id);
  const d = form.dataset;
  const centro = [+d.lat, +d.lng];
  const dentro = (lat, lng) => lat >= +d.latMin && lat <= +d.latMax && lng >= +d.lngMin && lng <= +d.lngMax;

  const MAX_BYTES = 10 * 1024 * 1024;
  let ubicacionLista = false; // true cuando hay GPS o el usuario puso el marcador
  let origen = "gps";         // "gps" | "manual"

  // ------------------------------------------------------------- mensajes
  function mostrar(texto, tipo = "error") {
    const c = $("msg-reporte");
    c.textContent = texto;
    c.className = "mensaje " + (tipo === "ok" ? "ok" : "");
    c.hidden = false;
  }

  // ----------------------------------------------------------------- foto
  $("foto").addEventListener("change", (ev) => {
    const f = ev.target.files[0];
    if (!f) return;
    if (!f.type.startsWith("image/")) { ev.target.value = ""; return mostrar("El archivo debe ser una imagen."); }
    if (f.size > MAX_BYTES) { ev.target.value = ""; return mostrar("La foto pesa demasiado (máximo 10 MB)."); }
    $("msg-reporte").hidden = true;
    const img = $("foto-vista");
    if (img.src) URL.revokeObjectURL(img.src);
    img.src = URL.createObjectURL(f);
    img.hidden = false;
    $("foto-vacia").hidden = true;
    $("foto-archivo").textContent = f.name;
    $("foto-nombre").hidden = false;
  });

  // ---------------------------------------------------------- descripción
  $("descripcion").addEventListener("input", (ev) => { $("contador").textContent = ev.target.value.length; });

  // ------------------------------------------------------------ ubicación
  const mapa = L.map("mapa-ubicacion", { zoomControl: false, attributionControl: true }).setView(centro, 16);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(mapa);
  const marcador = L.marker(centro, { draggable: true, opacity: 0.5 }).addTo(mapa);

  let temporizador;
  function actualizarTexto() {
    clearTimeout(temporizador);
    const { lat, lng } = marcador.getLatLng();
    const como = origen === "gps" ? "detectada por GPS" : "ajustada por ti";
    if (!ubicacionLista) return;
    if (!dentro(lat, lng)) {
      $("ubicacion-texto").textContent = "Fuera de Tuluá: mueve el marcador a Tuluá";
      return;
    }
    $("ubicacion-texto").textContent = `Ubicación ${como}`;
    temporizador = setTimeout(async () => {
      try {
        const r = await fetch(`${d.barrioUrl}?lat=${lat}&lng=${lng}`, { credentials: "same-origin" });
        const j = await r.json();
        if (j.ok && j.barrio) $("ubicacion-texto").textContent = `Barrio ${j.barrio} · ${como}`;
      } catch { /* el texto simple ya está puesto */ }
    }, 400);
  }

  function fijar(latlng, nuevoOrigen) {
    marcador.setLatLng(latlng).setOpacity(1);
    ubicacionLista = true;
    origen = nuevoOrigen;
    actualizarTexto();
  }

  marcador.on("dragend", () => fijar(marcador.getLatLng(), "manual"));
  mapa.on("click", (ev) => { if ($("mapa-ubicacion").classList.contains("grande")) fijar(ev.latlng, "manual"); });

  $("ajustar").addEventListener("click", () => {
    const caja = $("mapa-ubicacion");
    const grande = caja.classList.toggle("grande");
    caja.classList.toggle("chico", !grande);
    $("ajustar").textContent = grande ? "Listo" : "Ajustar";
    setTimeout(() => mapa.invalidateSize(), 50);
    if (grande) $("ubicacion-texto").textContent = "Toca el mapa o arrastra el marcador";
    else actualizarTexto();
  });

  if ("geolocation" in navigator) {
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const { latitude: lat, longitude: lng } = pos.coords;
        if (dentro(lat, lng)) { mapa.setView([lat, lng], 17); fijar([lat, lng], "gps"); }
        else $("ubicacion-texto").textContent = "Tu ubicación está fuera de Tuluá. Marca el lugar en el mapa (Ajustar).";
      },
      () => { $("ubicacion-texto").textContent = "No pudimos usar el GPS. Toca «Ajustar» y marca el lugar en el mapa."; },
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 60000 }
    );
  } else {
    $("ubicacion-texto").textContent = "Toca «Ajustar» y marca el lugar en el mapa.";
  }

  // ---------------------------------------------------------------- envío
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    $("msg-reporte").hidden = true;

    const foto = $("foto").files[0];
    const texto = $("descripcion").value.trim();
    if (!foto) return mostrar("Adjunta una foto del lugar.");
    if (texto.length < 10) return mostrar("Describe lo que ves (mínimo 10 caracteres).");
    if (!ubicacionLista) return mostrar("Marca la ubicación: toca «Ajustar» y ubica el lugar en el mapa.");
    const { lat, lng } = marcador.getLatLng();
    if (!dentro(lat, lng)) return mostrar("La ubicación está fuera de Tuluá.");

    const datos = new FormData();
    datos.append("foto", foto);
    datos.append("descripcion", texto);
    datos.append("lat", lat);
    datos.append("lng", lng);

    const boton = $("enviar");
    boton.disabled = true;
    boton.textContent = "Enviando…";
    try {
      const r = await fetch(d.enviarUrl, { method: "POST", body: datos, credentials: "same-origin" });
      const j = await r.json().catch(() => ({}));
      if (r.ok && j.ok) { window.location.href = j.destino; return; }
      mostrar(j.mensaje || "No se pudo enviar el reporte. Intenta de nuevo.");
    } catch {
      mostrar("No hay conexión. Revisa tu internet e intenta de nuevo.");
    }
    boton.disabled = false;
    boton.textContent = "Enviar reporte";
  });
})();
