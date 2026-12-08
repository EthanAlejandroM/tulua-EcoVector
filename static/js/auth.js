
// Registro e inicio de sesión con Firebase Authentication + sesión en Flask.
import { initializeApp } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-app.js";

import {
  getAuth,
  signInWithEmailAndPassword,
  sendEmailVerification,
  signOut,
} from "https://www.gstatic.com/firebasejs/10.12.2/firebase-auth.js";

const auth = getAuth(initializeApp(window.FIREBASE_CONFIG));
const $ = (id) => document.getElementById(id);

const ERRORES_FIREBASE = {
  "auth/invalid-credential": "Correo o contraseña incorrectos.",
  "auth/user-not-found": "Correo o contraseña incorrectos.",
  "auth/wrong-password": "Correo o contraseña incorrectos.",
  "auth/invalid-email": "El correo no es válido.",
  "auth/too-many-requests":
    "Demasiados intentos. Espera unos minutos e intenta de nuevo.",
  "auth/network-request-failed": "No hay conexión. Revisa tu internet.",
};

const textoError = (e) =>
  ERRORES_FIREBASE[e.code] || "Ocurrió un error. Intenta de nuevo.";

function mostrar(caja, texto, tipo = "error") {
  caja.textContent = texto;
  caja.className = "mensaje " + (tipo === "ok" ? "ok" : "");
  caja.hidden = false;
}

const ocultar = (caja) => {
  caja.hidden = true;
};

async function postJSON(url, cuerpo) {
  const r = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(cuerpo),
  });

  const datos = await r.json().catch(() => ({}));

  return {
    ok: r.ok && datos.ok === true,
    datos,
  };
}

// ---------------------------------------------------------------- sesión Flask

async function crearSesion(usuarioFirebase) {
  // Renovar el token para obtener el estado actualizado
  // de verificación del correo en Firebase.
  const idToken = await usuarioFirebase.getIdToken(true);

  return postJSON("/api/sesion", { idToken });
}

// ---------------------------------------------------------------- pestañas

function activarPestana(cual) {
  const ingresar = cual === "ingresar";

  // El video cambia de lado según la vista (ver static/css/acceso.css)
  $("acceso").dataset.vista = cual;

  $("form-ingresar").hidden = !ingresar;
  $("form-registro").hidden = ingresar;

  // Llevar el foco al primer campo del formulario visible
  $(ingresar ? "ing-correo" : "reg-nombre").focus();
}

$("tab-ingresar").addEventListener("click", () => {
  activarPestana("ingresar");
});

$("tab-registro").addEventListener("click", () => {
  activarPestana("registro");
});

// Desde el pie de página, "/#registro" abre directamente el formulario de registro
if (location.hash === "#registro") activarPestana("registro");

// ---------------------------------------------------------------- aviso de control de riesgo

document.querySelectorAll('input[name="rol"]').forEach((radio) => {
  radio.addEventListener("change", () => {
    const rol = document.querySelector(
      'input[name="rol"]:checked'
    ).value;

    $("aviso-control").hidden = rol !== "control_riesgo";
  });
});

// ---------------------------------------------------------------- ingresar

$("form-ingresar").addEventListener("submit", async (ev) => {
  ev.preventDefault();

  const caja = $("msg-ingresar");
  const boton = ev.submitter;

  ocultar(caja);
  $("reenviar").hidden = true;
  boton.disabled = true;

  try {
    const cred = await signInWithEmailAndPassword(
      auth,
      $("ing-correo").value.trim(),
      $("ing-clave").value
    );

    const r = await crearSesion(cred.user);

    if (r.ok) {
      window.location.href = r.datos.destino;
      return;
    }

    mostrar(
      caja,
      r.datos.mensaje || "No se pudo iniciar sesión."
    );

    if (r.datos.codigo === "correo_no_verificado") {
      $("reenviar").hidden = false;
    }

  } catch (e) {
    mostrar(caja, textoError(e));

  } finally {
    boton.disabled = false;
  }
});

// ---------------------------------------------------------------- reenviar verificación

$("reenviar").addEventListener("click", async () => {
  const caja = $("msg-ingresar");
  const usuario = auth.currentUser;

  if (!usuario) {
    mostrar(caja, "Inicia sesión primero para reenviar el correo.");
    return;
  }

  try {
    await sendEmailVerification(usuario);

    mostrar(
      caja,
      "Te enviamos un nuevo correo de verificación.",
      "ok"
    );

  } catch (e) {
    console.error(
      "Error al reenviar verificación:",
      e.code,
      e.message
    );

    mostrar(
      caja,
      "No se pudo reenviar el correo. Intenta nuevamente."
    );
  }
});

// ---------------------------------------------------------------- registro

$("form-registro").addEventListener("submit", async (ev) => {
  ev.preventDefault();

  const caja = $("msg-registro");
  const boton = ev.submitter;

  ocultar(caja);

  // Las dos casillas son obligatorias (el servidor también lo comprueba)
  const terminos = $("reg-terminos").checked;
  const privacidad = $("reg-privacidad").checked;
  if (!terminos || !privacidad) {
    mostrar(
      caja,
      !terminos && !privacidad
        ? "Debes aceptar los términos y condiciones y la política de privacidad para crear tu cuenta."
        : !terminos
          ? "Debes aceptar los términos y condiciones para crear tu cuenta."
          : "Debes aceptar la política de privacidad para crear tu cuenta."
    );
    $(!terminos ? "reg-terminos" : "reg-privacidad").focus();
    return;
  }

  boton.disabled = true;

  const datos = {
    nombre: $("reg-nombre").value.trim(),
    correo: $("reg-correo").value.trim().toLowerCase(),
    clave: $("reg-clave").value,
    rol: document.querySelector(
      'input[name="rol"]:checked'
    ).value,
    acepta_terminos: terminos,
    acepta_privacidad: privacidad,
  };

  try {
    // 1) El servidor valida y crea la cuenta
    const r = await postJSON("/api/registro", datos);

    if (!r.ok) {
      mostrar(
        caja,
        r.datos.mensaje || "No se pudo crear la cuenta."
      );
      return;
    }

    // 2) Iniciar sesión en Firebase con la cuenta recién creada
    const cred = await signInWithEmailAndPassword(
      auth,
      datos.correo,
      datos.clave
    );

    if (r.datos.requiere_verificacion) {

      // 3a) Control de riesgo: enviar correo de verificación
      await sendEmailVerification(cred.user);

      await signOut(auth);

      $("form-registro").reset();
      $("aviso-control").hidden = true;

      activarPestana("ingresar");

      mostrar(
        $("msg-ingresar"),
        "Cuenta creada. Te enviamos un correo para verificarlo; cuando lo confirmes podrás ingresar.",
        "ok"
      );

      return;
    }

    // 3b) Ciudadano: ingresa directamente sin verificar correo
    const s = await crearSesion(cred.user);

    if (s.ok) {
      window.location.href = s.datos.destino;
    } else {
      mostrar(
        caja,
        s.datos.mensaje || "Cuenta creada, pero no se pudo iniciar sesión."
      );
    }

  } catch (e) {
    console.error("Error durante el registro:", {
      codigo: e.code,
      mensaje: e.message,
      error: e,
    });

    mostrar(caja, textoError(e));

  } finally {
    boton.disabled = false;
  }
});
