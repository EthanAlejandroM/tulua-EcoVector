// Campana de notificaciones del ciudadano (templates/_barra.html).
// - Al abrirla se marcan como vistas (POST) y desaparece el contador.
// - vivo.js reemplaza las zonas data-vivo cuando cambia un reporte; si llegan avisos
//   nuevos mientras la persona está en la página, se muestra un aviso emergente.
(() => {
  const boton = document.getElementById("notif-boton");
  const panel = document.getElementById("notif-panel");
  if (!boton || !panel) return;

  const contador = () => +(document.querySelector("#notif-boton .notif-contador")?.dataset.n || 0);
  let anterior = contador();

  function abrir(si) {
    panel.hidden = !si;
    boton.setAttribute("aria-expanded", String(si));
    if (si && contador() > 0) marcarVistas();
  }

  function marcarVistas() {
    fetch(boton.dataset.url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-Requested-With": "fetch" },
    })
      .then((r) => r.json())
      .then((d) => {
        if (!d.ok) return;
        const zona = boton.querySelector(".notif-zona");
        if (zona) zona.innerHTML = "";
        anterior = 0;
      })
      .catch(() => {});
  }

  boton.addEventListener("click", (e) => {
    e.stopPropagation();
    abrir(panel.hidden);
  });
  document.addEventListener("click", (e) => {
    if (!panel.hidden && !panel.contains(e.target)) abrir(false);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !panel.hidden) {
      abrir(false);
      boton.focus();
    }
  });

  // Aviso emergente cuando llega algo nuevo en vivo
  function aviso(texto) {
    let caja = document.getElementById("notif-aviso");
    if (!caja) {
      caja = document.createElement("div");
      caja.id = "notif-aviso";
      caja.className = "notif-aviso";
      caja.setAttribute("role", "status");
      document.body.append(caja);
    }
    caja.textContent = texto;   // textContent: el texto sale de la página, no se interpreta como HTML
    caja.classList.add("visible");
    clearTimeout(caja._t);
    caja._t = setTimeout(() => caja.classList.remove("visible"), 6000);
  }

  document.addEventListener("vivo:actualizado", () => {
    const ahora = contador();
    if (ahora > anterior) {
      const primero = document.querySelector("#notif-panel .notif-titulo");
      aviso(primero ? primero.textContent.replace(/\s+/g, " ").trim() : "Tienes una notificación nueva");
      if (!panel.hidden) marcarVistas();
    }
    anterior = ahora;
  });
})();
