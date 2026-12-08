// Mapa de riesgo del ciudadano: zonas de calor suaves + puntos por nivel.
// Se vuelve a dibujar solo cuando vivo.js avisa de un cambio.
(() => {
  const el = document.getElementById("mapa");
  if (!el || typeof L === "undefined") return;

  const COLOR = { alto: "#C8421A", medio: "#E0A21B", bajo: "#1F7A5C", resuelto: "#7A857F", sinclasificar: "#9DB5A9" };
  const NOMBRE = { alto: "Riesgo alto", medio: "Riesgo medio", bajo: "Riesgo bajo", resuelto: "Resuelto", sinclasificar: "Analizando…" };

  const mapa = L.map(el, { zoomControl: true, attributionControl: true })
    .setView([+el.dataset.lat, +el.dataset.lng], 14);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(mapa);
  window.capaBarrios?.(mapa, el.dataset.barriosUrl);

  const capa = L.layerGroup().addTo(mapa);
  const clave = (p) => (p.estado === "resuelto" ? "resuelto" : p.nivel || "sinclasificar");
  let ajustado = false;

  function cargar() {
    fetch(el.dataset.url, { credentials: "same-origin" })
      .then((r) => r.json())
      .then((d) => {
        if (!d.ok) return;
        capa.clearLayers();
        const puntos = d.puntos;
        // Aura (zona de calor) solo para lo que sigue abierto
        puntos.filter((p) => p.estado !== "resuelto" && p.nivel).forEach((p) =>
          L.circle([p.lat, p.lng], {
            radius: p.nivel === "alto" ? 260 : p.nivel === "medio" ? 200 : 140,
            stroke: false, fillColor: COLOR[p.nivel], fillOpacity: 0.16, interactive: false,
          }).addTo(capa)
        );
        puntos.forEach((p) => {
          const k = clave(p);
          const marca = L.circleMarker([p.lat, p.lng], {
            radius: p.mio ? 8 : 6, color: "#fff", weight: 2, fillColor: COLOR[k], fillOpacity: 1,
          }).addTo(capa);
          marca.bindTooltip(`${NOMBRE[k]}${p.barrio ? " · " + p.barrio : ""}${p.mio ? " · tuyo" : ""}`);
          if (p.mio) marca.on("click", () => (window.location.href = `/reportes/${p.id}`));
        });
        if (!ajustado && puntos.length) {   // el zoom solo se ajusta la 1.ª vez (no mover el mapa al usuario)
          ajustado = true;
          mapa.fitBounds(L.latLngBounds(puntos.map((p) => [p.lat, p.lng])), { padding: [30, 30], maxZoom: 16 });
        }
      })
      .catch(() => {});
  }

  cargar();
  document.addEventListener("vivo:actualizado", cargar);
})();
