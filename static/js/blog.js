// Blog: editor con formato (crear) y botón eliminar (detalle).
(() => {
  const $ = (id) => document.getElementById(id);
  const mostrar = (caja, texto) => { caja.textContent = texto; caja.hidden = false; };

  // ------------------------------------------------------------ eliminar
  const eliminar = $("eliminar");
  if (eliminar) {
    eliminar.addEventListener("click", async () => {
      if (!confirm("¿Eliminar esta publicación? No se puede deshacer.")) return;
      eliminar.disabled = true;
      try {
        const r = await fetch(eliminar.dataset.url, { method: "POST", headers: { "X-Requested-With": "fetch" } });
        const d = await r.json().catch(() => ({}));
        if (r.ok && d.ok) { window.location.href = d.destino; return; }
        mostrar($("msg-eliminar"), d.mensaje || "No se pudo eliminar.");
      } catch { mostrar($("msg-eliminar"), "No hay conexión. Intenta de nuevo."); }
      eliminar.disabled = false;
    });
  }

  // ------------------------------------------------------------ crear
  const form = $("form-blog");
  if (!form) return;
  const editor = $("editor");
  const caja = $("msg-blog");

  // Imagen principal: vista previa
  $("imagen").addEventListener("change", (e) => {
    const f = e.target.files[0];
    if (!f) return;
    if (f.size > 10 * 1024 * 1024) { mostrar(caja, "La imagen pesa más de 10 MB."); e.target.value = ""; return; }
    $("imagen-vista").src = URL.createObjectURL(f);
    $("imagen-vista").hidden = false;
    $("imagen-vacia").hidden = true;
    $("imagen-archivo").textContent = f.name;
    $("imagen-pie").hidden = false;
  });

  // Contador de la descripción
  const desc = $("descripcion");
  desc.addEventListener("input", () => { $("contador-desc").textContent = desc.value.length; });

  // Editor: párrafos <p> al presionar Enter
  document.execCommand("defaultParagraphSeparator", false, "p");
  const botones = [...form.querySelectorAll(".editor-barra button")];
  let rangoGuardado = null;

  const actualizarBotones = () => {
    botones.forEach((b) => {
      let activo = false;
      try {
        if (b.dataset.cmd === "formatBlock") {
          activo = document.queryCommandValue("formatBlock").toLowerCase() === b.dataset.valor;
        } else if (!["createLink", "removeFormat"].includes(b.dataset.cmd)) {
          activo = document.queryCommandState(b.dataset.cmd);
        }
      } catch { /* algunos navegadores no soportan todas las consultas */ }
      b.classList.toggle("activo", activo);
      b.setAttribute("aria-pressed", String(activo));
    });
  };
  document.addEventListener("selectionchange", () => {
    if (editor.contains(document.getSelection().anchorNode)) actualizarBotones();
  });

  botones.forEach((b) => {
    b.addEventListener("mousedown", (e) => e.preventDefault()); // no perder la selección
    b.addEventListener("click", () => {
      editor.focus();
      const { cmd, valor } = b.dataset;
      if (cmd === "createLink") {
        const sel = document.getSelection();
        rangoGuardado = sel.rangeCount ? sel.getRangeAt(0).cloneRange() : null;
        $("editor-enlace").hidden = false;
        $("enlace-url").focus();
        return;
      }
      if (cmd === "formatBlock") {
        // Si ya es título o cita, vuelve a párrafo normal
        const actual = document.queryCommandValue("formatBlock").toLowerCase();
        document.execCommand("formatBlock", false, actual === valor ? "p" : valor);
      } else {
        document.execCommand(cmd, false, null);
      }
      actualizarBotones();
    });
  });

  const cerrarEnlace = () => { $("editor-enlace").hidden = true; $("enlace-url").value = ""; editor.focus(); };
  $("enlace-ok").addEventListener("click", () => {
    let url = $("enlace-url").value.trim();
    if (!url) return cerrarEnlace();
    if (!/^(https?:\/\/|mailto:)/i.test(url)) url = "https://" + url;
    editor.focus();
    if (rangoGuardado) { const sel = document.getSelection(); sel.removeAllRanges(); sel.addRange(rangoGuardado); }
    if (document.getSelection().isCollapsed) document.execCommand("insertText", false, url);
    if (rangoGuardado && document.getSelection().isCollapsed) {
      // se insertó el texto: seleccionarlo para convertirlo en enlace
      const sel = document.getSelection(); const r = sel.getRangeAt(0);
      r.setStart(r.startContainer, Math.max(0, r.startOffset - url.length)); sel.removeAllRanges(); sel.addRange(r);
    }
    document.execCommand("createLink", false, url);
    cerrarEnlace();
  });
  $("enlace-cancelar").addEventListener("click", cerrarEnlace);
  $("enlace-url").addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); $("enlace-ok").click(); }
    if (e.key === "Escape") cerrarEnlace();
  });

  // Pegar solo texto (evita traer estilos raros de Word o de páginas web)
  editor.addEventListener("paste", (e) => {
    e.preventDefault();
    document.execCommand("insertText", false, e.clipboardData.getData("text/plain"));
  });

  // Enviar
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    caja.hidden = true;
    const titulo = $("titulo").value.trim();
    const texto = editor.innerText.trim();
    if (titulo.length < 5) return mostrar(caja, "Escribe un título (mínimo 5 caracteres).");
    if (desc.value.trim().length < 10) return mostrar(caja, "Escribe una descripción corta (mínimo 10 caracteres).");
    if (texto.length < 20) return mostrar(caja, "Escribe el contenido de la publicación (mínimo 20 caracteres).");

    const datos = new FormData(form);
    datos.set("contenido", editor.innerHTML);
    const boton = $("publicar");
    boton.disabled = true;
    boton.textContent = "Publicando…";
    try {
      const r = await fetch(form.dataset.url, { method: "POST", body: datos, headers: { "X-Requested-With": "fetch" } });
      const d = await r.json().catch(() => ({}));
      if (r.ok && d.ok) { window.location.href = d.destino; return; }
      mostrar(caja, d.mensaje || (r.status === 413 ? "La imagen pesa demasiado (máximo 10 MB)." : "No se pudo publicar. Intenta de nuevo."));
    } catch {
      mostrar(caja, "No hay conexión. Intenta de nuevo.");
    }
    boton.disabled = false;
    boton.textContent = "Publicar";
  });
})();
