// Capa con la división de barrios (polígonos de la tabla "barrios").
// Uso: window.capaBarrios(mapa, url) desde mapa.js o panel.js.
window.capaBarrios = (mapa, url) => {
  if (!url || typeof L === "undefined") return;

  // Panel propio debajo de los marcadores, para que los reportes sigan siendo clicables
  mapa.createPane("barrios");
  mapa.getPane("barrios").style.zIndex = 350;

  const ESTILO = { pane: "barrios", color: "#2c7b47", weight: 1.6, opacity: 0.85, fillColor: "#85b184", fillOpacity: 0.06 };
  const RESALTE = { weight: 3, fillOpacity: 0.18 };

  fetch(url, { credentials: "same-origin" })
    .then((r) => r.json())
    .then((geo) => {
      if (!geo.features || !geo.features.length) return; // aún no hay barrios cargados
      const capa = L.geoJSON(geo, {
        style: () => ESTILO,
        onEachFeature: (f, l) => {
          // textContent: el nombre viene de la base de datos, no se interpreta como HTML
          const tip = document.createElement("div");
          const n = document.createElement("strong");
          n.textContent = f.properties.nombre;
          tip.append(n);
          if (typeof f.properties.abiertos === "number") {
            tip.append(document.createElement("br"),
              `${f.properties.abiertos} reporte${f.properties.abiertos === 1 ? "" : "s"} abierto${f.properties.abiertos === 1 ? "" : "s"}`);
          }
          l.bindTooltip(tip, { sticky: true, direction: "top", className: "tip-barrio" });
          l.on("mouseover", () => l.setStyle(RESALTE));
          l.on("mouseout", () => capa.resetStyle(l));
        },
      }).addTo(mapa);

      // Interruptor para mostrar u ocultar los barrios
      L.control.layers(null, { "Barrios (aproximados)": capa }, { collapsed: false, position: "topright" }).addTo(mapa);
    })
    .catch(() => {});
};
