// Actualización en vivo: escucha Firestore (espejo de Postgres) y, cuando algo cambia,
// vuelve a pedir la página a Flask y reemplaza solo las zonas marcadas con data-vivo.
// Firestore solo avisa "algo cambió"; los textos, fotos y notas siguen saliendo de Flask.
import { initializeApp } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-app.js";
import { getAuth, signInWithCustomToken, signOut } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-auth.js";
import { getFirestore, collection, query, where, onSnapshot } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-firestore.js";

const cfg = window.VIVO || {};
const auth = getAuth(initializeApp(window.FIREBASE_CONFIG));

// Al cerrar sesión también se cierra la de Firebase (si no, el navegador seguiría con permiso de lectura).
document.querySelectorAll('form[action$="/salir"]').forEach((f) =>
  f.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    try { await signOut(auth); } catch { /* da igual: igual se cierra la sesión de Flask */ }
    f.submit();
  })
);

if (!cfg.pasivo) iniciar();

let temporizador = null;
let respaldoActivo = false;

function programar() {          // junta varios cambios seguidos en una sola actualización
  clearTimeout(temporizador);
  temporizador = setTimeout(refrescar, 300);
}

async function refrescar() {
  try {
    const r = await fetch(location.href, { credentials: "same-origin", headers: { "X-Vivo": "1" } });
    if (!r.ok || new URL(r.url).pathname !== location.pathname) return; // sesión vencida, etc.
    const doc = new DOMParser().parseFromString(await r.text(), "text/html");
    document.querySelectorAll("[data-vivo]").forEach((el) => {
      const nuevo = doc.querySelector(`[data-vivo="${el.dataset.vivo}"]`);
      if (nuevo && nuevo.innerHTML !== el.innerHTML) el.innerHTML = nuevo.innerHTML;
    });
    document.dispatchEvent(new CustomEvent("vivo:actualizado", { detail: { doc } }));
  } catch { /* sin conexión: se reintenta con el siguiente cambio */ }
}

// Si Firestore no está disponible, se vuelve a consultar cada 30 s (en vez de quedarse congelado).
function respaldo() {
  if (respaldoActivo) return;
  respaldoActivo = true;
  setInterval(refrescar, 30000);
}

async function iniciar() {
  try {
    const r = await fetch(cfg.tokenUrl, { credentials: "same-origin" });
    const j = await r.json();
    if (!r.ok || !j.ok) throw new Error("sin token");
    const { user } = await signInWithCustomToken(auth, j.token);

    const col = collection(getFirestore(), "reportes");
    // Las reglas de Firestore exigen esta misma condición para el ciudadano.
    const q = j.rol === "control_riesgo" ? col : query(col, where("uid", "==", user.uid));

    let primera = true;
    onSnapshot(
      q,
      (snap) => {
        if (primera) {               // por si algo cambió entre que se pintó la página y se conectó
          primera = false;
          programar();
          return;
        }
        const importa = snap.docChanges().some(
          (c) => !cfg.reporteId || c.doc.id === String(cfg.reporteId)
        );
        if (importa) programar();
      },
      (err) => { console.warn("Firestore:", err.code); respaldo(); }
    );
  } catch (e) {
    console.warn("Actualización en vivo no disponible:", e);
    respaldo();
  }
}
