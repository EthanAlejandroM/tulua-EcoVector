// Panel de Control de riesgo: mapa con todos los reportes, filtro por estado y
// vista de puntos o mapa de calor (Leaflet.heat, en static/js/vendor/leaflet-heat.js).
// Se vuelve a dibujar solo cuando vivo.js avisa de un cambio (el filtro elegido se conserva).
(() => {
  const el = document.getElementById("mapa-panel");
  if (!el || typeof L === "undefined") return;

  const COLOR = { alto: "#C8421A", medio: "#E0A21B", bajo: "#1F7A5C", resuelto: "#7A857F", sinclasificar: "#9DB5A9" };
  const NOMBRE = { alto: "Riesgo alto", medio: "Riesgo medio", bajo: "Riesgo bajo", resuelto: "Resuelto", sinclasificar: "Sin clasificar" };
  const AURA = { alto: 260, medio: 200, bajo: 140 };
  const clave = (p) => (p.estado === "resuelto" ? "resuelto" : p.nivel || "sinclasificar");

  const mapa = L.map(el).setView([+el.dataset.lat, +el.dataset.lng], 14);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(mapa);
  window.capaBarrios?.(mapa, el.dataset.barriosUrl);

  let items = [];          // { estado, peso, lat, lng, capas: [aura?, marca] }
  let filtro = "todos";
  let vista = "puntos";    // "puntos" | "calor"
  let ajustado = false;

  // Peso de cada reporte en el mapa de calor: lo más riesgoso "calienta" más
  const PESO = { alto: 1, medio: 0.65, bajo: 0.35, sinclasificar: 0.45, resuelto: 0.2 };
  const calor = typeof L.heatLayer === "function"
    ? L.heatLayer([], {
        radius: 30, blur: 24, maxZoom: 16, minOpacity: 0.35,
        gradient: { 0.25: "#85b184", 0.5: "#E0A21B", 0.75: "#C8421A", 1: "#8F2A08" },
      })
    : null;

  function aplicarFiltro() {
    const visibles = items.filter((it) => filtro === "todos" || it.estado === filtro);
    items.forEach((it) => {
      const ver = vista === "puntos" && visibles.includes(it);
      it.capas.forEach((c) => (ver ? c.addTo(mapa) : mapa.removeLayer(c)));
    });
    if (!calor) return;
    if (vista === "calor") {
      // Primero se agrega al mapa y después se cargan los puntos: Leaflet.heat falla
      // si recibe puntos mientras está fuera del mapa (después de volver a "Puntos").
      if (!mapa.hasLayer(calor)) calor.addTo(mapa);
      calor.setLatLngs(visibles.map((it) => [it.lat, it.lng, it.peso]));
    } else if (mapa.hasLayer(calor)) {
      mapa.removeLayer(calor);
    }
  }

  const botonesVista = document.querySelectorAll("#vista-mapa .vista-boton");
  if (!calor) document.getElementById("vista-mapa")?.setAttribute("hidden", "");
  botonesVista.forEach((b) =>
    b.addEventListener("click", () => {
      vista = b.dataset.vista;
      botonesVista.forEach((o) => {
        o.classList.toggle("activa", o === b);
        o.setAttribute("aria-pressed", o === b ? "true" : "false");
      });
      document.getElementById("leyenda-calor").hidden = vista !== "calor";
      document.getElementById("leyenda-puntos").hidden = vista === "calor";
      aplicarFiltro();
    })
  );

  document.querySelectorAll("#filtros-mapa .pastilla").forEach((b) =>
    b.addEventListener("click", () => {
      document.querySelectorAll("#filtros-mapa .pastilla").forEach((o) => {
        const activa = o === b;
        o.classList.toggle("activa", activa);
        o.setAttribute("aria-pressed", activa ? "true" : "false");
      });
      filtro = b.dataset.estado;
      aplicarFiltro();
    })
  );

  function cargar() {
    fetch(el.dataset.url, { credentials: "same-origin" })
      .then((r) => r.json())
      .then((d) => {
        if (!d.ok) return;
        items.forEach((it) => it.capas.forEach((c) => mapa.removeLayer(c)));
        items = [];
        d.puntos.forEach((p) => {
          const k = clave(p);
          const capas = [];
          if (k in AURA) {
            capas.push(L.circle([p.lat, p.lng], {
              radius: AURA[k], stroke: false, fillColor: COLOR[k], fillOpacity: 0.16, interactive: false,
            }));
          }
          const marca = L.circleMarker([p.lat, p.lng], { radius: 7, color: "#fff", weight: 2, fillColor: COLOR[k], fillOpacity: 1 });
          // textContent (no HTML): el título viene de lo que escribió el ciudadano
          const tip = document.createElement("div");
          tip.textContent = `#${String(p.id).padStart(4, "0")} · ${NOMBRE[k]}${p.barrio ? " · " + p.barrio : ""} — ${p.titulo || ""}`;
          marca.bindTooltip(tip);
          marca.on("click", () => (window.location.href = `/reportes/${p.id}`));
          capas.push(marca);
          items.push({ estado: p.estado, peso: PESO[k], lat: p.lat, lng: p.lng, capas });
        });
        aplicarFiltro();
        if (!ajustado && d.puntos.length) {
          ajustado = true;
          mapa.fitBounds(L.latLngBounds(d.puntos.map((p) => [p.lat, p.lng])), { padding: [40, 40], maxZoom: 16 });
        }
      })
      .catch(() => {});
  }

  cargar();
  document.addEventListener("vivo:actualizado", cargar);
})();
