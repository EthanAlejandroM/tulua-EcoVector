// Menú lateral: plegar/desplegar en computador y abrir como cajón en celular.
(() => {
  const raiz = document.documentElement;
  const menu = document.getElementById("menu");
  const plegar = document.getElementById("menu-plegar");
  const abrir = document.getElementById("menu-abrir");
  const velo = document.getElementById("menu-velo");
  if (!menu) return;

  // ----- Computador: abierto (íconos + texto) o cerrado (solo íconos)
  const pintarPlegado = () => {
    const cerrado = raiz.classList.contains("menu-cerrado");
    plegar.setAttribute("aria-expanded", String(!cerrado));
    plegar.setAttribute("aria-label", cerrado ? "Expandir menú" : "Contraer menú");
  };
  plegar.addEventListener("click", () => {
    raiz.classList.add("menu-animando");
    const cerrado = raiz.classList.toggle("menu-cerrado");
    localStorage.setItem("menu", cerrado ? "cerrado" : "abierto");
    pintarPlegado();
    // Los mapas de Leaflet necesitan recalcular su tamaño cuando cambia el ancho
    setTimeout(() => window.dispatchEvent(new Event("resize")), 320);
  });
  pintarPlegado();

  // ----- Celular: cajón que se abre sobre la página
  const cajon = (abierto) => {
    raiz.classList.toggle("menu-abierto", abierto);
    abrir.setAttribute("aria-expanded", String(abierto));
    velo.hidden = !abierto;
    if (abierto) menu.querySelector(".menu-item")?.focus();
    else abrir.focus();
  };
  abrir.addEventListener("click", () => cajon(true));
  velo.addEventListener("click", () => cajon(false));
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && raiz.classList.contains("menu-abierto")) cajon(false);
  });
})();
