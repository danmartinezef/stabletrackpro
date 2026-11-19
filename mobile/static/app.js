// StableTrack Pro — Móvil. App de una sola página, sin frameworks (no hace
// falta instalar/compilar nada). Habla con la API en /api/... del mismo servidor.

const API = "";
let SESION = JSON.parse(localStorage.getItem("st_sesion") || "null");

// Comisión fija de StableTrack. Se pide al servidor al arrancar en vez de dejarla
// escrita acá: el número vive en un solo lugar y el teléfono no puede quedar
// desfasado de la computadora.
let PCT_STABLETRACK = 0.45;
let DIAS_SEMANA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"];
fetch(API + "/api/config/dias")
  .then((r) => r.json())
  .then((j) => { if (j && j.dias && j.dias.length === 7) DIAS_SEMANA = j.dias; })
  .catch(() => {});
fetch(API + "/api/config/comision")
  .then((r) => r.json())
  .then((j) => { if (j && j.pct_stabletrack) PCT_STABLETRACK = Number(j.pct_stabletrack); })
  .catch(() => {});
let VISTA_ACTUAL = null;
// QUE PANTALLA ES ESTA. Sube cada vez que se cambia de seccion o se abre una
// ficha. Una CONSULTA que salio desde la pantalla anterior y vuelve tarde se
// descarta (ver api): sino intentaba dibujar en una pantalla que ya no existe y
// la pagina reventaba por dentro. El recorrido de la pagina lo encontro en cinco
// sitios a la vez (26 oct 2026): el Historial, el pago del Dueño, el pago de un
// cliente, la lista de clientes y la de Admins.
let GEN_VISTA = 0;
// La pantalla que dibujo el menu (irA). Si despues se abrio una ficha o se entro
// a un local, GEN_VISTA ya es otro y el refresco automatico no toca nada.
let GEN_PINTADA = -1;

// ── Utilidades ────────────────────────────────────────────────────────────
async function api(path, opts = {}) {
  const gen = GEN_VISTA;
  const consulta = (opts.method || "GET").toUpperCase() === "GET";
  const headers = opts.headers || {};
  if (SESION) headers["Authorization"] = "Bearer " + SESION.token;
  // Venezuela: los dolares se piden en bolivares (ver pintarBotonMoneda).
  const _mon = localStorage.getItem("st_moneda");
  if (_mon === "COP" || _mon === "USD" || _mon === "VES") headers["X-Moneda"] = _mon;
  const r = await fetch(API + path, { ...opts, headers });
  if (r.status === 401) {
    cerrarSesion();
    throw new Error("Sesión vencida");
  }
  const data = await r.json().catch(() => ({}));
  // Una consulta de una pantalla que ya se cerro: no se sigue. Las ACCIONES
  // (cobrar, anular, pagar...) no entran aqui: esas terminan siempre.
  if (consulta && gen !== GEN_VISTA) return new Promise(() => {});
  if (!r.ok) {
    // Un 404 aquí casi nunca es "no hay datos": es que el servidor está corriendo
    // una versión anterior y no conoce esta ruta todavía. Decir "Not Found" no le
    // sirve a nadie — se explica qué pasó y qué hacer.
    if (r.status === 404 && !data.detail) {
      throw new Error("Esta sección no está disponible todavía. "
        + "Recarga la página en unos minutos.");
    }
    throw new Error(data.detail || `No se pudo cargar (error ${r.status})`);
  }
  return data;
}

// Botón de "Cierre en PDF" — el mismo documento que saca la computadora. Lo
// tienen el Dueño, el Admin y el Superadmin.
function pedirCierrePdf(ruta, nombre) {
  const hoy = fechaLocal(0);
  const dia = prompt("¿De qué día quieres el cierre? (formato AAAA-MM-DD)", hoy);
  if (!dia) return;
  descargarArchivo(`${ruta}?dia=${encodeURIComponent(dia.trim())}`,
                   `${nombre}_${dia.trim()}.pdf`)
    .catch(err => mostrarError(err.message));
}


function guardarSesion(datos) {
  SESION = datos;
  localStorage.setItem("st_sesion", JSON.stringify(datos));
}

function cerrarSesion() {
  SESION = null;
  localStorage.removeItem("st_sesion");
  document.getElementById("pantalla-app").classList.add("oculto");
  document.getElementById("pantalla-login").classList.remove("oculto");
  document.getElementById("in-usuario").value = "";
  document.getElementById("in-password").value = "";
}

// ── Mostrar/ocultar contraseña (el usuario pidió un "ojito" — a veces no está
// seguro de si escribió bien la clave, sobre todo en el teclado del celular) ──
function wireOjoClave(botonId, inputId) {
  const btn = document.getElementById(botonId);
  const input = document.getElementById(inputId);
  if (!btn || !input) return;
  btn.addEventListener("click", () => {
    const mostrar = input.type === "password";
    input.type = mostrar ? "text" : "password";
    btn.classList.toggle("activo", mostrar);
    btn.setAttribute("aria-label", mostrar ? "Ocultar contraseña" : "Mostrar contraseña");
  });
}
wireOjoClave("btn-ver-clave", "in-password");
wireOjoClave("modal-btn-ver-clave", "modal-clave");

// ── «¿Olvidaste tu contraseña?» ─────────────────────────────────────────────
// UN solo camino, igual que en la computadora: se pide el usuario y el SERVIDOR
// ve de quien es y le avisa a quien corresponde (el cajero a su dueño, el
// dueño a su Admin o al Superadmin, el Admin al Superadmin). El Superadmin, y
// el dueño con Telegram, reciben ademas un codigo para ponerse una clave nueva
// ellos mismos (Danny, 27 oct 2026).
document.getElementById("lnk-olvide").addEventListener("click", async (e) => {
  e.preventDefault();
  const pedir = async (ruta, cuerpo) => {
    const r = await fetch(API + ruta, { method: "POST",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(cuerpo) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.detail || "No se pudo.");
    return d;
  };
  const usuario = (prompt("Escribe tu usuario:",
                          document.getElementById("in-usuario").value.trim()) || "").trim();
  if (!usuario) return;
  try {
    const r = await pedir("/api/auth/olvide", { usuario });
    alert(r.mensaje || "Listo.");
    if (!r.codigo) return;
    const codigo = (prompt("Escribe el código que te llegó por Telegram:") || "").trim();
    if (!codigo) return;
    await pedir("/api/auth/reset/validar", { usuario, codigo });
    const n1 = await mostrarModal({ titulo: "Nueva contraseña", texto: `Elige tu nueva contraseña para «${usuario}».`,
                                    pedirClave: true, textoOk: "Seguir", etiquetaClave: "Nueva contraseña" });
    if (!n1.ok || !n1.clave) return;
    const n2 = await mostrarModal({ titulo: "Nueva contraseña", texto: "Escríbela otra vez.",
                                    pedirClave: true, textoOk: "Cambiar", etiquetaClave: "Repetir la nueva" });
    if (!n2.ok) return;
    if (n1.clave !== n2.clave) { alert("Las dos no coinciden. Vuelve a intentarlo."); return; }
    await pedir("/api/auth/reset/cambiar", { usuario, codigo, nueva: n1.clave });
    document.getElementById("in-usuario").value = usuario;
    alert("Tu contraseña quedó cambiada. Ya puedes entrar con ella.");
  } catch (err) {
    alert(err.message);
  }
});

// ── Login ─────────────────────────────────────────────────────────────────
document.getElementById("form-login").addEventListener("submit", async (e) => {
  e.preventDefault();
  const errEl = document.getElementById("login-error");
  errEl.textContent = "";
  const usuario = document.getElementById("in-usuario").value.trim();
  const password = document.getElementById("in-password").value;
  try {
    const data = await fetch(API + "/api/auth/login", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ usuario, password }),
    }).then(async (r) => {
      const j = await r.json();
      if (!r.ok) throw new Error(j.detail || "No se pudo entrar");
      return j;
    });
    guardarSesion(data);
    entrarApp();
  } catch (err) {
    errEl.textContent = err.message;
  }
});

document.getElementById("btn-salir").addEventListener("click", () => {
  if (confirm("¿Cerrar sesión?")) cerrarSesion();
});

// ── Modal genérico: confirmar y/o pedir la clave del dueño ──────────────────
// Mismo patrón que el escritorio (askstring + askyesno en un solo paso, para
// no hacer doble diálogo en el celular). Devuelve {ok:true, clave} o {ok:false}.
function mostrarModal({ titulo, texto, pedirClave = false, textoOk = "Confirmar", claseOk = "",
                        etiquetaClave = "Tu contraseña",
                        // pedirMonto: {etiqueta, valor} muestra una casilla de dinero.
                        // Se usa al confirmar un pago: lo que manda es lo que se
                        // RECIBIÓ, que puede no ser lo que el dueño reportó.
                        pedirMonto = null }) {
  const ov = document.getElementById("modal-overlay");
  const campoClave = document.getElementById("modal-campo-clave");
  const inClave = document.getElementById("modal-clave");
  const campoMonto = document.getElementById("modal-campo-monto");
  const inMonto = document.getElementById("modal-monto");
  const btnOjo = document.getElementById("modal-btn-ver-clave");
  const err = document.getElementById("modal-error");
  const btnOk = document.getElementById("modal-btn-ok");
  const btnCancel = document.getElementById("modal-btn-cancelar");

  document.getElementById("modal-titulo").textContent = titulo;
  document.getElementById("modal-texto").textContent = texto;
  document.getElementById("modal-clave-label").textContent = etiquetaClave;
  err.textContent = "";
  inClave.value = "";
  inClave.type = "password";
  btnOjo.classList.remove("activo");
  campoClave.classList.toggle("oculto", !pedirClave);
  campoMonto.classList.toggle("oculto", !pedirMonto);
  if (pedirMonto) {
    document.getElementById("modal-monto-label").textContent =
      pedirMonto.etiqueta || "Monto recibido";
    inMonto.value = pedirMonto.valor != null ? pedirMonto.valor : "";
  } else {
    inMonto.value = "";
  }
  btnOk.textContent = textoOk;
  btnOk.className = "btn" + (claseOk ? " " + claseOk : "");
  ov.classList.remove("oculto");
  if (pedirMonto) setTimeout(() => { inMonto.focus(); inMonto.select(); }, 50);
  else if (pedirClave) setTimeout(() => inClave.focus(), 50);

  return new Promise((resolve) => {
    function cerrar(resultado) {
      ov.classList.add("oculto");
      btnOk.removeEventListener("click", onOk);
      btnCancel.removeEventListener("click", onCancel);
      inClave.removeEventListener("keydown", onKey);
      inMonto.removeEventListener("keydown", onKey);
      resolve(resultado);
    }
    function onOk() {
      let monto = null;
      if (pedirMonto) {
        monto = Number(inMonto.value);
        if (!(monto > 0)) { err.textContent = "Escriba cuánto recibió."; return; }
      }
      if (pedirClave && !inClave.value) { err.textContent = "Ingrese su contraseña."; return; }
      cerrar({ ok: true, clave: inClave.value, monto });
    }
    function onCancel() { cerrar({ ok: false }); }
    function onKey(e) { if (e.key === "Enter") onOk(); }
    btnOk.addEventListener("click", onOk);
    btnCancel.addEventListener("click", onCancel);
    inClave.addEventListener("keydown", onKey);
    inMonto.addEventListener("keydown", onKey);
  });
}

// Los datos de un ticket vienen de la base, pero pasan por el nombre del cajero
// y del hipódromo, así que se escapan antes de meterlos en el HTML.
function esc(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

// Plata, escrita igual que en el resto del programa: punto para los miles y sin
// decimales. Se usa solo para los totales que se calculan en el telefono; lo que
// viene del servidor ya llega formateado.
function fmtMonto(n) {
  const v = Math.round(Number(n) || 0);
  return "$" + String(Math.abs(v)).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
}

// ── Ficha completa de un ticket ──────────────────────────────────────────────
// Se abre al TOCAR el ticket en la lista de un cliente. Muestra todo, PIN
// incluido (lo ven Superadmin y Admin; el cajero nunca), y desde acá el
// Superadmin puede borrarlo a mano sin esperar a que el cliente lo pida.
async function fichaTicket(t, clienteId, alTerminar) {
  const filas = [
    ["Código", t.codigo], ["PIN", t.pin], ["Estado", t.estado],
    ["Fecha", t.fecha], ["Hipódromo", t.hipodromo],
    ["Carrera", t.carrera_num ? "#" + t.carrera_num : ""],
    ["Apuesta", t.tipo], ["Caballos", t.caballos],
    ["Monto", t.monto_fmt], ["Premio", t.premio_fmt], ["Pago", t.movimiento],
    ["Cajero", t.cajero], ["ID caja", t.id_caja], ["Local", t.local],
  ].filter(([, v]) => v !== "" && v != null);

  const ov = document.createElement("div");
  ov.style.cssText = "position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:60;" +
                     "display:flex;align-items:center;justify-content:center;padding:14px;";
  ov.innerHTML =
    `<div style="background:var(--panel);color:var(--texto);border-radius:12px;` +
    `max-width:520px;width:100%;max-height:88vh;display:flex;flex-direction:column;overflow:hidden;">` +
      `<div style="padding:14px 16px 8px;font-weight:700;">Ticket ${esc(t.codigo)}</div>` +
      `<div style="overflow:auto;padding:0 16px 8px;"><table style="width:100%;border-collapse:collapse;font-size:14px;">` +
      filas.map(([k, v]) =>
        `<tr style="border-top:1px solid var(--borde);">` +
        `<td style="padding:7px 6px;opacity:.7;white-space:nowrap;">${esc(k)}</td>` +
        `<td style="padding:7px 6px;text-align:right;font-weight:600;">${esc(v)}</td></tr>`).join("") +
      `</table></div>` +
      `<div style="padding:10px 16px 14px;display:flex;gap:8px;justify-content:flex-end;">` +
        (SESION.rol === "superadmin"
          ? `<button class="btn rojo" id="tk-borrar">Eliminar</button>` : "") +
        `<button class="btn" id="tk-cerrar">Cerrar</button></div>` +
    `</div>`;
  document.body.appendChild(ov);
  const cerrar = () => ov.remove();
  ov.querySelector("#tk-cerrar").addEventListener("click", cerrar);
  ov.addEventListener("click", (e) => { if (e.target === ov) cerrar(); });

  const btnBorrar = ov.querySelector("#tk-borrar");
  if (btnBorrar) btnBorrar.addEventListener("click", async () => {
    const r = await mostrarModal({
      titulo: "Eliminar ticket",
      texto: `El ticket ${t.codigo} se borra para siempre y no se puede recuperar. ` +
             `Escribe tu contraseña para confirmar.`,
      pedirClave: true, textoOk: "Eliminar", claseOk: "rojo",
    });
    if (!r.ok) return;
    try {
      const res = await api("/api/superadmin/ticket/eliminar", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ cliente_id: clienteId, codigo: t.codigo, password: r.clave }),
      });
      cerrar();
      mostrarError(res.mensaje || "Ticket eliminado.");
      if (alTerminar) alTerminar();
    } catch (e) {
      mostrarError(e.message || "No se pudo eliminar el ticket.");
    }
  });
}

function mostrarError(msg) {
  const cont = document.getElementById("contenido");
  const banda = document.createElement("div");
  banda.className = "vacio";
  banda.style.cssText = "position:sticky;top:0;background:#7F1D1D;color:#FCA5A5;border-radius:8px;padding:10px;margin-bottom:8px;text-align:left;";
  banda.textContent = "⚠ " + msg;
  cont.prepend(banda);
  setTimeout(() => banda.remove(), 4000);
}

// ── Configuración de pestañas por rol ────────────────────────────────────
// El Admin ve las MISMAS pantallas que el superadmin, solo que acotadas a su
// cartera. En vez de duplicar cada vista (que fue justo lo que dejó la versión de
// teléfono atrás), la vista es una sola y acá se elige la rama del servidor: el
// backend ya se encarga de recortar el alcance según quién entró.
function rutaRol(seccion) {
  const base = SESION && SESION.rol === "admin" ? "/api/admin/" : "/api/superadmin/";
  return base + seccion;
}

// Períodos del PANEL (Resumen), los mismos cinco de la computadora y con el
// mismo corte: "mes" son 30 días corridos, no el mes del calendario.
const PERIODOS_PANEL = [
  { id: "hoy", nombre: "Hoy" }, { id: "ayer", nombre: "Ayer" },
  { id: "semana", nombre: "Semana" }, { id: "mes", nombre: "Mes" },
  { id: "total", nombre: "Total" },
];

// Guarda el período elegido POR VISTA, para que al volver a entrar siga donde
// lo dejaste en vez de saltar siempre a "Hoy".
const PERIODO_ELEGIDO = {};


function activarChipsPeriodo(vista, alCambiar) {
  document.querySelectorAll(`[data-panel="${vista}"] .periodo-chip`).forEach(chip =>
    chip.addEventListener("click", () => {
      PERIODO_ELEGIDO[vista] = chip.dataset.id;
      alCambiar(chip.dataset.id);
    }));
}


const TABS = {
  "dueño": [
    // Seis botones y ya. Danny (20 ago 2026): "deberia ser solo el boton de
    // resumen, el boton de carreras, el boton ayuda, el boton mi cuenta y el
    // boton mis locales... porque dentro de mis locales seria mas sencillo que
    // yo entrara al local y viera SU HISTORIAL ahi, SUS CAJEROS ahi, SU
    // encargado ahi".
    //
    // El HISTORIAL general se queda ademas, y eso lo pidio el tambien: "para que
    // sea mas rapido y no tener que entrar local a local". Dentro del local se
    // ve el mismo historial pero SOLO de ese local.
    //
    // Cierres, Cajeros e Hipodromos dejan de ser botones sueltos: son cosas DE UN
    // LOCAL, y sueltos obligaban a elegir el local otra vez dentro de cada uno.
    { id: "resumen", icono: "📊", nombre: "Resumen" },
    { id: "historial", icono: "📋", nombre: "Historial" },
    { id: "carreras", icono: "🏁", nombre: "Carreras" },
    { id: "mislocales", icono: "🏪", nombre: "Mis locales" },
    { id: "soporte", icono: "❓", nombre: "Ayuda" },
    { id: "cuenta", icono: "👤", nombre: "Mi cuenta" },
  ],
  "superadmin": [
    { id: "sa_resumen", icono: "📊", nombre: "Resumen" },
    { id: "sa_clientes", icono: "🏢", nombre: "Clientes" },
    { id: "sa_cobranza", icono: "🧾", nombre: "Cobranza" },
    { id: "sa_vendedores", icono: "🛡️", nombre: "Admins" },
    { id: "sa_pagos", icono: "💵", nombre: "Pagos" },
    { id: "sa_notificaciones", icono: "🔔", nombre: "Avisos" },
    { id: "staff_carreras", icono: "🏁", nombre: "Cerrar carrera" },
    { id: "sa_salud", icono: "📡", nombre: "Salud" },
    { id: "sa_cuenta", icono: "👤", nombre: "Mi cuenta" },
  ],
  "admin": [
    { id: "admin_resumen", icono: "📊", nombre: "Resumen" },
    { id: "admin_cartera", icono: "🏢", nombre: "Mi cartera" },
    { id: "sa_cobranza", icono: "🧾", nombre: "Cobranza" },
    // Sin «Equipo»: el Admin ya no tiene a nadie debajo. Sus clientes están en
    // «Mi cartera». Es el mismo criterio que en la computadora, donde tampoco le
    // aparece el botón.
    { id: "admin_pagos", icono: "💰", nombre: "Pagos" },
    { id: "sa_notificaciones", icono: "🔔", nombre: "Avisos" },
    { id: "staff_carreras", icono: "🏁", nombre: "Cerrar carrera" },
    { id: "sa_salud", icono: "📡", nombre: "Salud" },
    { id: "admin_cuenta", icono: "👤", nombre: "Mi cuenta" },
  ],
};

function entrarApp() {
  document.getElementById("pantalla-login").classList.add("oculto");
  document.getElementById("pantalla-app").classList.remove("oculto");
  const barraSup = document.getElementById("barra-superior");
  const barraInf = document.getElementById("barra-inferior");
  barraSup.className = "rol-" + SESION.rol;
  barraInf.className = "rol-" + SESION.rol;

  const tabs = TABS[SESION.rol] || [];
  barraInf.innerHTML = tabs.map(t =>
    `<button class="tab" data-vista="${t.id}"><span class="icono">${t.icono}</span><span>${t.nombre}</span></button>`
  ).join("");
  barraInf.querySelectorAll(".tab").forEach(btn => {
    btn.addEventListener("click", () => irA(btn.dataset.vista));
  });
  irA(tabs[0] ? tabs[0].id : null);
  pintarBotonMoneda();
}

// VENEZUELA: el interruptor de moneda. Danny (14 nov 2026): "La moneda se
// escoge en un switch en todos los tipos de cuenta y se hace la conversion
// automatica, PERO siempre debe salir especificado que se hizo en una u otra
// moneda". El boton dice la moneda en que se esta viendo; cada ticket sigue
// diciendo la suya.
async function pintarBotonMoneda() {
  const b = document.getElementById("btn-moneda");
  if (!b) return;
  let r = null;
  try { r = await api("/api/monedas"); } catch (e) { r = null; }
  const ops = (r && r.opciones) || [];
  if (!ops.length) { b.classList.add("oculto"); return; }
  let actual = localStorage.getItem("st_moneda");
  if (!ops.includes(actual)) { actual = ops[0]; localStorage.setItem("st_moneda", actual); }
  const nombre = { COP: "COP", USD: "US$", VES: "Bs" };
  b.textContent = nombre[actual];
  b.title = actual === "VES" ? "Viendo en bolívares (tasa " + r.tasa_txt + ")"
          : actual === "USD" ? "Viendo en dólares" : "Viendo en pesos";
  b.classList.remove("oculto");
  b.onclick = () => {
    localStorage.setItem("st_moneda", ops[(ops.indexOf(actual) + 1) % ops.length]);
    pintarBotonMoneda();
    irA(VISTA_ACTUAL);
  };
}

function marcarTabActiva(vista) {
  document.querySelectorAll(".tab").forEach(b => {
    b.classList.toggle("activo", b.dataset.vista === vista);
  });
}

// Historial, cierres y cajeros se abren de dos maneras: desde el menu (todos los
// locales) o DESDE UN LOCAL (solo el suyo). En el segundo caso no pasan por irA,
// asi que la barra de abajo no las marca y no habria forma de volver al local:
// este boton es ese camino de vuelta.
// Una hora UTC en la hora DEL TELEFONO de quien mira.
//
// Las horas llegan del servidor en UTC y se convierten aqui, nunca alla. Danny
// (20 ago 2026): "el servidor central va a estar en un huso horario que no
// necesariamente tiene nada que ver con la hora del sistema de cada cliente, que
// es como las horas deben aparecer en cada cajero, dueño, admin y superadmin".
// Formateado en el servidor, un cliente en Bogota veria la hora del VPS.
function horaLocal(isoUtc) {
  // SIEMPRE la hora de Colombia, no la del telefono. Danny (21 ago 2026): "las
  // horas deben convertirse a la hora de COLOMBIA. No del sistema porque este
  // programa es solo para Colombia". Un telefono con la zona mal puesta —o de
  // alguien de viaje— mostraba horas corridas sin que nada lo delatara.
  if (!isoUtc) return "";
  try {
    return new Date(isoUtc).toLocaleTimeString("es-CO", {
      hour: "numeric", minute: "2-digit", timeZone: "America/Bogota" });
  } catch (e) { return ""; }
}


function htmlVolverAlLocal(lid) {
  return lid ? '<button class="btn btn-secundario" id="volver-local"'
             + ' style="margin-bottom:10px">\u2190 Volver al local</button>' : "";
}


function activarVolverAlLocal(lid) {
  const b = document.getElementById("volver-local");
  if (b) b.addEventListener("click", () => vistaLocal(lid));
}


async function irA(vista) {
  if (!vista) return;
  VISTA_ACTUAL = vista;
  GEN_VISTA++;
  VISITA++;
  marcarTabActiva(vista);
  const cont = document.getElementById("contenido");
  cont.innerHTML = '<div class="cargando">Cargando…</div>';
  try {
    await RENDER[vista]();
    GEN_PINTADA = GEN_VISTA;
  } catch (err) {
    cont.innerHTML = `<div class="vacio">⚠ ${err.message}</div>`;
  }
}

// ── Pantallas de detalle ───────────────────────────────────────────────────
// Al tocar un vendedor, un admin o un cliente hay que IR a su ficha, no colgar
// una tarjeta encima de la lista. Antes se hacía con cont.prepend(...), y eso
// tenía dos problemas: la ficha aparecía arriba (lejos de lo que tocaste) y, si
// tocabas varios, se apilaban todas en vez de reemplazarse.
//
// `abrirDetalle` reemplaza el contenido por la ficha y deja un botón de volver
// que vuelve a pintar la vista de donde saliste.
// Los formularios que se abren DENTRO de una ficha (Editar datos, Agregar local,
// Editar locales, Reparto pactado) parecian no hacer nada: se pintan al final de
// una tarjeta larga —doce renglones y nueve botones— asi que en el telefono
// aparecian fuera de pantalla.
//
// En vez de tocar cada sitio que los pinta, se vigila el hueco: cuando se llena,
// se trae a la vista y se le agrega su propio "volver", porque el de arriba sale
// de la ficha entera.
function vigilarHueco(id) {
  const hueco = document.getElementById(id);
  if (!hueco || hueco.dataset.vigilado) return;
  hueco.dataset.vigilado = "1";
  new MutationObserver(() => {
    if (!hueco.innerHTML.trim()) return;
    if (!hueco.querySelector(".volver-ficha")) {
      const b = document.createElement("button");
      b.className = "btn btn-secundario volver-ficha";
      b.style.marginTop = "8px";
      b.textContent = "← Volver a la ficha";
      b.addEventListener("click", () => { hueco.innerHTML = ""; });
      hueco.appendChild(b);
    }
    hueco.scrollIntoView({ behavior: "smooth", block: "start" });
  }).observe(hueco, { childList: true });
}


function abrirDetalle({ titulo, sub, html, volverA }) {
  GEN_VISTA++;
  const destino = volverA || VISTA_ACTUAL;
  setTitulo(titulo, sub);
  const cont = document.getElementById("contenido");
  cont.innerHTML = `
    <button class="btn btn-secundario" id="det-volver">← Volver</button>
    <div id="det-cuerpo" style="margin-top:10px">${html}</div>`;
  cont.scrollTop = 0;
  window.scrollTo({ top: 0 });
  document.getElementById("det-volver").addEventListener("click", () => irA(destino));
  ["cli-form-slot", "vd-form-slot"].forEach(vigilarHueco);
  return document.getElementById("det-cuerpo");
}


function setTitulo(t, sub) {
  // Cada pantalla pone su titulo al abrirse, sea una seccion o una ficha: asi se
  // sabe que se cambio de pantalla (ver GEN_VISTA y refrescoEnVivo).
  GEN_VISTA++;
  document.getElementById("titulo-vista").textContent = t;
  document.getElementById("sub-vista").textContent = sub || "";
}

// Colores por estado (pedido de Danny): verde = plata a favor (el cliente
// perdió), rojo = plata que debemos (ganó y falta pagarle), negro/neutro =
// todavía no se sabe (carrera sin correr). Mismo criterio que el escritorio.
function chipEstado(estado) {
  const map = {
    // Los MISMOS ocho nombres que usa la computadora (core.estado_ticket).
    // Antes acá vivian los viejos —Reembolso, Suspendida, Vencido— y el telefono
    // pintaba de gris un estado que ya no le llegaba nunca.
    // Pagados en rojo, anulados en azul, pendientes en naranja: igual que en la
    // computadora (Danny, 3 nov 2026).
    "ABIERTO": "negro", "PENDIENTE": "naranja", "PERDEDOR": "verde",
    "COBRADO": "rojo", "REEMBOLSADO": "azul",
    "POR REEMBOLSAR": "naranja", "NO RECLAMADO": "gris", "ANULADO": "azul",
  };
  return `<span class="chip chip-${map[estado] || "gris"}">${estado}</span>`;
}

// ── Selector de local (aparece solo si el negocio tiene más de un local) ────
function htmlSelectorLocal(id, locales, actual) {
  // Se muestra SIEMPRE, aunque haya un solo local — así se ve y funciona desde
  // ya, y sigue andando sin tocar nada cuando se agreguen más locales.
  if (!locales.length) return "";
  return `<select id="${id}" style="width:100%;margin-bottom:10px;background:var(--panel);color:var(--texto);border:1px solid var(--borde);border-radius:8px;padding:9px;font-size:13px;">
    <option value="">Todos los locales</option>
    ${locales.map(l => `<option value="${l.id}" ${String(l.id) === String(actual) ? "selected" : ""}>${l.nombre}</option>`).join("")}
  </select>`;
}

// ── Vistas: DUEÑO ─────────────────────────────────────────────────────────
// Los periodos del Resumen del Dueño, los mismos de su panel en la computadora
// (Hoy, Ayer, Semana = 7 dias, Mes = 30 dias, Todo). Danny (19 nov 2026).
const PERIODOS_RESUMEN_DUENO = [
  { id: "hoy", nombre: "Hoy", txt: "hoy" }, { id: "ayer", nombre: "Ayer", txt: "ayer" },
  { id: "semana", nombre: "Semana", txt: "semana" }, { id: "mes", nombre: "Mes", txt: "mes" },
  { id: "todo", nombre: "Todo", txt: "total" },
];

async function vistaResumen() {
  setTitulo("Resumen general", SESION.nombre_negocio || "");
  const locales = await api("/api/dueno/locales");
  let localSel = "";
  async function cargar() {
    // El periodo sobrevive al repintado en vivo (como los filtros del Historial).
    const periodo = PERIODO_ELEGIDO.resumen || "hoy";
    // ENTRE DOS FECHAS (Danny, 19 nov 2026). Mandan sobre los botones.
    const d1 = PERIODO_ELEGIDO.resumen_desde || "", d2 = PERIODO_ELEGIDO.resumen_hasta || "";
    const params = new URLSearchParams({ periodo });
    if (d1) params.set("desde", d1);
    if (d2) params.set("hasta", d2);
    if (localSel) params.set("local_id", localSel);
    const r = await api("/api/dueno/resumen?" + params.toString());
    renderResumen(r, locales, localSel, periodo, d1, d2);
    const sel = document.getElementById("resumen-local");
    if (sel) sel.addEventListener("change", () => { localSel = sel.value; cargar(); });
    document.querySelectorAll("#resumen-periodos .periodo-chip").forEach(chip =>
      chip.addEventListener("click", () => {
        PERIODO_ELEGIDO.resumen = chip.dataset.id;
        PERIODO_ELEGIDO.resumen_desde = PERIODO_ELEGIDO.resumen_hasta = "";
        PERIODO_ELEGIDO.borrador_desde = PERIODO_ELEGIDO.borrador_hasta = undefined;
        cargar();
      }));
    // LAS FECHAS NO RECARGAN SOLAS. Danny (19 nov 2026): "el escoge la fecha
    // solo sin darme chance de yo ponerla". Al cambiar la primera se recargaba
    // la pantalla entera. Ahora se eligen las dos y se aplica con «Ver rango».
    // Lo elegido y sin aplicar se guarda, para que un repintado no lo borre.
    ["resumen-desde", "resumen-hasta"].forEach(id =>
      document.getElementById(id)?.addEventListener("change", () => {
        PERIODO_ELEGIDO.borrador_desde = document.getElementById("resumen-desde").value;
        PERIODO_ELEGIDO.borrador_hasta = document.getElementById("resumen-hasta").value;
      }));
    document.getElementById("resumen-ver-rango")?.addEventListener("click", () => {
      const a = document.getElementById("resumen-desde").value;
      const b = document.getElementById("resumen-hasta").value;
      if (!a && !b) { mostrarError("Elige al menos la fecha «Desde»."); return; }
      PERIODO_ELEGIDO.resumen_desde = a;
      PERIODO_ELEGIDO.resumen_hasta = b;
      cargar();
    });
  }
  await cargar();
}

function renderResumen(r, locales, localSel, periodo = "hoy", d1 = "", d2 = "") {
  const conFechas = !!(d1 || d2);
  const _dm = (f) => f ? f.slice(8, 10) + "/" + f.slice(5, 7) : "";
  const _a = d1 || d2, _b = d2 || d1;
  const txt = conFechas
    ? (_a === _b ? _dm(_a) : _dm(_a < _b ? _a : _b) + " – " + _dm(_a < _b ? _b : _a))
    : (PERIODOS_RESUMEN_DUENO.find(p => p.id === periodo) || PERIODOS_RESUMEN_DUENO[0]).txt;
  document.getElementById("contenido").innerHTML = `
    ${htmlSelectorLocal("resumen-local", locales, localSel)}
    <div class="periodo-chips" id="resumen-periodos">
      ${PERIODOS_RESUMEN_DUENO.map(p => `<div class="periodo-chip${(!conFechas && p.id === periodo) ? " activo" : ""}" data-id="${p.id}">${p.nombre}</div>`).join("")}
    </div>
    <div class="filtros-grid" style="align-items:flex-end">
      <label style="flex:1 1 0;min-width:0;font-size:11px;color:var(--texto-sec)">Desde
        <input type="date" id="resumen-desde" value="${esc(PERIODO_ELEGIDO.borrador_desde ?? d1)}"
               style="display:block;width:100%;min-width:0;margin-top:3px"></label>
      <label style="flex:1 1 0;min-width:0;font-size:11px;color:var(--texto-sec)">Hasta
        <input type="date" id="resumen-hasta" value="${esc(PERIODO_ELEGIDO.borrador_hasta ?? d2)}"
               style="display:block;width:100%;min-width:0;margin-top:3px"></label>
      <button class="btn${conFechas ? " btn-verde" : ""}" id="resumen-ver-rango"
              style="flex:1 1 100%;padding:8px">Ver rango</button>
    </div>
    <div class="kpi-grid">
      <div class="card">
        <div class="card-titulo">Apostado ${txt}</div>
        <div class="card-valor">${r.apostado_hoy_fmt}</div>
      </div>
      <div class="card">
        <div class="card-titulo">Pagado ${txt}</div>
        <div class="card-valor" style="color:#4ADE80">${r.pagado_hoy_fmt}</div>
      </div>
      <div class="card">
        <div class="card-titulo">Utilidad ${txt}</div>
        <div class="card-valor" style="color:${r.utilidad_hoy >= 0 ? '#4ADE80' : '#FCA5A5'}">${r.utilidad_hoy_fmt}</div>
      </div>
      <div class="card">
        <div class="card-titulo">Tu deuda</div>
        <div class="card-valor" style="color:#FBBF24">${r.deuda_fmt}</div>
        ${r.vencido > 0 && r.vencido < r.deuda ? `<div class="card-sub">De eso, ya vencido
          (del cobro del ${esc(r.dia_cobro_txt)}): ${esc(r.vencido_fmt)}</div>` : ""}
      </div>
    </div>
    <div class="card">
      <div class="card-titulo">Tickets ${txt}</div>
      <div class="card-sub">${r.emitidos_hoy} emitidos · ${r.cobrados_hoy ?? 0} cobrados · ${r.anulados_hoy} anulados
        · ${r.vencidos_hoy} vencidos · ${r.reembolso_hoy} reembolsados</div>
      ${r.reembolso_hoy ? `<div class="card-sub">Monto reembolsado: ${r.reembolso_hoy_fmt}</div>` : ""}
    </div>
    <div class="card">
      <div class="card-titulo">Facturas</div>
      <!-- EL PAGO SE REPORTA DESDE LAS FACTURAS (Danny, 19 nov 2026). -->
      ${r.deuda > 0 ? `<button class="btn btn-verde" id="res-pagar"
          style="margin-bottom:8px">\u{1F4B5} Reportar pago a StableTrack</button>
        <div id="res-pago-form"></div>` : ""}
      <div id="res-facturas"><div class="cargando">Cargando…</div></div>
    </div>
  `;
  (async () => {
    const fc = document.getElementById("res-facturas");
    try {
      const rf = await api("/api/dueno/facturas");
      let fs = rf.facturas || [];
      if (localSel) fs = fs.filter(f => String(f.local_id) === String(localSel));
      pintarFacturas(fc, fs, false, true);
    } catch (e) { if (fc) fc.innerHTML = '<div class="vacio">No se pudo cargar.</div>'; }
  })();
  const bpag = document.getElementById("res-pagar");
  if (bpag) bpag.addEventListener("click", () => flujoPagoDueno(
    document.getElementById("res-pago-form"), () => vistaResumen()));
}

// Reportar un pago a StableTrack desde el RESUMEN. Lo primero que pregunta, si
// hay mas de un local, es si paga la deuda completa de todos o la de uno solo.
// Danny (21 ago 2026): "lo primero que te debe preguntar es si deseas cancelar
// la deuda completa por todos los locales o uno en especifico y permitirte
// poner la forma de pago POR LOCAL porque puede ser que sean distintas".
//
// Pagando todos va UN SOLO reporte con el reparto adentro: el encargado
// confirma una vez y bajan todas las deudas por local.
async function flujoPagoDueno(slot, onDone) {
  slot.innerHTML = `<div class="cargando">Cargando tus locales\u2026</div>`;
  let locales;
  try { locales = await api("/api/dueno/locales"); } catch (err) { mostrarError(err.message); return; }
  // SI YA SE FUE DE ESTA PANTALLA, NO SE DIBUJA. Mientras cargaban los locales
  // pudo tocar otra seccion: el formulario quedaba sin donde pintarse y la
  // pagina reventaba por dentro (encontrado recorriendo la pagina, 26 oct 2026).
  if (!slot.isConnected) return;
  // Con un solo local no hay nada que preguntar: es el formulario de siempre.
  if (locales.length <= 1) {
    const l = locales[0] || {};
    flujoPagoSuperior(slot, l.deuda || 0, "Reportar pago a StableTrack",
                      "/api/dueno/pago/reportar", onDone, l.id || null);
    return;
  }
  const total = locales.reduce((a, l) => a + (l.deuda || 0), 0);
  const filaLocal = (l) => `
    <div class="fila-pago" style="display:flex;gap:6px;align-items:center;margin-bottom:6px">
      <div style="flex:1;min-width:0">
        <div style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(l.nombre || "Local")}</div>
        <div class="card-sub">debe ${esc(l.deuda_fmt || "")}</div>
      </div>
      <input type="number" class="pg-monto" data-local="${l.id}" value="${l.deuda || ""}"
             placeholder="0" style="width:96px" inputmode="decimal">
      <input type="text" class="pg-medio" list="medios-pago-sugeridos" value="Efectivo"
             placeholder="Forma de pago" style="width:110px" autocomplete="off">
    </div>`;
  slot.innerHTML = `<div class="card">
    <div class="card-titulo">\u{1F4B8} Reportar pago a StableTrack</div>
    <div class="card-sub" style="margin-bottom:8px">\u00bfQu\u00e9 est\u00e1s pagando?</div>
    <label style="display:block;margin-bottom:4px"><input type="radio" name="pg-alcance"
      value="todos" checked> La deuda completa, de todos mis locales (${esc(fmtMonto(total))})</label>
    <label style="display:block;margin-bottom:8px"><input type="radio" name="pg-alcance"
      value="uno"> Solo la de un local</label>

    <div id="pg-todos">
      <div class="card-sub" style="margin-bottom:6px">Puedes pagar cada local por una v\u00eda distinta.</div>
      ${locales.map(filaLocal).join("")}
      <datalist id="medios-pago-sugeridos">${MEDIOS_PAGO_SUGERIDOS.map(m => `<option value="${m}"></option>`).join("")}</datalist>
      <div style="text-align:right;font-weight:600;margin-top:4px" id="pg-total"></div>
    </div>

    <div id="pg-uno" style="display:none">
      <div class="campo"><label>Local</label>
        <select id="pg-local">${locales.map(l =>
          `<option value="${l.id}" data-deuda="${l.deuda || 0}">${esc(l.nombre || "Local")} \u00b7 debe ${esc(l.deuda_fmt || "")}</option>`).join("")}</select>
      </div>
      ${campoHtml("pg-monto1", "Monto pagado", "", "number")}
      <div class="campo"><label>Forma de pago</label>
        <input type="text" id="pg-medio1" list="medios-pago-sugeridos" value="Efectivo" autocomplete="off">
      </div>
    </div>

    ${campoHtml("pg-nota", "Nota (opcional)")}
    <button class="btn btn-verde" id="pg-enviar" style="margin-top:6px">Reportar pago</button>
    <button class="btn btn-secundario" id="pg-cancel" style="margin-top:6px">Cancelar</button>
    <div class="card-sub" style="margin-top:6px">Queda pendiente hasta que tu encargado confirme
      que el dinero lleg\u00f3. Ah\u00ed baja la deuda.</div>
  </div>`;
  slot.scrollIntoView({ behavior: "smooth", block: "start" });

  const montos = () => Array.from(slot.querySelectorAll(".pg-monto"));
  const recalc = () => {
    const t = montos().reduce((a, i) => a + (Number(i.value) || 0), 0);
    document.getElementById("pg-total").textContent =
      "Total que reportas: " + fmtMonto(t) + "  \u00b7  tu deuda: " + fmtMonto(total);
  };
  montos().forEach(i => i.addEventListener("input", recalc));
  recalc();

  const sel = document.getElementById("pg-local");
  const ponerSugerido = () => {
    const o = sel.options[sel.selectedIndex];
    document.getElementById("pg-monto1").value = Number(o.dataset.deuda) || "";
  };
  sel.addEventListener("change", ponerSugerido);
  ponerSugerido();

  slot.querySelectorAll('input[name="pg-alcance"]').forEach(r =>
    r.addEventListener("change", () => {
      const todos = r.value === "todos" && r.checked;
      document.getElementById("pg-todos").style.display = todos ? "" : "none";
      document.getElementById("pg-uno").style.display = todos ? "none" : "";
    }));

  document.getElementById("pg-cancel").addEventListener("click", () => { slot.innerHTML = ""; });
  document.getElementById("pg-enviar").addEventListener("click", async () => {
    const alcance = slot.querySelector('input[name="pg-alcance"]:checked').value;
    const nota = document.getElementById("pg-nota").value.trim();
    let cuerpo, montoTotal;
    if (alcance === "todos") {
      const reps = [];
      slot.querySelectorAll(".fila-pago").forEach(f => {
        const im = f.querySelector(".pg-monto"), ip = f.querySelector(".pg-medio");
        const m = Number(im.value) || 0;
        if (m > 0) reps.push({ local: Number(im.dataset.local), monto: m,
                               medio: ip.value.trim(),
                               nombre: f.querySelector("div div").textContent.trim() });
      });
      if (!reps.length) { mostrarError("No pusiste monto en ning\u00fan local."); return; }
      montoTotal = reps.reduce((a, r) => a + r.monto, 0);
      if (montoTotal > total &&
          !confirm("Est\u00e1s reportando " + fmtMonto(montoTotal) + " y tu deuda total es "
                   + fmtMonto(total) + ". \u00bfLo reportas igual?")) return;
      if (!confirm("Vas a reportar " + fmtMonto(montoTotal) + " repartido en " + reps.length
                   + " locales:\n\n" + reps.map(r => "  \u00b7 " + r.nombre + ": "
                   + fmtMonto(r.monto) + " por " + (r.medio || "\u2014")).join("\n")
                   + "\n\nCuando tu encargado lo confirme, baja la deuda de cada uno.")) return;
      cuerpo = { monto: 0, nota, repartos: reps };
    } else {
      montoTotal = Number(document.getElementById("pg-monto1").value) || 0;
      if (montoTotal <= 0) { mostrarError("Ingrese el monto pagado."); return; }
      const o = sel.options[sel.selectedIndex];
      const debe = Number(o.dataset.deuda) || 0;
      if (montoTotal > debe &&
          !confirm("Est\u00e1s reportando " + fmtMonto(montoTotal) + " y ese local debe "
                   + fmtMonto(debe) + ". \u00bfLo reportas igual?")) return;
      cuerpo = { monto: montoTotal, nota, local_id: Number(sel.value),
                 medio_pago: document.getElementById("pg-medio1").value.trim() };
    }
    try {
      const r = await api("/api/dueno/pago/reportar", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(cuerpo) });
      alert(r.mensaje || "Pago reportado. Queda pendiente de confirmaci\u00f3n.");
      slot.innerHTML = ""; if (onDone) onDone();
    } catch (err) { mostrarError(err.message); }
  });
}

// LOS FILTROS DEL HISTORIAL SOBREVIVEN AL REFRESCO. Danny (28 oct 2026): "si
// estoy en el historial de tickets y quiero ver por ejemplo los tickets de ayer,
// pasados 15 segundos la pantalla como que se redibuja y me devuelve solo a los
// tickets de hoy". El repintado en vivo vuelve a armar la vista desde cero; aca
// se guarda lo elegido y se repone, mientras se siga en la misma visita (GEN).
// VISITA cambia SOLO al entrar a una seccion desde el menu (irA); GEN_VISTA
// cambia tambien en cada repintado, asi que no sirve para esto.
let VISITA = 0;
let FILTROS_HIST = { gen: -1 };
const CAMPOS_HIST = ["hist-estado", "hist-tipo", "hist-hipodromo", "hist-cajero",
                     "hist-local", "hist-dia", "hist-hasta", "hist-buscar"];

async function vistaHistorial(lidFijo) {
  setTitulo("Historial de tickets", lidFijo ? "Solo este local" : "Todos tus locales");
  const cont = document.getElementById("contenido");
  cont.innerHTML = `<div class="cargando">Cargando…</div>`;
  const [filtros, locales] = await Promise.all([
    api("/api/dueno/historial_filtros"),
    api("/api/dueno/locales"),
  ]);
  const opt = (v, t) => `<option value="${v}">${t}</option>`;
  cont.innerHTML = `
    ${htmlVolverAlLocal(lidFijo)}
    <div class="buscador"><input type="text" id="hist-buscar" placeholder="Buscar código o hipódromo…"></div>
    <div class="periodo-chips" id="hist-periodos">
      ${PERIODOS_HISTORIAL.map(p => `<div class="periodo-chip" data-id="${p.id}">${p.nombre}</div>`).join("")}
    </div>
    <div class="filtros-grid">
      <select id="hist-estado">
        <option value="">Estado: Todos</option>
        ${filtros.estados.map(e => opt(e, e)).join("")}
      </select>
      <select id="hist-tipo">
        <option value="">Tipo: Todos</option>
        ${filtros.tipos.map(t => opt(t, t)).join("")}
      </select>
      <select id="hist-hipodromo">
        <option value="">Hipódromo: Todos</option>
        ${filtros.hipodromos.map(h => opt(h, h)).join("")}
      </select>
      <select id="hist-cajero">
        <option value="">Cajero: Todos</option>
        ${filtros.cajeros.map(c => opt(c.login, c.nombre)).join("")}
      </select>
      ${(locales.length && !lidFijo) ? `<select id="hist-local">
        <option value="">Local: Todos</option>
        ${locales.map(l => opt(l.id, l.nombre)).join("")}
      </select>` : ""}
      <input type="date" id="hist-dia" title="Desde (o un día exacto)">
      <input type="date" id="hist-hasta" title="Hasta — déjalo vacío para ver un solo día">
    </div>
    <button class="btn btn-secundario" id="hist-btn-resumen" style="margin-bottom:8px">📊 Ver resumen</button>
    <div id="hist-resumen"></div>
    <div id="hist-lista"><div class="cargando">Cargando…</div></div>
  `;
  // Arranca en HOY: lo primero que se quiere ver al abrir el historial es el día
  // que está corriendo, no todos los tickets de la historia del negocio. Pero si
  // es el repintado de la MISMA visita, se queda con lo que se había elegido.
  const _mismaVisita = FILTROS_HIST.gen === VISITA && FILTROS_HIST.lid === (lidFijo || null);
  let periodo = (_mismaVisita && FILTROS_HIST.periodo) || "hoy";
  // EL RESUMEN VA CON UN BOTON ARRIBA (Danny, 19 nov 2026): "si hay cientos de
  // tickets en un dia no tiene sentido tener que bajar TODOS para poder ver eso".
  // Abierto o cerrado se recuerda en la misma visita, como los filtros.
  let resumenAbierto = !!(_mismaVisita && FILTROS_HIST.resumenAbierto);
  if (_mismaVisita) {
    CAMPOS_HIST.forEach(id => {
      const el = document.getElementById(id);
      if (el && FILTROS_HIST[id] != null) el.value = FILTROS_HIST[id];
    });
  }
  function pintarChips() {
    document.querySelectorAll("#hist-periodos .periodo-chip").forEach(c =>
      c.classList.toggle("activo", c.dataset.id === periodo
        && !document.getElementById("hist-dia").value
        && !document.getElementById("hist-hasta").value));
  }
  async function cargar() {
    const params = new URLSearchParams();
    const estado = document.getElementById("hist-estado").value;
    const tipo = document.getElementById("hist-tipo").value;
    const hipodromo = document.getElementById("hist-hipodromo").value;
    const cajero = document.getElementById("hist-cajero").value;
    const localSel = document.getElementById("hist-local");
    const dia = document.getElementById("hist-dia").value;
    const diaHasta = document.getElementById("hist-hasta").value;
    const buscar = document.getElementById("hist-buscar").value.trim();
    FILTROS_HIST = { gen: VISITA, lid: lidFijo || null, periodo, resumenAbierto };
    CAMPOS_HIST.forEach(id => {
      const el = document.getElementById(id);
      if (el) FILTROS_HIST[id] = el.value;
    });
    // Las fechas mandan sobre los chips. Con solo la primera es UN día (rango
    // cerrado); con las dos, el rango entre ellas — que es lo que permite la
    // computadora y en el teléfono no se podía. Si vienen al revés, se ordenan
    // solas en vez de devolver una lista vacía sin explicación.
    let desde, hasta;
    if (dia && diaHasta) {
      [desde, hasta] = dia <= diaHasta ? [dia, diaHasta] : [diaHasta, dia];
    } else if (dia) {
      desde = hasta = dia;
    } else if (diaHasta) {
      desde = hasta = diaHasta;
    } else {
      ({ desde, hasta } = rangoPeriodo(periodo));
    }
    if (estado) params.set("estado", estado);
    if (tipo) params.set("tipo", tipo);
    if (hipodromo) params.set("hipodromo", hipodromo);
    if (cajero) params.set("cajero", cajero);
    // DESDE UN LOCAL, SOLO ESE LOCAL. Decia "Solo este local" y mostraba los
    // tickets de todos: el filtro solo salia del desplegable, que arrancaba en
    // "Todos" (encontrado recorriendo la pagina, 27 oct 2026). Cierres y Cajeros
    // ya lo hacian asi.
    if (lidFijo) params.set("local_id", lidFijo);
    else if (localSel && localSel.value) params.set("local_id", localSel.value);
    if (desde) params.set("desde", desde);
    if (hasta) params.set("hasta", hasta);
    if (buscar) params.set("buscar", buscar);
    pintarChips();
    // EL RESUMEN DEL PIE, el mismo de la computadora y con los mismos filtros
    // (Danny, 19 nov 2026: solo se veia entrando al cierre de un local).
    ultimosParams = params.toString();
    const [tickets, resumen] = await Promise.all([
      api("/api/dueno/historial?" + ultimosParams),
      resumenAbierto ? api("/api/dueno/historial_resumen?" + ultimosParams).catch(() => null)
                     : Promise.resolve(null),
    ]);
    const lista = document.getElementById("hist-lista");
    pintarResumen(resumen);
    if (!tickets.length) {
      // Se dice QUÉ período está vacío: "sin tickets" a secas hacía dudar de si
      // el filtro estaba funcionando o si de verdad no había nada.
      const cuando = dia ? `del ${dia}`
        : { hoy: "de hoy", ayer: "de ayer", semana: "de los últimos 7 días",
            mes: "de los últimos 30 días", todo: "" }[periodo];
      lista.innerHTML = `<div class="vacio">No hay tickets ${cuando}${cuando ? "" : "con estos filtros"}.<br>
        <span style="font-size:12px">Pruebe con otro período arriba.</span></div>`;
      return;
    }
    lista.innerHTML = tickets.map((t, i) => `
      <div class="ticket-row ${i % 2 ? 'impar' : 'par'}" data-codigo="${t.codigo}">
        <div class="ticket-top"><span>${t.codigo}</span><span>${t.monto_fmt}</span></div>
        <div class="ticket-bottom">
          <span>${t.cajero} · ${t.hipodromo} · ${t.tipo}${t.carrera_num ? " · Carrera #" + t.carrera_num : ""}</span>
          ${chipEstado(t.estado)}
        </div>
      </div>
    `).join("");
    lista.querySelectorAll(".ticket-row").forEach(row => {
      row.addEventListener("click", () => abrirDetalleTicket(row.dataset.codigo, cargar));
    });
  }
  let ultimosParams = "";
  function pintarResumen(resumen) {
    const resEl = document.getElementById("hist-resumen");
    const btn = document.getElementById("hist-btn-resumen");
    if (btn) btn.textContent = resumenAbierto ? "📊 Ocultar resumen" : "📊 Ver resumen";
    if (resEl) resEl.innerHTML = (resumenAbierto && resumen) ? htmlResumenHistorial(resumen) : "";
  }
  document.getElementById("hist-btn-resumen").addEventListener("click", async () => {
    resumenAbierto = !resumenAbierto;
    FILTROS_HIST.resumenAbierto = resumenAbierto;
    if (!resumenAbierto) { pintarResumen(null); return; }
    const resEl = document.getElementById("hist-resumen");
    if (resEl) resEl.innerHTML = '<div class="cargando">Cargando…</div>';
    let r = null;
    try { r = await api("/api/dueno/historial_resumen?" + ultimosParams); } catch (e) { r = null; }
    pintarResumen(r);
  });
  ["hist-estado", "hist-tipo", "hist-hipodromo", "hist-cajero", "hist-local"]
    .forEach(id => document.getElementById(id)?.addEventListener("change", cargar));
  activarVolverAlLocal(lidFijo);
  // Elegir un chip descarta el día exacto y al revés: son dos formas de decir lo
  // mismo, y tenerlas activas a la vez es lo que confundía.
  document.querySelectorAll("#hist-periodos .periodo-chip").forEach(chip => {
    chip.addEventListener("click", () => {
      periodo = chip.dataset.id;
      document.getElementById("hist-dia").value = "";
      document.getElementById("hist-hasta").value = "";
      cargar();
    });
  });
  document.getElementById("hist-dia").addEventListener("change", cargar);
  document.getElementById("hist-hasta").addEventListener("change", cargar);
  let timer;
  document.getElementById("hist-buscar").addEventListener("input", () => {
    clearTimeout(timer); timer = setTimeout(cargar, 300);
  });
  await cargar();
}

/** El resumen al pie del historial: la cuenta y cuántos tickets hay en cada estado. */
function htmlResumenHistorial(r) {
  return `
    <div class="card">
      <div class="card-titulo">Resumen · ${r.n} ticket${r.n === 1 ? "" : "s"}</div>
      ${r.cuenta.map(c => `
        <div class="fila">
          <div class="fila-izq"><div class="fila-nombre">${esc(c.etiqueta)}</div></div>
          <div class="fila-monto" style="color:${c.color}">${esc(c.valor)}</div>
        </div>`).join("")}
      <div class="fila">
        <div class="fila-izq"><div class="fila-nombre">Utilidad</div></div>
        <div class="fila-monto" style="color:${r.utilidad >= 0 ? "#4ADE80" : "#FCA5A5"}">${esc(r.utilidad_fmt)}</div>
      </div>
      <div style="display:flex; flex-wrap:wrap; gap:4px; margin-top:8px">
        ${r.estados.map(e => `${chipEstado(e.estado)}<span style="color:var(--texto-sec);font-size:11px;margin-right:8px;">×${e.n} · ${esc(e.monto)}</span>`).join("")}
      </div>
    </div>`;
}

// ── Detalle de un ticket: Cobrar / Anular / Solicitar eliminación ───────────
async function abrirDetalleTicket(codigo, alTerminar) {
  const tickets = await api("/api/dueno/historial?buscar=" + encodeURIComponent(codigo));
  const t = tickets.find(x => x.codigo === codigo) || tickets[0];
  if (!t) return;
  const cont = document.getElementById("contenido");
  const detalle = document.createElement("div");
  detalle.className = "card";
  detalle.innerHTML = `
    <div class="card-titulo">Ticket ${t.codigo}</div>
    <div class="card-valor" style="font-size:16px">${t.hipodromo} · ${t.tipo}${t.carrera_num ? " · Carrera #" + t.carrera_num : ""}</div>
    <div class="card-sub">Cajero: ${esc(t.cajero || "")} · ${esc(t.fecha || "")}</div>
    <div class="card-sub">Apostado: ${t.monto_fmt}${t.premio_fmt ? " · Premio: " + t.premio_fmt : ""}</div>
    ${t.caballos ? `<div class="card-sub">Caballos: ${esc(t.caballos)}</div>` : ""}
    ${t.movimiento ? `<div class="card-sub">Pago: ${esc(t.movimiento)}</div>` : ""}
    ${t.pin ? `<div class="card-sub" style="margin-top:6px">PIN:
      <b style="font-family:monospace;letter-spacing:2px;font-size:15px">${esc(t.pin)}</b></div>` : ""}
    <div style="margin-top:6px">${chipEstado(t.estado)}</div>
    <div class="acciones-ticket">
      ${(!t.anulado && !t.cobrado && (t.estado === "PENDIENTE" || t.estado === "POR REEMBOLSAR"))
        // Solo lo que tiene algo que pagar: un ganador o un reembolso. Antes salia
        // tambien en los perdedores y en los que no han corrido, y al tocarlo el
        // servidor decia que no (encontrado recorriendo la pagina, 26 oct 2026).
        ? '<button class="btn btn-verde" id="accion-cobrar">💵 Cobrar ticket</button>' : ""}
      ${!t.anulado ? `<button class="btn btn-ambar" id="accion-anular">🚫 ${
        t.cobrado ? "Anular (revierte el cobro)" : "Anular ticket"}</button>` : ""}
      ${(!t.cobrado) ? '<button class="btn btn-rojo" id="accion-eliminar">🗑 Solicitar eliminación</button>' : ""}
      <button class="btn btn-secundario" id="accion-cerrar">Cerrar</button>
    </div>
    ${!t.anulado ? '<div class="card-sub" style="margin-top:6px">Anular NO baja la comisión que le pagas a StableTrack: esa se cobra sobre lo apostado.</div>' : ""}
  `;
  detalle.dataset.ficha = "1";
  cont.prepend(detalle);
  detalle.scrollIntoView({ behavior: "smooth", block: "start" });

  async function accionar(endpoint, titulo, texto, textoOk, claseOk) {
    const r = await mostrarModal({ titulo, texto, pedirClave: true, textoOk, claseOk,
      etiquetaClave: "Tu contraseña de dueño" });
    if (!r.ok) return;
    try {
      const resp = await api(endpoint, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ codigo: t.codigo, password: r.clave }),
      });
      alert(resp.mensaje || "Listo.");
      detalle.remove();
      if (alTerminar) alTerminar();
    } catch (err) {
      mostrarError(err.message);
    }
  }
  document.getElementById("accion-cobrar")?.addEventListener("click", () => accionar(
    "/api/dueno/ticket/cobrar", "Cobrar ticket",
    `¿Marcar como COBRADO el ticket ${t.codigo}?\nPremio a pagar: ${t.premio_fmt}`,
    "Cobrar", "btn-verde"));
  document.getElementById("accion-anular")?.addEventListener("click", () => accionar(
    "/api/dueno/ticket/anular", "Anular ticket",
    `¿ANULAR el ticket ${t.codigo}?${t.cobrado ? "\nEste ticket ya estaba cobrado; se revierte el cobro." : ""}`,
    "Anular", "btn-ambar"));
  document.getElementById("accion-eliminar")?.addEventListener("click", () => accionar(
    "/api/dueno/ticket/solicitar_eliminacion", "Solicitar eliminación",
    `¿Enviar al equipo de StableTrack la solicitud de ELIMINAR el ticket ${t.codigo}?`,
    "Enviar solicitud", "btn-rojo"));
  document.getElementById("accion-cerrar").addEventListener("click", () => detalle.remove());
}

const PERIODOS_CIERRE = [
  { id: "hoy", nombre: "Hoy", dias: 1 },
  { id: "semana", nombre: "7 días", dias: 7 },
  { id: "mes", nombre: "30 días", dias: 30 },
  { id: "todo", nombre: "Todo", dias: -1 },
];

// Períodos del HISTORIAL. Incluye "Ayer", que es un rango cerrado (no "los últimos
// N días"), por eso cada uno define su propio desde/hasta en vez de solo un número
// de días: poner únicamente "desde" hacía que siguieran saliendo todos los tickets
// posteriores a esa fecha, que es lo que se veía como "no filtra".
const PERIODOS_HISTORIAL = [
  { id: "hoy", nombre: "Hoy" },
  { id: "ayer", nombre: "Ayer" },
  { id: "semana", nombre: "7 días" },
  { id: "mes", nombre: "30 días" },
  { id: "todo", nombre: "Todo" },
];

/** Fecha local en YYYY-MM-DD, corriendo `dias` hacia atrás. Se usa la fecha LOCAL
 *  y no toISOString() porque este último da la fecha UTC: de noche adelanta un día
 *  y "Hoy" mostraba los tickets de mañana. */
function fechaLocal(dias = 0) {
  const d = new Date();
  d.setDate(d.getDate() - dias);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** {desde, hasta} de un período del historial. */
function rangoPeriodo(id) {
  switch (id) {
    case "hoy":    return { desde: fechaLocal(0), hasta: fechaLocal(0) };
    case "ayer":   return { desde: fechaLocal(1), hasta: fechaLocal(1) };
    case "semana": return { desde: fechaLocal(6), hasta: fechaLocal(0) };
    case "mes":    return { desde: fechaLocal(29), hasta: fechaLocal(0) };
    default:       return { desde: "", hasta: "" };
  }
}

async function vistaCierres(lidFijo) {
  setTitulo("Cierres por caja");
  const cont = document.getElementById("contenido");
  const locales = await api("/api/dueno/locales");
  cont.innerHTML = `
    ${htmlVolverAlLocal(lidFijo)}
    ${lidFijo ? "" : htmlSelectorLocal("cierre-local", locales, "")}
    <div class="periodo-chips" id="cierre-periodos">
      ${PERIODOS_CIERRE.map(p => `<div class="periodo-chip" data-id="${p.id}">${p.nombre}</div>`).join("")}
    </div>
    <div id="cierre-lista"><div class="cargando">Cargando…</div></div>
    <div id="cierre-patron"></div>
    <div id="cierre-notas"></div>
    <button class="btn btn-secundario" id="cierre-pdf" style="margin-top:10px;">📥 Descargar cierre (PDF)</button>
  `;
  let periodoActivo = "semana";
  let localSel = lidFijo ? String(lidFijo) : "";
  async function cargar() {
    document.querySelectorAll("#cierre-periodos .periodo-chip").forEach(c =>
      c.classList.toggle("activo", c.dataset.id === periodoActivo));
    const p = PERIODOS_CIERRE.find(x => x.id === periodoActivo);
    const lista = document.getElementById("cierre-lista");
    lista.innerHTML = '<div class="cargando">Cargando…</div>';
    const params = new URLSearchParams({ dias: p.dias });
    if (localSel) params.set("local_id", localSel);
    const [filas, notas] = await Promise.all([
      api("/api/dueno/cierres?" + params.toString()),
      api("/api/dueno/cierres/notas?" + params.toString()),
    ]);
    if (!filas.length) { lista.innerHTML = '<div class="vacio">No hay cierres en este período.</div>'; }
    else {
      lista.innerHTML = filas.map(f => `
        <div class="fila" style="flex-direction:column; align-items:stretch; gap:6px;">
          <div style="display:flex; justify-content:space-between;">
            <div class="fila-izq">
              <div class="fila-nombre">${f.nombre}</div>
              <div class="fila-detalle">${f.tickets} tickets · apostado ${f.apostado_fmt}</div>
            </div>
            <div class="fila-monto" style="color:${f.utilidad >= 0 ? '#4ADE80' : '#FCA5A5'}">${f.utilidad_fmt}</div>
          </div>
          <div style="display:flex; flex-wrap:wrap; gap:4px;">
            ${f.estados_resumen.map(e => `${chipEstado(e.estado)}<span style="color:var(--texto-sec);font-size:11px;margin-right:8px;">×${e.n}</span>`).join("")}
          </div>
          <!-- LO QUE EL CAJERO CONTO. Lo de arriba es la cuenta del sistema;
               esto es la realidad de la gaveta, y verlas juntas es todo el
               punto. Una caja sin cerrar dice "sin cerrar" y no un cero: un
               cero diria que conto y le falto todo. -->
          <div class="fila-detalle" style="border-top:1px solid var(--borde);padding-top:5px">
            ${f.cerro
              ? `contó <b>${esc(f.contado_fmt)}</b> · <span style="color:${
                  f.diferencia === 0 ? "#4ADE80" : (f.diferencia < 0 ? "#FCA5A5" : "#FBBF24")
                }">${esc(f.diferencia_fmt)}</span>`
              : `<span style="color:var(--texto-sec)">todavía no cierra su caja</span>`}
          </div>
        </div>
      `).join("");
    }
    // EL PATRON DE CADA CAJERO. Danny: "lo que importa no es una diferencia
    // suelta sino el patron (el mismo cajero descuadrando siempre para el mismo
    // lado)". Igual que en la computadora.
    const patEl = document.getElementById("cierre-patron");
    if (patEl) {
      let pat = [];
      try { pat = await api("/api/dueno/cierres/patron" + (localSel ? `?local_id=${localSel}` : "")); }
      catch (e) { pat = []; }
      const colorSesgo = { "siempre falta": "#FCA5A5", "siempre sobra": "#FBBF24",
                           "mezclado": "var(--texto)", "cuadra": "#4ADE80" };
      patEl.innerHTML = pat.length ? `
        <div class="card" style="margin-top:10px">
          <div class="card-titulo">📊 Cómo cierra cada cajero (30 días)</div>
          ${pat.map(d => `
            <div class="fila">
              <div class="fila-izq">
                <div class="fila-nombre">${esc(d.cajero || d.caja_id)}</div>
                <div class="fila-detalle">${d.cierres} cierre(s) · cuadró ${d.cuadrados} ·
                  faltó ${d.faltantes} · sobró ${d.sobrantes}</div>
              </div>
              <div style="text-align:right">
                <div class="fila-monto" style="color:${colorSesgo[d.sesgo] || "var(--texto)"}">${esc(d.total_fmt)}</div>
                <div class="fila-detalle" style="color:${colorSesgo[d.sesgo] || "var(--texto-sec)"}">${esc(d.sesgo)}</div>
              </div>
            </div>`).join("")}
          <div class="card-sub" style="margin-top:6px">«Siempre falta» o «siempre sobra»
            es lo que hay que mirar: un descuadre suelto le pasa a cualquiera, el mismo
            error repetido para el mismo lado no.</div>
        </div>` : "";
    }

    const notasEl = document.getElementById("cierre-notas");
    notasEl.innerHTML = notas.length ? `
      <div class="card" style="margin-top:10px;">
        <div class="card-titulo">📝 Notas</div>
        ${notas.map(n => `<div class="card-sub">${n.fecha} — ${n.texto}</div>`).join("")}
      </div>` : "";
  }
  activarVolverAlLocal(lidFijo);
  document.getElementById("cierre-local")?.addEventListener("change", (e) => { localSel = e.target.value; cargar(); });
  document.querySelectorAll("#cierre-periodos .periodo-chip").forEach(chip => {
    chip.addEventListener("click", () => { periodoActivo = chip.dataset.id; cargar(); });
  });
  document.getElementById("cierre-pdf").addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    const p = PERIODOS_CIERRE.find(x => x.id === periodoActivo);
    const params = new URLSearchParams({ dias: p.dias });
    if (localSel) params.set("local_id", localSel);
    const textoOriginal = btn.textContent;
    btn.textContent = "Generando…"; btn.disabled = true;
    try {
      await descargarArchivo("/api/dueno/cierres/pdf?" + params.toString(), "cierre.pdf");
    } catch (err) {
      mostrarError(err.message);
    } finally {
      btn.textContent = textoOriginal; btn.disabled = false;
    }
  });
  await cargar();
}

// ── Descarga un archivo protegido por el token de sesión (PDF, etc.) ────────
async function descargarArchivo(path, nombrePorDefecto) {
  const headers = SESION ? { Authorization: "Bearer " + SESION.token } : {};
  const r = await fetch(path, { headers });
  if (!r.ok) throw new Error("No se pudo generar el archivo.");
  const blob = await r.blob();
  const cd = r.headers.get("Content-Disposition") || "";
  const m = cd.match(/filename="?([^"]+)"?/);
  const nombre = m ? m[1] : nombrePorDefecto;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = nombre;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

// ── Carreras: cerrar o suspender manualmente ─────────────────────────────────
// Las pistas que el dueño tiene abiertas y lo que busco en «Cerrar carrera»:
// sobreviven al refresco y a cerrar/suspender (Danny, 27 oct 2026).
const DESPLEGADAS_DUENO = new Set();
let BUSQUEDA_DUENO = "";

async function vistaCarreras() {
  setTitulo("Cerrar carrera");
  const cont = document.getElementById("contenido");
  cont.innerHTML = `<div class="cargando">Cargando…</div>`;
  const locales = await api("/api/dueno/locales");
  let localSel = "";
  const barraLocal = locales.length ? `
    <select id="carreras-local" style="width:100%;margin-bottom:10px;background:var(--panel);color:var(--texto);border:1px solid var(--borde);border-radius:8px;padding:9px;">
      <option value="">Alcance: TODOS los locales</option>
      ${locales.map(l => `<option value="${l.id}">Alcance: solo ${l.nombre}</option>`).join("")}
    </select>` : "";
  cont.innerHTML = `
    ${barraLocal}
    <div class="card-sub" style="margin-bottom:8px">Las pistas van por hora: primero
      la que corre antes. Las marcadas <b>YA CORRIÓ</b> pasaron su hora y nadie las
      resolvió — son las que hay que suspender si la suspendieron después de correr.</div>
    <div class="buscador"><input type="text" id="carreras-buscar" placeholder="Buscar hipódromo o número de carrera…"></div>
    <div id="carreras-lista"><div class="cargando">Cargando…</div></div>
  `;
  const selLocal = document.getElementById("carreras-local");
  if (selLocal) selLocal.addEventListener("change", () => { localSel = selLocal.value; cargar(); });
  let hipsCache = [];
  // Que pistas estan DESPLEGADAS. Arranca vacio: se ve la lista de pistas y las
  // carreras aparecen al tocar la que interesa. En el telefono importa mas que en
  // el escritorio: 50 pistas por 8-14 carreras es un scroll interminable, con
  // botones de Cerrar y Suspender a un dedo de distancia todo el camino.
  const desplegadas = DESPLEGADAS_DUENO;   // sobreviven al refresco (ver DESPLEGADAS_SC)

  function pintar() {
    const q = document.getElementById("carreras-buscar").value.trim().toLowerCase();
    const lista = document.getElementById("carreras-lista");
    let hips = hipsCache;
    if (q) {
      hips = hipsCache.map(h => ({
        ...h,
        carreras: h.nombre.toLowerCase().includes(q)
          ? h.carreras
          : h.carreras.filter(c => String(c.numero).includes(q)),
      })).filter(h => h.carreras.length);
      // Buscaste su nombre: la abrimos sola. Volver a tocar para ver lo que
      // acabas de pedir no tiene sentido.
      hips.forEach(h => { if (h.nombre.toLowerCase().includes(q)) desplegadas.add(h.codigo); });
    }
    if (!hips.length) {
      lista.innerHTML = q
        ? '<div class="vacio">Sin carreras que coincidan con la búsqueda.</div>'
        : '<div class="vacio">✓ No hay carreras abiertas en este momento — ya cerraron todas o falta que empiece el día.</div>';
      return;
    }
    lista.innerHTML = hips.map(h => `
      <div class="hip-card">
        <div class="hip-card-head" data-abrir="${h.codigo}" style="cursor:pointer">
          <div class="hip-card-nombre">${desplegadas.has(h.codigo) ? "\u25be" : "\u25b8"} ${h.nombre}
            <span style="font-weight:400;opacity:.7"> \u00b7 ${h.carreras.length} abiertas</span>
          </div>
          <!-- TODA LA PISTA DE UNA VEZ. En el escritorio existian desde hace
               tiempo; aqui habia que ir carrera por carrera, y es justo fuera del
               local donde hace falta: si se cae una fuente o el hipodromo suspende
               la jornada, nadie quiere pulsar quince veces desde el celular — y
               cada pulsacion de mas es una carrera que sigue aceptando apuestas. -->
          <div class="carrera-fila-botones">
            <button class="btn-mini ambar" data-todas="suspender"
                    data-hip="${h.codigo}" data-nombre="${h.nombre}"
                    data-n="${h.carreras.length}">Suspender todas</button>
            ${/* CERRAR TODAS <-> REABRIR TODAS (Danny, 29 oct 2026: "si yo
                   cierro manualmente todas las carreras, el boton de Cerrar
                   todas debe suplantarse por uno que diga Reabrir todas").
                   Cuando ya no queda nada por cerrar y hay cerradas por ti, el
                   de cerrar no serviria para nada. Los de cada carrera no se
                   tocan: se sigue pudiendo reabrir solo las que se quiera. */
              h.carreras.every(c => c.ya_corrio) && h.carreras.some(c => c.cerrada_aqui) ? `
            <button class="btn-mini verde" data-todas="reabrir"
                    data-hip="${h.codigo}" data-nombre="${h.nombre}"
                    data-n="${h.carreras.filter(c => c.cerrada_aqui).length}">Reabrir todas</button>` : `
            <button class="btn-mini rojo" data-todas="cerrar"
                    data-hip="${h.codigo}" data-nombre="${h.nombre}"
                    data-n="${h.carreras.length}">Cerrar todas</button>`}
          </div>
        </div>
        ${!desplegadas.has(h.codigo) ? "" : h.carreras.map(c => `
          <div class="carrera-fila"${c.ya_corrio ? ' style="opacity:.75"' : ""}>
            <div class="carrera-fila-info">Carrera ${c.numero}${
              c.hora_utc ? " · " + horaLocal(c.hora_utc) : ""}${
              c.cerrada_aqui ? ' <span class="chip chip-verde">CERRADA POR TI</span>'
              : c.suspendida_aqui ? ' <span class="chip chip-ambar">SUSPENDIDA</span>'
              : c.ya_corrio ? ' <span class="chip chip-naranja">YA CORRIÓ</span>' : ""}</div>
            <div class="carrera-fila-botones">
              ${c.cerrada_aqui ? `
              <!-- Cerrar es reversible mientras no arranque; suspender no lo es
                   nunca. Por eso Reabrir sale solo si esta CERRADA, y en su
                   lugar: no se ofrecen las dos cosas a la vez. -->
              <button class="btn-mini verde" data-accion="reabrir" data-hip="${h.codigo}" data-nombre="${h.nombre}"
                      data-num="${c.numero}" data-dbid="${c.db_id}">Reabrir</button>` : `
              <button class="btn-mini rojo" data-accion="cerrar" data-hip="${h.codigo}" data-nombre="${h.nombre}"
                      data-num="${c.numero}" data-dbid="${c.db_id}">Cerrar</button>`}
              <button class="btn-mini ambar" data-accion="suspender" data-hip="${h.codigo}" data-nombre="${h.nombre}"
                      data-num="${c.numero}" data-dbid="${c.db_id}">Suspender</button>
            </div>
          </div>
        `).join("")}
      </div>
    `).join("");
    // Abrir/cerrar la pista al tocar su fila. Los botones de "Cerrar todas" y
    // "Suspender todas" viven DENTRO de la cabecera, asi que hay que dejarlos
    // pasar: si el toque cayo en un boton, no se despliega nada.
    lista.querySelectorAll("[data-abrir]").forEach(cab => {
      cab.addEventListener("click", (ev) => {
        if (ev.target.closest("button")) return;
        const cod = cab.dataset.abrir;
        if (desplegadas.has(cod)) desplegadas.delete(cod); else desplegadas.add(cod);
        pintar();
      });
    });
    lista.querySelectorAll("button[data-accion]").forEach(btn => {
      btn.addEventListener("click", () => accionarCarrera(btn.dataset, localSel, cargar));
    });
    lista.querySelectorAll("button[data-todas]").forEach(btn => {
      btn.addEventListener("click", () => accionarHipodromo(btn.dataset, localSel, cargar));
    });
  }

  // Despues de cerrar o suspender se vuelve a cargar AQUI MISMO: sin «Cargando…»
  // y sin volver arriba (Danny, 27 oct 2026: "siempre que se hagan cambios debe
  // permanecer en la misma pestaña o seccion").
  async function cargar() {
    const lista = document.getElementById("carreras-lista");
    if (!hipsCache.length) lista.innerHTML = '<div class="cargando">Cargando…</div>';
    const yc = cont.scrollTop, y = window.scrollY;
    hipsCache = await api("/api/dueno/carreras_cerrables" + (localSel ? `?local_id=${localSel}` : ""));
    pintar();
    cont.scrollTop = yc; window.scrollTo(0, y);
  }
  const _buscarD = document.getElementById("carreras-buscar");
  _buscarD.value = BUSQUEDA_DUENO;
  _buscarD.addEventListener("input", () => { BUSQUEDA_DUENO = _buscarD.value; pintar(); });
  await cargar();
}

async function accionarCarrera(ds, localSel, alTerminar) {
  const esCierre = ds.accion === "cerrar";
  const esReapertura = ds.accion === "reabrir";
  const donde = localSel ? "el local seleccionado" : "TODOS los locales";
  const r = await mostrarModal({
    titulo: esReapertura ? "Reabrir carrera" : esCierre ? "Cerrar carrera" : "Suspender carrera",
    texto: esReapertura
      ? `¿Volver a abrir la carrera #${ds.num} de ${ds.nombre}?\nVuelve a aceptar apuestas en ${donde}.`
      : esCierre
      ? `¿Cerrar la carrera #${ds.num} de ${ds.nombre}?\nDejará de aceptar apuestas en ${donde}.`
      : `¿Marcar SUSPENDIDA la carrera #${ds.num} de ${ds.nombre}?\nSe DEVUELVE el dinero (reembolso) de los tickets en ${donde}.`,
    pedirClave: true,
    textoOk: esReapertura ? "Reabrir" : esCierre ? "Cerrar" : "Suspender",
    claseOk: esReapertura ? "btn-verde" : esCierre ? "btn-rojo" : "btn-ambar",
    etiquetaClave: "Tu contraseña de dueño",
  });
  if (!r.ok) return;
  try {
    const resp = await api(esReapertura ? "/api/dueno/reabrir_carrera"
                           : esCierre ? "/api/dueno/cerrar_carrera" : "/api/dueno/suspender_carrera", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        db_id: Number(ds.dbid), track_codigo: ds.hip, numero: Number(ds.num),
        hipodromo_nombre: ds.nombre, local_id: localSel ? Number(localSel) : null,
        password: r.clave,
      }),
    });
    alert(resp.mensaje || "Listo.");
    alTerminar();
  } catch (err) {
    mostrarError(err.message);
  }
}

async function accionarHipodromo(ds, localSel, alTerminar) {
  // Toda la pista de una vez. Pide la clave IGUAL que la de una sola carrera \u2014
  // aqui con mas razon: suspender una pista entera devuelve el dinero de todos
  // sus tickets, y eso no se deshace.
  const esCierre = ds.todas === "cerrar";
  const esReapertura = ds.todas === "reabrir";
  const donde = localSel ? "el local seleccionado" : "TODOS los locales";
  const r = await mostrarModal({
    titulo: esReapertura ? "Reabrir TODA la pista"
            : esCierre ? "Cerrar TODA la pista" : "Suspender TODA la pista",
    texto: esReapertura
      ? `\u00bfVolver a abrir las ${ds.n} carreras que cerraste de ${ds.nombre}?\nVuelven a aceptar apuestas en ${donde}.`
      : esCierre
      ? `\u00bfCerrar las ${ds.n} carreras abiertas de ${ds.nombre}?\nDejar\u00e1n de aceptar apuestas en ${donde}.`
      : `\u00bfMarcar SUSPENDIDAS las ${ds.n} carreras abiertas de ${ds.nombre}?\nSe DEVUELVE el dinero (reembolso) de sus tickets en ${donde}.\n\nEsto no se puede deshacer.`,
    pedirClave: true,
    textoOk: esReapertura ? "Reabrir todas" : esCierre ? "Cerrar todas" : "Suspender todas",
    claseOk: esReapertura ? "btn-verde" : esCierre ? "btn-rojo" : "btn-ambar",
    etiquetaClave: "Tu contrase\u00f1a de due\u00f1o",
  });
  if (!r.ok) return;
  try {
    const resp = await api(esReapertura ? "/api/dueno/reabrir_hipodromo"
                           : esCierre ? "/api/dueno/cerrar_hipodromo"
                                      : "/api/dueno/suspender_hipodromo", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        track_codigo: ds.hip, hipodromo_nombre: ds.nombre,
        local_id: localSel ? Number(localSel) : null, password: r.clave,
      }),
    });
    alert(resp.mensaje || "Listo.");
    alTerminar();
  } catch (err) {
    mostrarError(err.message);
  }
}

// \u2500\u2500 Cerrar carrera: Admin y Superadmin \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
// Danny (20 ago 2026): "en Admin y Superadmin debe existir la opcion tambien de
// suspender o cerrar una carrera manualmente, esto es solo para tenerlo de
// respaldo por si alguna razon el programa llegara a fallar".
//
// El alcance es GLOBAL, y esa es LA diferencia con el del Dueno: el Dueno cierra
// para SUS locales porque puede ser una decision comercial suya; aca se cierra
// porque la carrera realmente no corrio, y eso vale para todo el mundo.
// Las pistas que el Superadmin tiene abiertas en «Cerrar carrera», y lo que
// busco. Duran mientras la pagina este abierta: el refresco en vivo vuelve a
// pintar la seccion y no debe cerrarlas ni borrar la busqueda (Danny, 27 oct
// 2026: "tira un parpadeo cada ciertos segundos").
const DESPLEGADAS_SC = new Set();
let BUSQUEDA_SC = "";

async function vistaStaffCarreras() {
  setTitulo("Cerrar carrera");
  const cont = document.getElementById("contenido");
  cont.innerHTML = `
    <div class="buscador"><input type="text" id="sc-buscar" placeholder="Buscar hip\u00f3dromo o n\u00famero de carrera\u2026"></div>
    <div id="sc-lista"><div class="cargando">Cargando\u2026</div></div>`;

  let hips = [];
  // Que pistas estan DESPLEGADAS. Arranca vacio: se ve la lista de pistas y las
  // carreras aparecen al tocar la que interesa. En el telefono importa mas que en
  // el escritorio: 50 pistas por 8-14 carreras es un scroll interminable, con
  // botones de Cerrar y Suspender a un dedo de distancia todo el camino.
  // Fuera de la funcion (ver DESPLEGADAS_SC): si viviera aqui, cada refresco
  // en vivo cerraba las pistas que el Superadmin tenia abiertas.
  const desplegadasSC = DESPLEGADAS_SC;

  function pintar() {
    const q = document.getElementById("sc-buscar").value.trim().toLowerCase();
    const lista = document.getElementById("sc-lista");
    let vistas = hips;
    if (q) {
      vistas = hips.map(h => ({
        ...h,
        carreras: h.nombre.toLowerCase().includes(q)
          ? h.carreras
          : h.carreras.filter(c => String(c.numero).includes(q)),
      })).filter(h => h.carreras.length);
      vistas.forEach(h => { if (h.nombre.toLowerCase().includes(q)) desplegadasSC.add(h.codigo); });
    }
    if (!vistas.length) {
      lista.innerHTML = q
        ? '<div class="vacio">Sin carreras que coincidan con la b\u00fasqueda.</div>'
        : '<div class="vacio">\u2713 No hay carreras abiertas en este momento.</div>';
      return;
    }
    lista.innerHTML = vistas.map(h => `
      <div class="hip-card">
        <div class="hip-card-head" data-abrir="${esc(h.codigo || "")}" style="cursor:pointer">
          <div class="hip-card-nombre">${desplegadasSC.has(h.codigo) ? "\u25be" : "\u25b8"} ${esc(h.nombre)}
            <span style="font-weight:400;opacity:.7"> \u00b7 ${h.carreras.length} abiertas</span>
          </div>
          <!-- TODA LA PISTA (Danny, 27 oct 2026: "la version de telefono tambien
               debe tener lo de suspender todas"). Un solo aviso a Telegram. -->
          <div class="carrera-fila-botones">
            <button class="btn-mini ambar" data-pista="suspender" data-hip="${esc(h.codigo || "")}"
                    data-nombre="${esc(h.nombre)}">Suspender todas</button>
            ${/* Igual que en el del dueño: cerradas todas, el boton se suplanta. */
              h.carreras.every(c => c.ya_corrio) && h.carreras.some(c => c.cerrada_global) ? `
            <button class="btn-mini verde" data-pista="reabrir" data-hip="${esc(h.codigo || "")}"
                    data-nombre="${esc(h.nombre)}">Reabrir todas</button>` : `
            <button class="btn-mini rojo" data-pista="cerrar" data-hip="${esc(h.codigo || "")}"
                    data-nombre="${esc(h.nombre)}">Cerrar todas</button>`}
          </div>
        </div>
        ${!desplegadasSC.has(h.codigo) ? "" : h.carreras.map(c => `
          <div class="carrera-fila"${c.ya_corrio ? ' style="opacity:.75"' : ""}>
            <div class="carrera-fila-info">Carrera ${c.numero}${
              c.hora_utc ? " \u00b7 " + horaLocal(c.hora_utc) : ""}${
              c.cerrada_global ? ' <span class="chip chip-verde">CERRADA A MANO</span>'
              : c.ya_corrio ? ' <span class="chip chip-naranja">YA CORRI\u00d3</span>' : ""}</div>
            <div class="carrera-fila-botones">
              ${c.cerrada_global ? `
              <button class="btn-mini verde" data-accion="reabrir" data-nombre="${esc(h.nombre)}"
                      data-hip="${esc(h.codigo || "")}"
                      data-num="${c.numero}" data-dbid="${c.db_id}">Reabrir</button>` : `
              <button class="btn-mini rojo" data-accion="cerrar" data-nombre="${esc(h.nombre)}"
                      data-hip="${esc(h.codigo || "")}"
                      data-num="${c.numero}" data-dbid="${c.db_id}">Cerrar</button>`}
              <button class="btn-mini ambar" data-accion="suspender" data-nombre="${esc(h.nombre)}"
                      data-hip="${esc(h.codigo || "")}"
                      data-num="${c.numero}" data-dbid="${c.db_id}">Suspender</button>
            </div>
          </div>`).join("")}
      </div>`).join("");
    lista.querySelectorAll("[data-abrir]").forEach(cab => {
      cab.addEventListener("click", (ev) => {
        if (ev.target.closest("button")) return;
        const cod = cab.dataset.abrir;
        if (desplegadasSC.has(cod)) desplegadasSC.delete(cod); else desplegadasSC.add(cod);
        pintar();
      });
    });
    lista.querySelectorAll("button[data-accion]").forEach(btn =>
      btn.addEventListener("click", () => accionarCarreraStaff(btn.dataset, cargar)));
    lista.querySelectorAll("button[data-pista]").forEach(btn =>
      btn.addEventListener("click", () => {
        const h = hips.find(x => (x.codigo || "") === btn.dataset.hip);
        accionarPistaStaff(btn.dataset, (h ? h.carreras : []).filter(c => !c.ya_corrio), cargar);
      }));
  }

  // Despues de cerrar o suspender se vuelve a cargar AQUI MISMO: sin \u00abCargando\u2026\u00bb
  // y sin volver arriba (Danny, 27 oct 2026).
  async function cargar() {
    if (!hips.length) document.getElementById("sc-lista").innerHTML = '<div class="cargando">Cargando\u2026</div>';
    const yc = cont.scrollTop, y = window.scrollY;
    try { hips = await api("/api/staff/carreras_cerrables"); }
    catch (err) { mostrarError(err.message); hips = []; }
    pintar();
    cont.scrollTop = yc; window.scrollTo(0, y);
  }
  const _buscar = document.getElementById("sc-buscar");
  _buscar.value = BUSQUEDA_SC;
  _buscar.addEventListener("input", () => { BUSQUEDA_SC = _buscar.value; pintar(); });
  await cargar();
}

async function accionarPistaStaff(ds, carreras, alTerminar) {
  const esCierre = ds.pista === "cerrar";
  // REABRIR TODA LA PISTA. Va por su propia ruta y NO manda la lista de
  // carreras: cuales se reabren lo decide el servidor, que vuelve a pedir la
  // lista y toma las que estan cerradas a mano. Asi un pedido no puede nombrar
  // carreras que quien llama no esta viendo.
  if (ds.pista === "reabrir") {
    const rr = await mostrarModal({
      titulo: "Reabrir TODA la pista",
      texto: `\u00bfVolver a abrir todas las carreras cerradas a mano de ${ds.nombre}?\nVuelven a aceptar apuestas para TODOS los clientes.`,
      pedirClave: true, textoOk: "Reabrir todas", claseOk: "btn-verde",
      etiquetaClave: "Tu contrase\u00f1a",
    });
    if (!rr.ok) return;
    try {
      const resp = await api("/api/staff/pista/reabrir", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          track_codigo: ds.hip || "", hipodromo_nombre: ds.nombre, password: rr.clave,
        }),
      });
      alert(resp.mensaje || "Listo.");
      alTerminar();
    } catch (err) { mostrarError(err.message); }
    return;
  }
  if (!carreras.length) { alert(`${ds.nombre} ya no tiene carreras por cerrar.`); return; }
  const r = await mostrarModal({
    titulo: esCierre ? "Cerrar TODA la pista" : "Suspender TODA la pista",
    texto: esCierre
      ? `\u00bfCerrar las ${carreras.length} carreras que le quedan a ${ds.nombre}?\nDejar\u00e1n de aceptar apuestas para TODOS los clientes.`
      : `\u00bfMarcar SUSPENDIDAS las ${carreras.length} carreras que le quedan a ${ds.nombre}?\nSe DEVUELVE el dinero de sus tickets, para TODOS los clientes.`,
    pedirClave: true,
    textoOk: esCierre ? "Cerrar todas" : "Suspender todas",
    claseOk: esCierre ? "btn-rojo" : "btn-ambar",
    etiquetaClave: "Tu contrase\u00f1a",
  });
  if (!r.ok) return;
  try {
    const resp = await api("/api/staff/pista", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        track_codigo: ds.hip || "", hipodromo_nombre: ds.nombre,
        carreras: carreras.map(c => ({ db_id: c.db_id, numero: c.numero })),
        suspender: !esCierre, password: r.clave,
      }),
    });
    alert(resp.mensaje || "Listo.");
    alTerminar();
  } catch (err) { mostrarError(err.message); }
}

async function accionarCarreraStaff(ds, alTerminar) {
  const esCierre = ds.accion === "cerrar";
  const esReapertura = ds.accion === "reabrir";
  const r = await mostrarModal({
    titulo: esReapertura ? "Reabrir carrera" : esCierre ? "Cerrar carrera" : "Suspender carrera",
    texto: esReapertura
      ? `\u00bfVolver a abrir la carrera #${ds.num} de ${ds.nombre}?\nVuelve a aceptar apuestas para TODOS los clientes.`
      : esCierre
      ? `\u00bfCerrar la carrera #${ds.num} de ${ds.nombre}?\nDejar\u00e1 de aceptar apuestas para TODOS los clientes.`
      : `\u00bfMarcar SUSPENDIDA la carrera #${ds.num} de ${ds.nombre}?\nSe DEVUELVE el dinero de sus tickets, para TODOS los clientes.`,
    pedirClave: true,
    textoOk: esReapertura ? "Reabrir" : esCierre ? "Cerrar" : "Suspender",
    claseOk: esReapertura ? "btn-verde" : esCierre ? "btn-rojo" : "btn-ambar",
    etiquetaClave: "Tu contrase\u00f1a",
  });
  if (!r.ok) return;
  try {
    // Reabrir va por su propia ruta: `/api/staff/carrera` usa `suspender` como
    // interruptor entre dos cosas, y reabrir no es lo contrario de ninguna.
    const resp = await api(esReapertura ? "/api/staff/carrera/reabrir" : "/api/staff/carrera", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        db_id: Number(ds.dbid), numero: Number(ds.num),
        hipodromo_nombre: ds.nombre, track_codigo: ds.hip || "",
        suspender: !esCierre && !esReapertura, password: r.clave,
      }),
    });
    alert(resp.mensaje || "Listo.");
    alTerminar();
  } catch (err) { mostrarError(err.message); }
}

async function vistaCajeros(lidFijo) {
  setTitulo("Cajeros");
  const cont = document.getElementById("contenido");
  const locales = await api("/api/dueno/locales");
  // Sin "Nuevo cajero": crear cajeros es SOLO del escritorio (Danny, 20 ago
  // 2026). Desde el telefono se ven y se habilitan o deshabilitan, nada mas.
  cont.innerHTML = `
    ${htmlVolverAlLocal(lidFijo)}
    ${lidFijo ? "" : htmlSelectorLocal("cajeros-local", locales, "")}
    <div id="cajeros-lista"><div class="cargando">Cargando…</div></div>`;
  let localSel = lidFijo ? String(lidFijo) : "";
  async function cargar() {
    const lista = document.getElementById("cajeros-lista");
    lista.innerHTML = '<div class="cargando">Cargando…</div>';
    const cajeros = await api("/api/dueno/cajeros" + (localSel ? `?local_id=${localSel}` : ""));
    if (!cajeros.length) { lista.innerHTML = '<div class="vacio">No hay cajeros.</div>'; return; }
    lista.innerHTML = cajeros.map(c => `
      <div class="fila" data-login="${c.login}" style="cursor:pointer">
        <div class="fila-izq">
          <div class="fila-nombre">${c.nombre}</div>
          <div class="fila-detalle">${c.login} · ID ${String(c.caja_num).padStart(4,'0')}</div>
        </div>
        ${c.activo ? '<span class="chip chip-verde">ACTIVO</span>' : '<span class="chip chip-gris">INACTIVO</span>'}
      </div>
    `).join("");
    lista.querySelectorAll(".fila[data-login]").forEach(f => {
      const c = cajeros.find(x => x.login === f.dataset.login);
      f.addEventListener("click", () => abrirDetalleCajero(c, cargar));
    });
  }
  activarVolverAlLocal(lidFijo);
  document.getElementById("cajeros-local")?.addEventListener("change", (e) => { localSel = e.target.value; cargar(); });
  await cargar();
}

function abrirDetalleCajero(c, alTerminar) {
  // Desde el telefono SOLO se ve al cajero y se le abre o se le cierra la caja.
  // Danny (20 ago 2026): "ver la informacion de los cajeros y poder habilitarlos
  // y deshabilitarlos"; crear, editar, cambiarles la clave y eliminarlos es
  // exclusivo del escritorio. Desactivar es lo unico urgente que puede hacer
  // falta desde la calle: sirve para cortar una caja al instante.
  const cont = document.getElementById("contenido");
  const card = document.createElement("div");
  card.className = "card";
  card.innerHTML = `
    <div class="card-titulo">${esc(c.nombre)}</div>
    <div class="card-sub">${esc(c.login)} \u00b7 ID ${String(c.caja_num).padStart(4, "0")}</div>
    <div style="margin:6px 0">${c.activo
      ? '<span class="chip chip-verde">ACTIVO</span>'
      : '<span class="chip chip-gris">INACTIVO</span>'}</div>
    <div class="acciones-ticket">
      <button class="btn ${c.activo ? "btn-ambar" : "btn-verde"}" id="cj-toggle">${
        c.activo ? "\U0001F6AB Desactivar" : "\u2713 Activar"}</button>
      <button class="btn btn-secundario" id="cj-cerrar">Cerrar</button>
    </div>
    <div class="card-sub" style="margin-top:8px">Para cambiarle el nombre, la contrase\u00f1a
      o eliminarlo, usa la computadora.</div>`;
  card.dataset.ficha = "1";
  cont.prepend(card);
  card.scrollIntoView({ behavior: "smooth", block: "start" });
  document.getElementById("cj-cerrar").addEventListener("click", () => card.remove());
  document.getElementById("cj-toggle").addEventListener("click", async () => {
    try {
      await api(`/api/dueno/cajeros/${encodeURIComponent(c.login)}`, {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ activo: !c.activo }),
      });
      card.remove();
      if (alTerminar) alTerminar();
    } catch (err) { mostrarError(err.message); }
  });
}


// VENEZUELA: la tasa en bolivares. La del BCV sale sola; el dueño puede poner
// la suya (Danny, 14 nov 2026: "oficial del BCV pero el dueño la puede cambiar").
async function pintarTasaBs() {
  const caja = document.getElementById("dc-tasa");
  if (!caja) return;
  let t;
  try { t = await api("/api/dueno/tasa"); } catch (e) { return; }
  if (!t.venezuela) return;
  const num = v => Number(v || 0).toLocaleString("es-VE", { minimumFractionDigits: 2, maximumFractionDigits: 4 });
  caja.innerHTML = `
    <div class="card">
      <div class="card-titulo">Tasa del dólar (Bs)</div>
      <div class="card-valor" style="font-size:20px">${num(t.valor)} Bs</div>
      <div class="card-sub">${t.origen === "dueño" ? "Puesta por usted" :
        "Oficial del BCV" + (t.fecha ? " · fecha valor " + esc(String(t.fecha).slice(0, 10).split("-").reverse().join("/")) : "")}</div>
      ${t.origen === "dueño" ? `<div class="card-sub">La del BCV hoy: ${num(t.bcv)} Bs</div>` : ""}
      <input id="dc-tasa-val" type="text" inputmode="decimal" placeholder="Su tasa"
        style="margin-top:8px">
      <button id="dc-tasa-ok" class="btn">Guardar tasa</button>
      ${t.origen === "dueño" ? `<button id="dc-tasa-bcv" class="btn btn-gris" style="margin-top:6px">Usar la del BCV</button>` : ""}
    </div>`;
  const guardar = async valor => {
    try {
      await api("/api/dueno/tasa", { method: "PUT", headers: { "Content-Type": "application/json" },
                                     body: JSON.stringify({ valor }) });
      pintarTasaBs();
    } catch (e) { mostrarError(e.message); }
  };
  document.getElementById("dc-tasa-ok").addEventListener("click", () => {
    const v = document.getElementById("dc-tasa-val").value.trim();
    if (v) guardar(v);
  });
  const b = document.getElementById("dc-tasa-bcv");
  if (b) b.addEventListener("click", () => guardar(""));
}


async function vistaCuenta() {
  setTitulo("Mi cuenta");
  const c = await api("/api/dueno/cuenta");
  document.getElementById("contenido").innerHTML = `
    <div class="card">
      <div class="card-titulo">Negocio</div>
      <div class="card-valor" style="font-size:16px">${c.nombre_negocio || "—"}</div>
    </div>
    <div class="card">
      <div class="card-titulo">Contacto</div>
      <div class="card-sub">${c.nombre || ""} ${c.apellido || ""}</div>
      <div class="card-sub">Usuario: ${c.usuario}</div>
      <div class="card-sub">Teléfono: ${esc(c.telefono || "—")}</div>
      <div class="card-sub">País: ${c.pais || "—"}</div>
    </div>
    <div id="dc-tasa"></div>
    <div class="card">
      <div class="card-titulo">🔑 Código de activación</div>
      <div class="card-valor" style="font-family:monospace;letter-spacing:2px">${esc(c.codigo_activacion || "—")}</div>
      <div class="card-sub">Con él se abre tu perfil la primera vez en un computador. Tus
        cajeros no lo usan: entran con el usuario y la clave que les pones.</div>
    </div>
    <div class="card">
      <div class="card-titulo">Comisión</div>
      <div class="card-sub">${pct(c.porcentaje)}% · Deuda actual: ${c.deuda_fmt}</div>
      ${c.saldo_favor > 0 ? `<div class="card-sub" style="color:#4ADE80">
        Saldo a favor: <b>${esc(c.saldo_favor_fmt)}</b> · se descuenta del próximo cobro</div>` : ""}
      <div class="card-sub" style="margin-top:6px">Es la suma de lo que deben todos
        sus locales. Para pagar, entre al local que quiera poner al día: cada uno
        tiene su propia deuda.</div>
      <div id="dc-pagos-pend"></div>
    </div>
    ${formClaveHtml("dc")}
    ${tarjetaTelegramHtml(true)}
  `;
  activarTarjetaTelegram();
  activarAvisosUnificados();
  pintarTasaBs();
  document.getElementById("dc-guardar").addEventListener("click", async () => {
    const datos = leerClaveForm("dc");
    if (!datos) return;
    try {
      await api("/api/dueno/clave", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(datos),
      });
      alert("Contraseña actualizada.");
      limpiarClaveForm("dc");
    } catch (err) { mostrarError(err.message); }
  });
  // Mismo flujo que usa el Admin para reportarle un pago al Superadmin: reportar
  // no descuenta nada, solo deja el aviso esperando confirmación.
  await cargarPagosReportadosDueno();
}

/** Lo que el dueño ya reportó y nadie le ha confirmado. Se muestra para que no lo
 *  reporte dos veces y para que vea que está en manos de su encargado. */
async function cargarPagosReportadosDueno() {
  const slot = document.getElementById("dc-pagos-pend");
  if (!slot) return;
  let pend = [];
  try { pend = await api("/api/dueno/pagos/reportados"); } catch { return; }
  if (!pend.length) { slot.innerHTML = ""; return; }
  slot.innerHTML = `<div class="card-sub" style="margin-top:8px;color:#FBBF24">
      ⏳ Esperando confirmación:</div>` +
    pend.map(p => `<div class="fila">
        <div class="fila-izq">
          <div class="fila-nombre">${esc(p.monto_fmt)}</div>
          <div class="fila-detalle">${esc(p.medio_pago || "—")} · pagado el ${esc(p.fecha_pago || "—")}${
            p.nota ? " · " + esc(p.nota) : ""}</div>
        </div>
        <span class="chip chip-ambar">PENDIENTE</span>
      </div>`).join("");
}

async function abrirTelegramLocal(l) {
  let info;
  try { info = await api(`/api/dueno/locales/${l.id}/telegram`); }
  catch (err) { mostrarError(err.message); return; }
  const cont = document.getElementById("contenido");
  const card = document.createElement("div");
  card.className = "card";
  card.innerHTML = `
    <div class="card-titulo">📱 Grupo de Telegram · ${esc(l.nombre)}</div>
    <div class="card-sub">Acá llegan los cierres de caja de ESTE local con la cifra,
      las aperturas de turno y los avisos de carreras.</div>
    <div class="card-sub" style="margin-top:8px">
      1) Cree un grupo con quien quiera (su encargado, los cajeros, todos).<br>
      2) Agregue al bot${info.bot ? " <b>@" + esc(info.bot) + "</b>" : ""} y hágalo administrador.<br>
      3) Escriba este código dentro del grupo:</div>
    <div style="font:700 20px/1.6 monospace;text-align:center;background:rgba(255,255,255,.06);
                border-radius:8px;margin:8px 0;padding:8px">${esc(info.codigo)}</div>
    ${info.conectado ? '<div class="card-sub" style="color:#4ADE80">Ya hay un grupo conectado. Si conecta otro, reemplaza al anterior.</div>' : ""}
    <button class="btn btn-verde" id="tgl-ok" style="margin-top:8px">✅ Ya escribí el código</button>
    ${info.conectado ? '<button class="btn btn-ambar" id="tgl-off" style="margin-top:6px">Desconectar este grupo</button>' : ""}
    <button class="btn btn-secundario" id="tgl-cerrar" style="margin-top:6px">Cerrar</button>`;
  card.dataset.ficha = "1";
  cont.prepend(card);
  card.scrollIntoView({ behavior: "smooth", block: "start" });
  document.getElementById("tgl-cerrar").addEventListener("click", () => card.remove());
  document.getElementById("tgl-ok").addEventListener("click", async (e) => {
    e.target.disabled = true;
    try {
      const r = await api(`/api/dueno/locales/${l.id}/telegram/capturar`, { method: "POST" });
      alert(r.mensaje); card.remove(); vistaLocal(l.id);
    } catch (err) { mostrarError(err.message); e.target.disabled = false; }
  });
  const off = document.getElementById("tgl-off");
  if (off) off.addEventListener("click", async () => {
    if (!confirm("¿Dejar de mandar avisos a ese grupo?")) return;
    try {
      const r = await api(`/api/dueno/locales/${l.id}/telegram/desconectar`, { method: "POST" });
      alert(r.mensaje); card.remove(); vistaLocal(l.id);
    } catch (err) { mostrarError(err.message); }
  });
}

// ── Hipódromos permitidos (Dueño) ──────────────────────────────────────────
// Verde = se aceptan apuestas. Si quedan TODOS marcados se guarda "sin restricción",
// igual que en la computadora: así también entran pistas del feed en vivo que no
// están en la tabla local.
// ── Configuración del negocio (Dueño) ──────────────────────────────────────
// Un solo botón de guardar para toda la pantalla, igual que en la computadora.
// El nombre de la impresora NO está aquí a propósito: depende de la PC de cada caja.
async function vistaMisLocales() {
  setTitulo("Mis locales");
  const cont = document.getElementById("contenido");
  cont.innerHTML = '<div class="cargando">Cargando…</div>';
  let locs = [];
  try { locs = await api("/api/dueno/locales"); }
  catch (err) { cont.innerHTML = `<div class="vacio">⚠ ${err.message}</div>`; return; }
  cont.innerHTML = `
    <div class="card-sub" style="margin-bottom:8px">Toque un local para ver sus datos
      y ajustar lo suyo: cada uno puede tener sus propios límites, sus avisos y su
      Telegram.</div>
    ${locs.length ? locs.map(l => `
      <div class="fila" data-lid="${l.id}" style="cursor:pointer">
        <div class="fila-izq">
          <div class="fila-nombre">🏪 ${esc(l.nombre || "Local")}</div>
          <div class="fila-detalle">${esc(l.encargado || "sin encargado")}${
            l.telefono ? " · " + esc(l.telefono) : ""}</div>
        </div>
        <span style="flex-shrink:0;color:var(--texto-sec)">›</span>
      </div>`).join("") : '<div class="vacio">Todavía no tiene locales.</div>'}`;
  cont.querySelectorAll(".fila[data-lid]").forEach(f =>
    f.addEventListener("click", () => vistaLocal(Number(f.dataset.lid))));
}


async function vistaLocal(lid) {
  // EL LOCAL ES EL CENTRO. Danny (20 ago 2026): "dentro de mis locales seria mas
  // sencillo que yo entrara al local y viera SU HISTORIAL ahi, reportara SUS
  // PAGOS ahi, viera SUS CAJEROS ahi, SU encargado ahi. Es mucho mas sencillo de
  // usar y mas bonito visualmente".
  //
  // Lo que NO se hace desde el telefono: crear cajeros y editar los datos del
  // local. Eso es exclusivo del escritorio.
  let l;
  try { l = await api(`/api/dueno/locales/${lid}`); }
  catch (err) { mostrarError(err.message); return; }
  LOCAL_ABIERTO = lid;

  const num = (t, d) => `
    <div class="card">
      <div class="card-titulo">${t}</div>
      <div class="kpi-grid">
        <div><div class="kpi-num">${d.tickets}</div><div class="kpi-lbl">tickets</div></div>
        <div><div class="kpi-num">${esc(d.apostado_fmt)}</div><div class="kpi-lbl">apostado</div></div>
        <div><div class="kpi-num">${esc(d.pagado_fmt)}</div><div class="kpi-lbl">pagado</div></div>
        <div><div class="kpi-num">${esc(d.utilidad_fmt)}</div><div class="kpi-lbl">utilidad</div></div>
      </div>
    </div>`;

  abrirDetalle({
    titulo: l.nombre || "Local",
    sub: l.activo ? "Abierto" : "Cerrado",
    volverA: "mislocales",
    html: `
      ${num("Hoy", l.hoy)}
      ${num("Este mes", l.mes)}

      <div class="card">
        <div class="card-titulo">Encargado y contacto</div>
        <div class="card-valor" style="font-size:15px">${esc(l.encargado || "Sin encargado")}</div>
        ${l.telefono ? `<div class="card-sub">Teléfono:
          <a href="tel:${esc(l.telefono)}" style="color:var(--azul);font-weight:600">${esc(l.telefono)}</a></div>` : ""}
        ${l.email ? `<div class="card-sub">Email: ${esc(l.email)}</div>` : ""}
        ${l.direccion ? `<div class="card-sub">${esc(l.direccion)}${
            l.ciudad ? " · " + esc(l.ciudad) : ""}</div>` : ""}
        <div class="card-sub" style="margin-top:6px">${l.cajeros_activos} de ${l.cajeros} cajero(s) activos.</div>
        <div class="card-sub" style="margin-top:6px;opacity:.75">Para corregir estos datos usa la
          computadora: desde el teléfono solo se consultan.</div>
      </div>

      <div class="card">
        <div class="card-titulo">Deuda de este local</div>
        <div class="card-valor" style="font-size:20px;color:${
          l.deuda > 0 ? "#F87171" : "#4ADE80"}">${esc(l.deuda_fmt)}</div>
        ${l.saldo_favor > 0 ? `<div class="card-sub" style="color:#4ADE80">
          Saldo a favor: <b>${esc(l.saldo_favor_fmt)}</b> · se descuenta del próximo cobro</div>` : ""}
        <button class="btn btn-verde" id="lo-pagar" style="margin-top:8px">💵 Reportar pago de este local</button>
        <div class="card-sub" style="margin-top:6px">Avise que ya pagó. La deuda de
          ESTE local baja cuando su encargado confirme que el dinero llegó.</div>
        <div id="lo-pago-form"></div>
      </div>

      <div class="card">
        <div class="card-titulo">De este local</div>
        <button class="btn" id="lo-historial">📋 Su historial de tickets</button>
        <button class="btn" id="lo-cierres" style="margin-top:6px">💵 Sus cierres de caja</button>
        <button class="btn" id="lo-cajeros" style="margin-top:6px">👥 Sus cajeros</button>
        <button class="btn" id="lo-tg" style="margin-top:6px">📱 ${
          l.telegram_conectado ? "Su Telegram (conectado ✓)" : "Conectar su Telegram"}</button>
      </div>`,
  });

  document.getElementById("lo-pagar").addEventListener("click", () => {
    flujoPagoSuperior(document.getElementById("lo-pago-form"), l.deuda,
                      "Reportar pago de " + (l.nombre || "este local"),
                      "/api/dueno/pago/reportar", () => vistaLocal(lid), lid);
  });
  document.getElementById("lo-historial").addEventListener("click", () => vistaHistorial(lid));
  document.getElementById("lo-cierres").addEventListener("click", () => vistaCierres(lid));
  document.getElementById("lo-cajeros").addEventListener("click", () => vistaCajeros(lid));
  document.getElementById("lo-tg").addEventListener("click", () => abrirTelegramLocal(l));
}


// Qué local se está mirando. Lo usan las vistas que se abren DESDE un local
// (historial, cierres, cajeros) para saber a dónde volver.
let LOCAL_ABIERTO = null;

function pintarAlertas(idHueco, alertas) {
  const c = document.getElementById(idHueco);
  if (!c) return;
  c.innerHTML = alertas.map((a, i) => `
    <div style="padding:8px 0; border-bottom:1px solid var(--borde)">
      <label style="display:flex; align-items:center; gap:8px; cursor:pointer">
        <input type="checkbox" class="al-on" data-i="${i}" data-tipo="${a.tipo}"
               ${a.on ? "checked" : ""} style="width:20px;height:20px;flex-shrink:0">
        <span style="font-size:13px">${a.etiqueta}</span>
      </label>
      ${a.umbral_label ? `
      <div class="campo" style="margin:6px 0 0">
        <label>${a.umbral_label}</label>
        <input type="number" class="al-um" data-i="${i}" value="${a.umbral}">
      </div>` : ""}
    </div>`).join("") || '<div class="card-sub">Sin avisos disponibles.</div>';
}


function leerAlertas(idHueco) {
  const c = document.getElementById(idHueco);
  if (!c) return [];
  // Se recorren las CASILLAS: hay avisos sin umbral y si se recorrieran los
  // campos numericos esos se perderian al guardar.
  return [...c.querySelectorAll(".al-on")].map(chk => {
    const um = c.querySelector(`.al-um[data-i="${chk.dataset.i}"]`);
    return { tipo: chk.dataset.tipo, on: chk.checked,
             umbral: Number((um && um.value) || 0) };
  });
}


// ── Soporte: chat con el equipo ────────────────────────────────────────────
async function vistaSoporte() {
  // AYUDA, no chat. Danny (20 ago 2026): "vamos a eliminar por completo el chat
  // de soporte y lo vas a dejar solo como una seccion de preguntas frecuentes...
  // y una parte de contacto con el numero de telefono y nombre de quien le
  // vendio el programa".
  setTitulo("Ayuda", "Respuestas rapidas y a quien llamar");
  const cont = document.getElementById("contenido");
  cont.innerHTML = '<div class="cargando">Cargando…</div>';
  let d;
  try { d = await api("/api/dueno/ayuda"); }
  catch (err) { cont.innerHTML = `<div class="vacio">⚠ ${err.message}</div>`; return; }

  const c = d.contacto || {};
  const quien = c.tipo === "superadmin"
    ? "Es quien te atiende: escríbele o llámalo directamente."
    : "Es quien te vendió el programa y quien te atiende.";
  // El teléfono va como enlace tel:, que en un teléfono es lo natural: se toca y
  // llama. Sin dato no se deja el hueco vacío: se dice qué falta.
  const datos = [
    c.telefono ? `<div class="card-sub">Teléfono: <a href="tel:${esc(c.telefono)}"
       style="color:var(--azul);font-weight:600">${esc(c.telefono)}</a></div>` : "",
    c.email ? `<div class="card-sub">Email: ${esc(c.email)}</div>` : "",
  ].join("");
  const sinDatos = (!c.telefono && !c.email)
    ? `<div class="card-sub" style="color:#F59E0B">Todavía no cargaron su teléfono.
        Pídeselo la próxima vez que hables con él y queda aquí para siempre.</div>` : "";

  cont.innerHTML = `
    <div class="card">
      <div class="card-titulo">📞 Tu contacto</div>
      <div class="card-valor" style="font-size:16px">${esc(c.nombre || "—")}</div>
      <div class="card-sub" style="margin-bottom:6px">${quien}</div>
      ${datos}${sinDatos}
    </div>
    ${(d.categorias || []).map((cat, ci) => `
      <div class="card">
        <div class="card-titulo">${esc(cat.nombre)}</div>
        ${cat.preguntas.map((p, pi) => `
          <div style="border-bottom:1px solid var(--borde)">
            <button class="faq-q" data-id="${ci}-${pi}"
                    style="width:100%;text-align:left;background:none;border:0;
                           color:var(--texto);font-size:14px;padding:12px 0;cursor:pointer">
              ${esc(p.q)}
            </button>
            <div class="faq-r" id="faq-${ci}-${pi}"
                 style="display:none;white-space:pre-line;font-size:13px;
                        color:var(--texto-sec);padding:0 0 12px">${esc(p.r)}</div>
          </div>`).join("")}
      </div>`).join("")}`;

  // Una sola respuesta abierta a la vez: con veinte preguntas, todas abiertas
  // son un muro de texto donde hay que buscar la que abriste.
  cont.querySelectorAll(".faq-q").forEach(b => b.addEventListener("click", () => {
    const caja = document.getElementById("faq-" + b.dataset.id);
    const abierta = caja.style.display === "block";
    cont.querySelectorAll(".faq-r").forEach(x => { x.style.display = "none"; });
    caja.style.display = abierta ? "none" : "block";
  }));
}


async function vistaSAResumen() {
  setTitulo("Resumen general", "Superadmin");
  const r = await api(`/api/superadmin/resumen`);
  document.getElementById("contenido").innerHTML = `
    <div class="kpi-grid">
      <div class="card"><div class="card-titulo">Clientes</div><div class="card-valor">${r.clientes_activos}/${r.clientes}</div></div>
      <div class="card"><div class="card-titulo">Tickets</div><div class="card-valor">${r.tickets}</div></div>
      <div class="card"><div class="card-titulo">Apostado</div><div class="card-valor" style="font-size:16px">${dato(r.apostado_fmt)}</div></div>
    </div>
    <!-- LO QUE VAS GANANDO ESTA SEMANA. Va PRIMERO, antes que las deudas: es la
         pregunta que uno se hace al abrir. Y NO es la deuda — no baja porque un
         cliente pague, porque mide lo que se produjo de lunes a domingo. -->
    <div class="card" style="border-left:3px solid #4ADE80">
      <div class="card-titulo">💚 Vas ganando esta semana</div>
      <div class="card-valor" style="color:#4ADE80;font-size:26px">${esc(r.gano_semana_fmt || "$0")}</div>
      <div class="card-sub">Del lunes ${esc(r.semana_desde || "")} al domingo ${esc(r.semana_hasta || "")}
        · no baja cuando te pagan, es lo que se generó</div>
    </div>
    <div class="card">
      <div class="card-titulo">Deuda de clientes de administradores</div>
      <div class="card-valor" style="color:${r.deuda_admins > 0 ? '#FCA5A5' : 'var(--texto-sec)'}">${r.deuda_admins_fmt}</div>
    </div>
    <div class="card">
      <div class="card-titulo">Deuda de clientes de superadmin</div>
      <div class="card-valor" style="color:${r.deuda_directos > 0 ? '#FCA5A5' : 'var(--texto-sec)'}">${r.deuda_directos_fmt}</div>
    </div>
    <div class="card">
      <div class="card-titulo">Deuda total</div>
      <div class="card-valor" style="color:${r.deuda_total > 0 ? '#FCA5A5' : 'var(--texto-sec)'}">${r.deuda_total_fmt}</div>
    </div>
    <!-- Sin "Por cobrar a los Admins": el reparto interno salio del programa, asi
         que el Superadmin NO le cobra nada a un Admin. Danny (21 ago 2026): "lo
         de reportar pago y confirmar pago es solo entre admin/superadmin y
         cliente". -->
    ${r.notificaciones_pendientes ? `<div class="card">
      <div class="card-titulo">🔔 Notificaciones</div>
      <div class="card-sub">${r.notificaciones_pendientes} pendiente(s) sin resolver</div>
    </div>` : ""}
    <button class="btn btn-verde" id="sa-pago-cli" style="margin:4px 0 10px">💵 Reportar pago de cliente</button>
    <div id="sa-pago-form"></div>
  `;
  const slot = document.getElementById("sa-pago-form");
  document.getElementById("sa-pago-cli")?.addEventListener("click", async () => {
    const clientes = (await api("/api/superadmin/clientes")).map(c =>
      ({ id: c.id, nombre: c.nombre_negocio || c.usuario, debe_fmt: c.deuda_fmt }));
    flujoPagoCliente(slot, clientes, (cid) => `/api/superadmin/clientes/${cid}/pago`, vistaSAResumen);
  });
}
async function vistaSAClientes() {
  setTitulo("Clientes del sistema");
  const cont = document.getElementById("contenido");
  // Sin "Nuevo cliente": crear se hace en la computadora. El telefono es para
  // mirar y para lo urgente.
  cont.innerHTML = `
    <div id="sa-clientes-lista" style="margin-top:10px"><div class="cargando">Cargando…</div></div>`;
  async function cargar() {
    const lista = document.getElementById("sa-clientes-lista");
    lista.innerHTML = '<div class="cargando">Cargando…</div>';
    const clientes = await api("/api/superadmin/clientes");
    if (!clientes.length) { lista.innerHTML = '<div class="vacio">Sin clientes.</div>'; return; }
    // AGRUPADO por la cadena de mando, no una lista de nombres suelta: cada Admin
    // con sus clientes debajo, y aparte los clientes directos del superadmin. Sin
    // esto no había forma de saber de quién era cada cliente.
    const filaCli = (c) => `
      <div class="fila" data-cid="${c.id}" style="cursor:pointer">
        <div class="fila-izq">
          <div class="fila-nombre">🏇 ${c.nombre_negocio || c.usuario}</div>
          <div class="fila-detalle">${pct(c.porcentaje)}% · ${c.saldo_favor > 0
            ? `<span style="color:#4ADE80">a favor ${esc(c.saldo_favor_fmt)}</span>`
            : `deuda ${c.deuda_fmt}`}</div>
        </div>
        ${c.habilitado ? '<span class="chip chip-verde">ACTIVO</span>' : '<span class="chip chip-rojo">INACTIVO</span>'}
      </div>`;

    const admins = {};
    const sinAdmin = [];
    clientes.forEach(c => {
      if (c.admin_id) (admins[c.admin] = admins[c.admin] || []).push(c);
      else sinAdmin.push(c);
    });

    let html = "";
    Object.keys(admins).sort().forEach(nom => {
      html += `<div class="card">
        <div class="card-titulo">🛡️ ${nom}</div>
        <div class="card-sub">${admins[nom].length} cliente(s) en su cartera</div>
        ${admins[nom].map(filaCli).join("")}</div>`;
    });
    if (sinAdmin.length) {
      html += `<div class="card">
        <div class="card-titulo">Tuyos (sin Admin de por medio)</div>
        <div class="card-sub">${sinAdmin.length} cliente(s)</div>
        ${sinAdmin.map(filaCli).join("")}</div>`;
    }
    lista.innerHTML = html;
    lista.querySelectorAll(".fila[data-cid]").forEach(f => {
      // AL TERMINAR SE VUELVE A LA LISTA ENTERA, no a `cargar`: la ficha
      // reemplaza la pantalla, asi que la lista ya no esta donde `cargar` la
      // busca. Inhabilitar o registrar un pago dejaba al Superadmin en la ficha
      // con los datos viejos (encontrado recorriendo la pagina, 27 oct 2026).
      f.addEventListener("click", () => abrirDetalleCliente(Number(f.dataset.cid), vistaSAClientes));
    });
  }
  // Sin alta de clientes: se crean en la computadora. Ver el comentario
  // SOLO_DESDE_LA_COMPUTADORA en el servidor.
  await cargar();
}


// El vendedor NUNCA escribe el total que paga el cliente: escribe SU MARGEN, y
// debajo ve el total resultante. La comisión fija de StableTrack no se toca desde
// ninguna pantalla, así que sumarla acá es la única forma de que el número guardado
// sea coherente con el de la computadora.
// TODO porcentaje que se muestra pasa por acá. Restar dos decimales en coma
// flotante da cosas como 0.1499999999999999, y eso llegaba tal cual a la pantalla.// Un dato que no llega NUNCA debe pintarse como "undefined": queda un texto
// roto en pantalla y no dice qué pasó. Sale un guion, que se entiende como
// "todavía no hay dato".
function dato(v, sino = "—") {
  return (v === undefined || v === null || v === "") ? sino : v;
}


function pct(v) {
  return Number(v || 0).toFixed(2);
}

// Día de la semana en que se le cobra al cliente. Se guarda como NÚMERO
// (0=lunes … 6=domingo, -1 = sin día fijo), igual que en la computadora, porque de
// ese número sale el aviso de Telegram del día anterior.
function campoDiaHtml(id, valor) {
  const sel = Number(valor === undefined || valor === null ? -1 : valor);
  const ops = DIAS_SEMANA.map((d, i) =>
    `<option value="${i}"${i === sel ? " selected" : ""}>${d}</option>`).join("");
  return `<div class="campo"><label>Día de cobro</label>
    <select id="${id}"><option value="-1"${sel < 0 ? " selected" : ""}>Sin día fijo</option>${ops}</select></div>`;
}



// Ficha de UN local, para Superadmin y Admin. El único campo con reglas propias
// es el porcentaje: lo escribe el Superadmin, el Admin solo lo lee.


function campoHtml(id, label, valor = "", tipo = "text") {
  // Toda clave con su ojito, para ver lo que se escribe (Danny, 27 oct 2026:
  // "no puse bien las mayusculas y minusculas porque salen las claves ocultas
  // y no podia corregir").
  if (tipo === "password") {
    return `<div class="campo"><label>${label}</label>
      <div class="campo-clave-envoltura">
        <input type="password" id="${id}" value="${valor ?? ""}"
               autocapitalize="off" autocorrect="off" spellcheck="false">
        <button type="button" class="btn-ojo" data-ojo-para="${id}"
                aria-label="Mostrar contraseña">👁</button>
      </div></div>`;
  }
  return `<div class="campo"><label>${label}</label>
    <input type="${tipo}" id="${id}" value="${valor ?? ""}"></div>`;
}

// Los ojitos de los formularios que se pintan despues (campoHtml): un solo
// escuchador para todos.
document.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-ojo-para]");
  if (!btn) return;
  const input = document.getElementById(btn.dataset.ojoPara);
  if (!input) return;
  const mostrar = input.type === "password";
  input.type = mostrar ? "text" : "password";
  btn.classList.toggle("activo", mostrar);
  btn.setAttribute("aria-label", mostrar ? "Ocultar contraseña" : "Mostrar contraseña");
});

// El medio de pago se ESCRIBE, no se elige de una lista: ninguna lista cubre todo
// lo que se usa de verdad (bancos locales, billeteras, cripto, "mitad y mitad"…),
// y una opción "Otro" pierde justo el dato que importa.
const MEDIOS_PAGO_SUGERIDOS = ["Efectivo", "Transferencia", "Zelle", "Pago móvil",
                               "Nequi", "Daviplata", "Binance", "PayPal"];

// ── Formulario de "Registrar pago" reusado en Superadmin (cliente y vendedor)
// y en Vendedor (cliente) — fecha real (calendario o a mano) + medio de pago,
// no un "Periodo" en texto libre.
function formPagoHtml(prefix) {
  const hoy = new Date().toISOString().slice(0, 10);
  return `
    ${campoHtml(prefix + "-monto", "Monto", "", "number")}
    <div class="campo"><label>Fecha del pago</label>
      <input type="date" id="${prefix}-fecha" value="${hoy}"></div>
    <div class="campo"><label>Medio de pago</label>
      <input type="text" id="${prefix}-medio" list="medios-pago-sugeridos"
             placeholder="Efectivo, transferencia, Nequi…" autocomplete="off">
      <datalist id="medios-pago-sugeridos">
        ${MEDIOS_PAGO_SUGERIDOS.map(m => `<option value="${m}"></option>`).join("")}
      </datalist>
    </div>
    ${campoHtml(prefix + "-nota", "Nota (opcional)")}
    <button class="btn btn-verde" id="${prefix}-guardar">💵 Registrar pago</button>`;
}

function leerPagoForm(prefix) {
  const v = (id) => document.getElementById(id).value;
  return {
    monto: Number(v(`${prefix}-monto`) || 0),
    fecha: v(`${prefix}-fecha`),
    medio_pago: v(`${prefix}-medio`).trim(),
    nota: v(`${prefix}-nota`).trim(),
  };
}

// ── Flujos de pago REUSABLES (Vendedor / Admin / Superadmin) ─────────────────
// Reportar el pago de un cliente: SIEMPRE se elige PRIMERO quién pagó (de una lista
// con su deuda), y al confirmar baja su deuda y se recalcula todo.
// `clientes`: [{id, nombre, debe_fmt?}] · `pagoUrl(cid)` → endpoint POST.
async function flujoPagoCliente(slot, clientes, pagoUrl, onDone) {
  if (!clientes.length) { alert("No hay clientes para registrar un pago."); return; }
  const opts = clientes.map(c =>
    `<option value="${c.id}">${c.nombre}${c.debe_fmt ? " — debe " + c.debe_fmt : ""}</option>`).join("");
  slot.innerHTML = `<div class="card">
    <div class="card-titulo">💵 Reportar pago de cliente</div>
    <div class="campo"><label>¿Quién pagó?</label><select id="fpc-cid">${opts}</select></div>
    ${formPagoHtml("fpc")}
    <button class="btn btn-secundario" id="fpc-cancel" style="margin-top:6px">Cancelar</button>
  </div>`;
  slot.scrollIntoView({ behavior: "smooth", block: "start" });
  document.getElementById("fpc-cancel").addEventListener("click", () => { slot.innerHTML = ""; });
  document.getElementById("fpc-guardar").addEventListener("click", async () => {
    const datos = leerPagoForm("fpc");
    if (!datos.monto || datos.monto <= 0) { mostrarError("Ingrese un monto válido."); return; }
    const cid = Number(document.getElementById("fpc-cid").value);
    try {
      await api(pagoUrl(cid), { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(datos) });
      alert("Pago registrado. Se actualizó la deuda.");
      slot.innerHTML = ""; if (onDone) onDone();
    } catch (err) { mostrarError(err.message); }
  });
}

// Reportar un pago HACIA ARRIBA (vendedor→StableTrack, admin→superadmin).
function flujoPagoSuperior(slot, montoSugerido, titulo, declararUrl, onDone, localId) {
  // `localId`: cada local tiene su propia deuda, asi que el pago tiene que
  // decir a cual va. Sin el, el encargado no sabria cual poner al dia.
  slot.innerHTML = `<div class="card">
    <div class="card-titulo">💸 ${titulo}</div>
    ${campoHtml("fps-monto", "Monto pagado", montoSugerido || "", "number")}
    <div class="campo"><label>Medio de pago</label>
      <input type="text" id="fps-medio" list="medios-pago-sugeridos" placeholder="Efectivo, transferencia…" autocomplete="off">
      <datalist id="medios-pago-sugeridos">${MEDIOS_PAGO_SUGERIDOS.map(m => `<option value="${m}"></option>`).join("")}</datalist>
    </div>
    ${campoHtml("fps-nota", "Nota (opcional)")}
    <button class="btn btn-verde" id="fps-guardar" style="margin-top:6px">Reportar pago</button>
    <button class="btn btn-secundario" id="fps-cancel" style="margin-top:6px">Cancelar</button>
    <div class="card-sub" style="margin-top:6px">Queda pendiente hasta que se confirme la recepción.</div>
  </div>`;
  slot.scrollIntoView({ behavior: "smooth", block: "start" });
  document.getElementById("fps-cancel").addEventListener("click", () => { slot.innerHTML = ""; });
  document.getElementById("fps-guardar").addEventListener("click", async () => {
    const v = (id) => document.getElementById(id).value.trim();
    const monto = Number(v("fps-monto") || 0);
    if (monto <= 0) { mostrarError("Ingrese el monto pagado."); return; }
    try {
      await api(declararUrl, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ monto, medio_pago: v("fps-medio"), nota: v("fps-nota"),
                               local_id: localId || null }) });
      alert("Pago reportado. Queda pendiente de confirmación.");
      slot.innerHTML = ""; if (onDone) onDone();
    } catch (err) { mostrarError(err.message); }
  });
}

// ── Formulario de cambio de contraseña, igual en todos los perfiles ─────────
// La clave actual se pide UNA vez y la nueva DOS. Si la nueva se pidiera una sola
// vez y el usuario la tipeara mal, no se enteraría hasta no poder entrar.
function formClaveHtml(prefix, titulo = "Cambiar mi contraseña") {
  return `
    <div class="card">
      <div class="card-titulo">${titulo}</div>
      ${campoHtml(prefix + "-actual", "Contraseña actual", "", "password")}
      ${campoHtml(prefix + "-nueva", "Nueva contraseña", "", "password")}
      ${campoHtml(prefix + "-repetir", "Repetir la nueva", "", "password")}
      <button class="btn btn-verde" id="${prefix}-guardar" style="margin-top:6px">Guardar nueva contraseña</button>
    </div>`;
}

/** Valida y devuelve {actual, nueva}, o null si algo no cuadra (ya avisó al usuario). */
function leerClaveForm(prefix) {
  const v = (id) => document.getElementById(`${prefix}-${id}`).value;
  const actual = v("actual"), nueva = v("nueva"), repetir = v("repetir");
  if (!actual) { mostrarError("Escriba su contraseña actual."); return null; }
  if (nueva.length < 4) { mostrarError("La nueva contraseña debe tener al menos 4 caracteres."); return null; }
  if (nueva !== repetir) { mostrarError("Las dos contraseñas nuevas no coinciden."); return null; }
  return { actual, nueva };
}

function limpiarClaveForm(prefix) {
  ["actual", "nueva", "repetir"].forEach(k => {
    const el = document.getElementById(`${prefix}-${k}`);
    if (el) el.value = "";
  });
}

// ── FACTURAS Y PERIODO EN CURSO ────────────────────────────────────────────
// Danny (13 nov 2026): "cuando voy a cobrar que me diga de una vez si el local
// esa semana esta en positivo o negativo" y "el dueño no puede descargarla, solo
// puede verla, admin y superadmin son quienes pueden descargarla".
function htmlPeriodo(n) {
  const col = n.positivo ? "#4ADE80" : "#FCA5A5";
  const txt = n.resultado > 0 ? "GANANDO" : (n.resultado < 0 ? "PERDIENDO" : "EN CERO");
  return `<div class="card-sub">Del ${esc(n.desde_txt || "")} a hoy</div>
    <div class="card-sub">Tickets: <b>${n.tickets}</b>${n.anulados ? ` · anulados ${n.anulados}` : ""}</div>
    <div class="card-sub">Vendido: <b>${esc(n.vendido_fmt)}</b> · Premios: <b>${esc(n.premios_fmt)}</b>${
      n.reembolsos ? ` · Reembolsos: <b>${esc(n.reembolsos_fmt)}</b>` : ""}</div>
    <div class="card-sub" style="color:${col}">Resultado del local: <b>${esc(n.resultado_fmt)} ${txt}</b></div>
    <div class="card-sub">Comisión hasta ahora (${fmtPct(n.porcentaje)}%): <b>${esc(n.comision_fmt)}</b></div>`;
}

function detalleFacturaHtml(f, conPdf) {
  const fila = (k, v, col) => `<div class="card-sub"${col ? ` style="color:${col}"` : ""}>${k}: <b>${esc(String(v ?? "—"))}</b></div>`;
  // Sin "ganó / perdió": la factura es la que se le entrega al cliente. Eso solo
  // se ve en el periodo en curso y en la lista de facturas del Superadmin/Admin.
  return `<div class="card" style="margin:4px 0 8px">
    ${fila("Factura", f.numero)}
    ${fila("Fecha de emisión", f.creada_txt)}
    ${fila("Cliente", f.cliente)}
    ${fila("Local", f.local)}
    ${fila("Periodo cobrado", `del ${f.desde_txt} al ${f.hasta_txt}`)}
    ${fila("Día de cobro", f.cobro_txt)}
    ${fila("Tickets vendidos", f.tickets)}
    ${fila("Tickets anulados", f.anulados)}
    ${fila("Total vendido", f.vendido_fmt)}
    ${fila("Premios ganados", f.premios_fmt)}
    ${fila("Reembolsos", f.reembolsos_fmt)}
    ${fila(`Comisión del periodo (${fmtPct(f.porcentaje)}%)`, f.comision_fmt)}
    ${f.saldo_anterior ? fila("Saldo pendiente anterior", f.saldo_anterior_fmt) : ""}
    ${f.favor_anterior ? fila("Pagado de más antes (se descuenta)", "- " + f.favor_anterior_fmt, "#4ADE80") : ""}
    ${fila("TOTAL A PAGAR", f.total_a_pagar_fmt)}
    ${conPdf ? `<button class="btn" data-pdf="${f.id}" style="margin-top:6px">⬇ Descargar PDF</button>` : ""}
  </div>`;
}

// El color de una factura en el Resumen del Dueño: pagada en gris (tambien las
// de $0 del periodo de prueba), la mas nueva de cada local en verde y las que
// faltan por pagar en rojo (Danny, 19 nov 2026).
function colorFactura(f) {
  if (f.pagada) return "#64748B";
  if (f.mas_nueva) return "#4ADE80";
  return "#F87171";
}

function pintarFacturas(cont, facturas, conPdf, conEstado = false) {
  if (!cont) return;
  if (!facturas.length) { cont.innerHTML = '<div class="vacio">Todavía no hay facturas.</div>'; return; }
  cont.innerHTML = facturas.map(f => {
    const c = conEstado ? colorFactura(f) : "";
    return `
    <div class="fila" data-fid="${f.id}" style="cursor:pointer${c ? `;border-left:4px solid ${c}` : ""}">
      <div class="fila-izq">
        <div class="fila-nombre"${c ? ` style="color:${c}"` : ""}>🧾 ${esc(f.numero)} · ${esc(f.local || "")}</div>
        <div class="fila-detalle">${esc(f.desde_txt || "")} al ${esc(f.hasta_txt || "")} · total ${
          c ? `<b style="color:${c}">${esc(f.total_a_pagar_fmt || "")}</b>` : esc(f.total_a_pagar_fmt || "")}</div>
      </div>
      ${conPdf ? `<span style="flex-shrink:0;color:${f.positivo ? "#4ADE80" : "#FCA5A5"}">${f.resultado > 0 ? "ganó" : (f.resultado < 0 ? "perdió" : "en cero")}</span>` : ""}
    </div>
    <div class="oculto" id="fac-det-${f.id}"></div>`; }).join("");
  cont.querySelectorAll(".fila[data-fid]").forEach(el => el.addEventListener("click", () => {
    const f = facturas.find(x => String(x.id) === el.dataset.fid);
    const det = document.getElementById("fac-det-" + f.id);
    if (!det.classList.contains("oculto")) { det.classList.add("oculto"); det.innerHTML = ""; return; }
    // EL DUEÑO TAMBIEN LA BAJA EN PDF (Danny, 19 nov 2026), por su ruta propia.
    det.innerHTML = detalleFacturaHtml(f, conPdf || conEstado);
    det.classList.remove("oculto");
    det.querySelector("[data-pdf]")?.addEventListener("click", async (e) => {
      e.stopPropagation();
      const ruta = SESION && SESION.rol === "dueño" ? `/api/dueno/facturas/${f.id}.pdf`
                                                     : rutaRol(`facturas/${f.id}.pdf`);
      try { await descargarArchivo(ruta, `factura_${f.numero}.pdf`); }
      catch (err) { mostrarError(err.message); }
    });
  }));
}

// "2026-11-17" -> "17/11/2026"
function fechaCorta(f) {
  return f ? `${f.slice(8, 10)}/${f.slice(5, 7)}/${f.slice(0, 4)}` : "";
}

async function abrirDetalleCliente(cid, alTerminar) {
  const esSuper = SESION.rol === "superadmin";
  const c = await api(rutaRol(`clientes/${cid}`));
  const volver = () => { if (alTerminar) alTerminar(); else irA(VISTA_ACTUAL); };

  abrirDetalle({
    titulo: c.nombre_negocio || c.usuario,
    sub: `Cliente · ${pct(c.porcentaje)}%`,
    html: `<div class="card">
      <div class="card-titulo">${c.nombre_negocio || c.usuario}</div>
      <!-- La MISMA ficha que el botón "Info" de la computadora: allá se ven doce
           datos y acá solo se veían cuatro. -->
      <div class="card-sub">Usuario: ${c.usuario}</div>
      <div class="card-sub">Lo lleva: ${dato(c.encargado)}</div>
      <div class="card-sub">Nombre del contacto: ${[c.nombre, c.apellido].filter(Boolean).join(" ") || "—"}</div>
      <div class="card-sub">País: ${c.pais || "—"}</div>
      <div class="card-sub">Locales: ${c.num_locales ?? "—"}</div>
      <div class="card-sub">Teléfono: ${c.contacto || c.telefono || "—"}</div>
      <div class="card-sub">Email: ${c.email || "—"}</div>
      <div class="card-sub">Medios de pago: ${c.medios_pago || "—"}</div>
      <div class="card-sub">Notas: ${c.notas || "—"}</div>
      <div class="card-sub">Cobro: ${c.dia_cobro_txt || (c.dia_cobro >= 0 ? DIAS_SEMANA[c.dia_cobro] : "sin día fijo")}</div>
      <div class="card-sub" style="margin-top:6px">Paga <b>${pct(c.porcentaje)}%</b>
        &nbsp;→&nbsp; StableTrack ${pct(PCT_STABLETRACK)}% (fijo)${
          c.porcentaje > PCT_STABLETRACK
            ? ` · vendedor ${pct(c.porcentaje - PCT_STABLETRACK)}%` : ""}</div>
      <div class="card-sub">Deuda actual: <b>${c.deuda_fmt}</b></div>
      <div class="card-sub">Referido por: ${esc(c.referido_de_nombre || "—")}</div>
      ${(c.afiliados || []).length ? `<div class="card-sub">Afiliados (descuento hoy: <b>${c.descuento_referidos || 0}%</b>):${
        c.afiliados.map(a => `<br>• ${esc(a.nombre)} — ${
          a.estado === "activo" ? `cupón activo hasta el ${fechaCorta(a.hasta)}`
          : a.estado === "vencido" ? `cupón vencido el ${fechaCorta(a.hasta)}`
          : a.desde ? `cupón desde el ${fechaCorta(a.desde)}`
          : "todavía no usa el sistema"}`).join("")}</div>` : ""}
      ${c.saldo_favor > 0 ? `<div class="card-sub" style="color:#4ADE80">
        Saldo a favor: <b>${esc(c.saldo_favor_fmt)}</b> · se descuenta del próximo cobro</div>` : ""}
      <div style="margin:6px 0">${c.habilitado ? '<span class="chip chip-verde">HABILITADO</span>' : '<span class="chip chip-rojo">INHABILITADO</span>'}</div>
      <!-- El telefono es para MIRAR y para lo urgente. Crear, editar, transferir,
           eliminar, codigos y locales se hacen en la computadora: tenerlo todo
           acá lo volvia complicado y nunca termino de funcionar bien.
           Quedan las cuatro que se necesitan estando fuera. -->
      <div class="acciones-ticket">
        <button class="btn btn-verde" id="cli-pago">💵 Registrar pago</button>
        <button class="btn" id="cli-tickets">📋 Ver tickets</button>
        <button class="btn" id="cli-cierre">📄 Cierre en PDF</button>
        <button class="btn" id="cli-codigo">🔑 Código de activación</button>
        <button class="btn ${c.habilitado ? "btn-ambar" : "btn-verde"}" id="cli-toggle">${c.habilitado ? "🚫 Inhabilitar" : "✓ Habilitar"}</button>
        <!-- Sin "Eliminar cliente": el servidor no lo deja hacer desde aca
             (SOLO_DESDE_LA_COMPUTADORA) y el boton pedia la clave para despues
             decir que no. Se elimina en la computadora. (27 oct 2026) -->
      </div>
      <div class="card-sub" style="margin-top:6px;color:var(--texto-sec)">
        Desde el teléfono se puede VER todo. Para crear o cambiar datos de
        clientes y locales, usa la computadora.</div>
      </div>
      <div class="card">
        <div class="card-titulo">Sus locales</div>
        <div class="card-sub" style="margin-bottom:6px">Toque un local para ver su
          información y sus tickets.</div>
        <div id="cli-locales-lista"><div class="cargando">Cargando…</div></div>
      <div id="cli-form-slot"></div></div>`,
  });

  document.getElementById("cli-editar")?.addEventListener("click", () => {
    document.getElementById("cli-form-slot").innerHTML = `
      <div class="card" style="margin-top:10px">
      <div class="card-titulo">Editar datos</div>
      ${campoHtml("ed-nombre_negocio", "Nombre del cliente", c.nombre_negocio)}
      ${campoHtml("ed-nombre", "Nombre del contacto", c.nombre)}
      ${campoHtml("ed-apellido", "Apellido del contacto", c.apellido)}
      ${campoHtml("ed-pais", "País", c.pais)}
      ${campoHtml("ed-contacto", "Teléfono", c.contacto)}
      ${campoHtml("ed-num_locales", "Locales permitidos", c.locales_permitidos ?? c.num_locales ?? 1, "number")}
      ${campoHtml("ed-email", "Email", c.email)}
      ${campoDiaHtml("ed-dia_cobro", c.dia_cobro)}
      ${c.pct_editable
        // type="text" con teclado decimal, NO type="number": un campo numérico
        // descarta la coma, así que escribir "0,68" dejaba el valor VACÍO y el
        // guardado se rechazaba sin que se entendiera por qué. Acá se escribe con
        // coma, que es como se escribe un porcentaje.
        ? `<div class="campo"><label>% que paga (${pct(c.pct_min)}–${pct(c.pct_max)})</label>
             <input type="text" inputmode="decimal" id="ed-porcentaje"
                    value="${pct(c.porcentaje)}"></div>`
        // Si este perfil no lo puede cambiar, se MUESTRA pero no se edita. Un
        // Admin que ya lo pactó tiene que poder verlo; lo que no puede es moverlo.
        : `<div class="card-sub" style="margin:8px 0">% que paga:
             <b>${pct(c.porcentaje)}%</b> — ya pactado, solo el Superadmin lo cambia.</div>`}
      ${campoHtml("ed-medios_pago", "Medios de pago", c.medios_pago)}
      ${campoHtml("ed-notas", "Notas", c.notas)}
      <button class="btn btn-verde" id="ed-guardar">Guardar cambios</button></div>`;
    document.getElementById("ed-guardar").addEventListener("click", async () => {
      const v = (id) => document.getElementById(id).value.trim();
      try {
        const cuerpo = {
          nombre_negocio: v("ed-nombre_negocio"), nombre: v("ed-nombre"),
          apellido: v("ed-apellido"), pais: v("ed-pais"),
          contacto: v("ed-contacto"), email: v("ed-email"),
          num_locales: Math.max(1, parseInt(v("ed-num_locales"), 10) || 1),
          dia_cobro: Number(v("ed-dia_cobro")),
          medios_pago: v("ed-medios_pago"), notas: v("ed-notas"),
        };
        // El % solo se manda si este perfil lo puede tocar. Mandarlo siempre es lo
        // que antes pisaba el valor pactado al editar cualquier otra cosa.
        if (c.pct_editable) cuerpo.porcentaje = Number(v("ed-porcentaje").replace(",", "."));
        await api(rutaRol(`clientes/${cid}`), {
          method: "PUT", headers: { "Content-Type": "application/json" },
          body: JSON.stringify(cuerpo),
        });
        alert("Datos actualizados.");
        volver();
      } catch (err) { mostrarError(err.message); }
    });
  });

  document.getElementById("cli-toggle")?.addEventListener("click", async () => {
    // INHABILITAR PIDE LA CLAVE, como en la computadora: apaga todas sus cajas.
    let clave = "";
    if (c.habilitado) {
      const r = await mostrarModal({
        titulo: "Inhabilitar cliente",
        texto: "Todas las cajas de este negocio dejan de vender hasta que lo vuelvas a habilitar.",
        pedirClave: true, textoOk: "Inhabilitar", claseOk: "btn-rojo" });
      if (!r.ok) return;
      clave = r.clave;
    }
    try {
      await api(rutaRol(`clientes/${cid}/habilitado`), {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ habilitado: !c.habilitado, password: clave }),
      });
      volver();
    } catch (err) { mostrarError(err.message); }
  });

  // La lista de LOCALES del cliente. Desde acá se entra a cada uno: es la
  // jerarquía que pidió Danny — cartera → cliente → local → su información.
  (async () => {
    const cont = document.getElementById("cli-locales-lista");
    if (!cont) return;
    try {
      const locs = await api(rutaRol(`clientes/${cid}/locales`));
      cont.innerHTML = locs.length ? locs.map(l => `
        <div class="fila" data-lid="${l.id}" style="cursor:pointer">
          <div class="fila-izq">
            <div class="fila-nombre">🏪 ${esc(l.nombre || "Local")}</div>
            <div class="fila-detalle">${esc(l.encargado || "sin encargado")}${
              l.porcentaje != null ? " · cobra " + fmtPct(l.porcentaje) + "%" : ""}</div>
          </div>
          <span style="flex-shrink:0;color:var(--texto-sec)">›</span>
        </div>`).join("") : '<div class="vacio">Este cliente no tiene locales.</div>';
      cont.querySelectorAll(".fila[data-lid]").forEach(f =>
        f.addEventListener("click", () => abrirDetalleLocal(
          Number(f.dataset.lid), cid, c.nombre_negocio || c.usuario,
          () => abrirDetalleCliente(cid, alTerminar))));
      // Como va cada local en el periodo de cobro en curso.
      locs.forEach(async (l) => {
        try {
          const n = await api(rutaRol(`locales/${l.id}/periodo`));
          const det = cont.querySelector(`.fila[data-lid="${l.id}"] .fila-detalle`);
          if (!det) return;
          const col = n.positivo ? "#4ADE80" : "#FCA5A5";
          const txt = n.resultado > 0 ? "ganando" : (n.resultado < 0 ? "perdiendo" : "en cero");
          det.insertAdjacentHTML("beforeend",
            `<div style="color:${col}">Periodo en curso: ${txt} ${esc(n.resultado_fmt)}</div>`);
        } catch (e) { /* sin el dato, la fila queda como estaba */ }
      });
    } catch (err) {
      cont.innerHTML = '<div class="vacio">No se pudo cargar.</div>';
    }
  })();

  document.getElementById("cli-pago")?.addEventListener("click", () => {
    document.getElementById("cli-form-slot").innerHTML =
      `<div class="card" style="margin-top:10px">${formPagoHtml("cp")}</div>`;
    document.getElementById("cp-guardar").addEventListener("click", async () => {
      const datos = leerPagoForm("cp");
      if (!datos.monto || datos.monto <= 0) { mostrarError("Ingrese un monto válido."); return; }
      try {
        await api(rutaRol(`clientes/${cid}/pago`), {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify(datos),
        });
        alert("Pago registrado. Se actualizó la deuda.");
        volver();
      } catch (err) { mostrarError(err.message); }
    });
  });

  // El cierre en PDF: mismo documento que la computadora. El Vendedor no llega
  // a esta ficha, y el servidor igual le responde 403.
  document.getElementById("cli-cierre")?.addEventListener("click", () =>
    pedirCierrePdf(rutaRol(`clientes/${cid}/cierre.pdf`),
                   `cierre_${(c.nombre_negocio || c.usuario).replace(/ /g, "_")}`));

  // NO HAY "crear local" NI "editar local" ACA. Los dos manejadores que habia
  // estaban colgados de botones (cli-local, cli-locales-editar) que ya no se
  // pintan en ningun lado, y el servidor devuelve 403 a las dos rutas
  // (SOLO_DESDE_LA_COMPUTADORA). Eran codigo muerto que ademas contradecia la
  // regla: desde el telefono se VE, se crea y se cambia en la computadora.

  document.getElementById("cli-codigo")?.addEventListener("click", async () => {
    try {
      // UN código, el del dueño: con él abre su perfil la primera vez. Los
      // locales no tienen código y los cajeros entran con su clave (Danny,
      // 27 oct 2026).
      const d = await api(rutaRol(`clientes/${cid}/codigo_dueno`));
      if (!d.codigo) { alert("Este cliente no tiene locales todavía."); return; }
      alert(`Código de activación\n\n${d.codigo}\n\nEntrégaselo al dueño: con él abre su perfil la primera vez. ` +
            `Los cajeros no lo usan: entran con el usuario y la clave que les pone el dueño.`);
    } catch (err) { mostrarError(err.message); }
  });

  document.getElementById("cli-tickets")?.addEventListener("click", () =>
    abrirTicketsCliente(cid, c.nombre_negocio || c.usuario));

  // Mover un cliente de responsable: SOLO el superadmin, y el candado de verdad
  // está en el núcleo (no basta con esconder el botón). Se muestra a quién lo
  // lleva hoy para que se vea qué está cambiando.
  const btnTransf = document.getElementById("cli-transferir");
  if (btnTransf) btnTransf.addEventListener("click", async () => {
    const d = await api("/api/superadmin/destinos");
    const opA = d.admins.map(x =>
      `<option value="a${x.id}">Admin: ${x.nombre}</option>`).join("");
    document.getElementById("cli-form-slot").innerHTML = `
      <div class="card" style="margin-top:10px">
      <div class="card-titulo">Transferir a otro responsable</div>
      <div class="card-sub" style="margin-bottom:8px">
        Hoy lo lleva <b>${c.encargado || "—"}</b>. Lo que el cliente paga
        no cambia: solo cambia quién lo atiende y a quién le entra la comisión.</div>
      <div class="campo"><label>Nuevo responsable</label>
        <select id="tr-destino">
          <option value="s0">Cliente directo del Superadmin</option>
          ${opA}
        </select></div>
      <button class="btn btn-verde" id="tr-ok">Transferir</button></div>`;
    document.getElementById("tr-ok").addEventListener("click", async () => {
      const val = document.getElementById("tr-destino").value;
      const id = Number(val.slice(1));
      const cuerpo = { admin_id: val[0] === "a" ? id : null };
      try {
        const r = await api(`/api/superadmin/clientes/${cid}/transferir`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify(cuerpo),
        });
        alert(r.mensaje);
        volver();
      } catch (err) { mostrarError(err.message); }
    });
  });

  const btnBorrar = document.getElementById("cli-eliminar");
  if (btnBorrar) btnBorrar.addEventListener("click", async () => {
    const r = await mostrarModal({
      titulo: "Eliminar cliente", pedirClave: true, textoOk: "Eliminar", claseOk: "btn-rojo",
      etiquetaClave: "Tu contraseña de superadmin",
      texto: `¿ELIMINAR PERMANENTEMENTE a ${c.nombre_negocio || c.usuario}?\nSe borran todos sus tickets, cajeros y locales. No se puede deshacer.`,
    });
    if (!r.ok) return;
    try {
      await api(`/api/superadmin/clientes/${cid}/eliminar`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password: r.clave }),
      });
      alert("Cliente eliminado.");
      volver();
    } catch (err) { mostrarError(err.message); }
  });
}

// Ficha de UN LOCAL: toda su información y sus tickets (los locales no tienen
// código de activación: el código es del dueño). Solo se MIRA — crear y cambiar datos es de la computadora.
async function abrirDetalleLocal(lid, cid, nombreCliente, volverAlCliente) {
  const esSuper = SESION.rol === "superadmin";
  let l = {};
  try { l = await api(rutaRol(`locales/${lid}`)); } catch (err) { mostrarError(err.message); return; }

  const dato = (v) => esc(v || "—");
  abrirDetalle({
    titulo: l.nombre || "Local",
    sub: nombreCliente || "",
    html: `<div class="card">
      <div class="card-titulo">${esc(l.nombre || "Local")}</div>
      <div class="card-sub">Encargado: ${dato(l.encargado)}</div>
      <div class="card-sub">Teléfono: ${dato(l.telefono)}</div>
      <div class="card-sub">Email: ${dato(l.email)}</div>
      <div class="card-sub">Dirección: ${dato(l.direccion)}</div>
      <div class="card-sub">Ciudad: ${dato(l.ciudad)}</div>
      <div class="card-sub">País: ${dato(l.pais)}</div>
      <div class="card-sub">Límite de cajeros: ${l.limite_cajeros ?? "—"}</div>
      <div class="card-sub">Día de cobro: ${esc(l.dia_cobro_txt || "—")}</div>
      <div class="card-sub" style="margin-top:6px">Cobra por ticket:
        <b>${l.porcentaje != null ? fmtPct(l.porcentaje) + "%" : "sin definir"}</b></div>
      <div style="margin:6px 0">${l.activo
        ? '<span class="chip chip-verde">ACTIVO</span>'
        : '<span class="chip chip-rojo">INACTIVO</span>'}</div>
    </div>
    <div class="card">
      <div class="card-titulo">Periodo de cobro en curso</div>
      <div id="loc-periodo"><div class="cargando">Cargando…</div></div>
    </div>
    <div class="card">
      <div class="card-titulo">Facturas</div>
      <div id="loc-facturas"><div class="cargando">Cargando…</div></div>
    </div>
    <div class="card">
      <div class="acciones-ticket">
        <button class="btn" id="loc-tickets">📋 Tickets de este local</button>
        <button class="btn ${l.activo ? "btn-ambar" : "btn-verde"}" id="loc-toggle">${
          l.activo ? "🚫 Inhabilitar local" : "✓ Habilitar local"}</button>
      </div>
      <div class="card-sub" style="margin-top:6px;color:var(--texto-sec)">
        Para cambiar los datos o el porcentaje de este local, usa la computadora.</div>
    </div>`,
  });

  document.getElementById("det-volver")?.addEventListener("click", (e) => {
    if (volverAlCliente) { e.stopPropagation(); volverAlCliente(); }
  }, true);

  document.getElementById("loc-tickets")?.addEventListener("click", () =>
    abrirTicketsCliente(cid, `${nombreCliente} · ${l.nombre || "local"}`, lid));

  (async () => {
    const pc = document.getElementById("loc-periodo");
    try { const n = await api(rutaRol(`locales/${lid}/periodo`)); if (pc) pc.innerHTML = htmlPeriodo(n); }
    catch (e) { if (pc) pc.innerHTML = '<div class="vacio">No se pudo cargar.</div>'; }
    const fc = document.getElementById("loc-facturas");
    try { const r = await api(rutaRol(`locales/${lid}/facturas`)); pintarFacturas(fc, r.facturas || [], true); }
    catch (e) { if (fc) fc.innerHTML = '<div class="vacio">No se pudo cargar.</div>'; }
  })();

  document.getElementById("loc-toggle")?.addEventListener("click", async () => {
    const r = await mostrarModal({
      titulo: l.activo ? "Inhabilitar local" : "Habilitar local",
      texto: l.activo
        ? `¿Inhabilitar «${l.nombre}»? Sus cajas no podrán emitir tickets.`
        : `¿Habilitar «${l.nombre}» de nuevo?`,
      pedirClave: true, textoOk: l.activo ? "Inhabilitar" : "Habilitar",
      claseOk: l.activo ? "btn-ambar" : "btn-verde",
      etiquetaClave: esSuper ? "Tu contraseña de superadmin" : "Tu contraseña",
    });
    if (!r.ok) return;
    try {
      await api(rutaRol(`locales/${lid}/activo`), {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ activo: !l.activo, password: r.clave }),
      });
      abrirDetalleLocal(lid, cid, nombreCliente, volverAlCliente);
    } catch (err) { mostrarError(err.message); }
  });
}


async function abrirTicketsCliente(cid, nombre, soloLocal) {
  const cont = document.getElementById("contenido");
  const card = document.createElement("div");
  card.className = "card";
  card.innerHTML = `<div class="card-titulo">Tickets — ${nombre}</div>
    <div id="sat-local-slot"></div>
    <div class="buscador"><input type="text" id="sat-buscar" placeholder="Buscar código o hipódromo…"></div>
    <div id="sat-lista"><div class="cargando">Cargando…</div></div>
    <button class="btn btn-secundario" id="sat-cerrar" style="margin-top:8px">Cerrar</button>`;
  card.dataset.ficha = "1";
  cont.prepend(card);
  card.scrollIntoView({ behavior: "smooth", block: "start" });
  document.getElementById("sat-cerrar").addEventListener("click", () => card.remove());

  const locales = await api(rutaRol(`clientes/${cid}/locales`));
  let localSel = "";
  document.getElementById("sat-local-slot").innerHTML = htmlSelectorLocal("sat-local", locales, "");
  document.getElementById("sat-local")?.addEventListener("change", (e) => { localSel = e.target.value; cargar(); });

  async function cargar() {
    const q = document.getElementById("sat-buscar").value.trim();
    const params = new URLSearchParams();
    if (q) params.set("buscar", q);
    if (localSel) params.set("local_id", localSel);
    // `soloLocal` acota a UN local: es lo que hace falta al entrar desde la ficha
    // de un local en vez de desde la del cliente.
    if (soloLocal) params.set("local_id", soloLocal);
    const tickets = await api(rutaRol(`clientes/${cid}/tickets?` + params.toString()));
    const lista = document.getElementById("sat-lista");
    if (!tickets.length) { lista.innerHTML = '<div class="vacio">Sin tickets.</div>'; return; }
    lista.innerHTML = tickets.map((t, i) => `
      <div class="ticket-row ${i % 2 ? 'impar' : 'par'}" data-ficha="${i}" style="cursor:pointer">
        <div class="ticket-top"><span>${t.codigo}</span><span>${t.monto_fmt}</span></div>
        <div class="ticket-bottom">
          <span>${t.hipodromo} · ${t.tipo}${t.carrera_num ? " · Carrera #" + t.carrera_num : ""}</span>
          ${chipEstado(t.estado)}
        </div>
      </div>`).join("");
    // Tocar el ticket abre su ficha completa, con el PIN adentro — igual que en
    // la computadora. En la fila NO va (Danny lo pidió así).
    lista.querySelectorAll("[data-ficha]").forEach(fila => {
      fila.addEventListener("click", () =>
        fichaTicket(tickets[+fila.dataset.ficha], cid, cargar));
    });
  }
  let timer;
  document.getElementById("sat-buscar").addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(cargar, 300); });
  await cargar();
}

// ── Cobranza (Superadmin): lo que deben TODOS los clientes ───────────────────
// El cliente le paga a quien lo lleva (un Admin, o el superadmin si es directo) y
// ese después entrega la parte que no es suya.
async function vistaSACobranza() {
  setTitulo("Cobranza", "Saldos en tiempo real");
  const cont = document.getElementById("contenido");
  cont.innerHTML = '<div class="cargando">Cargando…</div>';
  // El cuadro "Por Admin" y los pagos por confirmar son SOLO del Superadmin: un
  // Admin no tiene por qué enterarse de qué otros Admins hay ni de cuánto deben.
  // Antes esta pantalla era la misma para los dos y al Admin le salía "Por Admin ·
  // No hay Admins todavía", que además de sobrar era información ajena.
  const esSuper = SESION.rol === "superadmin";
  const [r, vendedores, entregas] = await Promise.all([
    api(rutaRol("cobranza")),
    esSuper ? api("/api/superadmin/deuda_vendedores") : Promise.resolve([]),
    esSuper ? api("/api/superadmin/entregas") : Promise.resolve([]),
  ]);
  const pendientes = entregas.filter(e => e.estado === "declarada");

  cont.innerHTML = `
    ${pendientes.length ? `<div class="card" style="border-color:var(--ambar)">
      <div class="card-titulo">⏳ Pagos pendientes</div>
      <div class="card-sub" style="margin-bottom:8px">Confirme la recepción solo si el monto coincide.</div>
      ${pendientes.map(e => `
        <div class="fila">
          <div class="fila-izq">
            <div class="fila-nombre">${e.vendedor} · ${e.monto_fmt}</div>
            <div class="fila-detalle">${e.fecha}${e.medio_pago ? " · " + e.medio_pago : ""}${e.nota ? " · " + e.nota : ""}</div>
          </div>
          <div style="display:flex;gap:6px;flex-shrink:0">
            <button class="btn-mini" style="background:var(--verde)" data-ok="${e.id}">✓</button>
            <button class="btn-mini rojo" data-no="${e.id}">✕</button>
          </div>
        </div>`).join("")}
    </div>` : ""}

    <div class="kpi-grid">
      <!-- "Comision por cobrar" era el total HISTORICO de todo lo generado, que
           no es lo que hay que ir a cobrar: se quito. Lo que importa es la DEUDA
           del periodo de facturacion en curso, que baja sola cuando pagan. -->
      <div class="card"><div class="card-titulo">Deuda de clientes</div>
        <div class="card-valor" style="color:${
          parseFloat(String(r.total_deuda_fmt).replace(/[^0-9]/g, "")) > 0
            ? "#FCA5A5" : "#4ADE80"}">${r.total_deuda_fmt}</div>
        <div class="card-sub">del periodo de facturacion en curso</div></div>
    </div>

    ${esSuper && vendedores.length ? `<div class="card">
      <div class="card-titulo">Por Admin</div>
      ${vendedores.map(v => `
        <div class="fila">
          <div class="fila-izq">
            <div class="fila-nombre">${v.nombre}</div>
            <div class="fila-detalle">${v.clientes} cliente(s) · comisión ${v.para_stabletrack_fmt} ·
              ya pagado ${v.entregado_confirmado_fmt}</div>
          </div>
          <div class="fila-monto" style="color:${v.debe_entregar > 0 ? '#FBBF24' : '#4ADE80'}">
            ${v.debe_entregar > 0 ? v.debe_entregar_fmt : "Al día"}</div>
        </div>`).join("")}
    </div>` : ""}

    <div class="card">
      <div class="card-titulo">Cliente por cliente</div>
      ${r.clientes.map(c => `
        <div class="fila" style="flex-direction:column;align-items:stretch;gap:3px">
          <div style="display:flex;justify-content:space-between;gap:8px">
            <div class="fila-nombre">${c.nombre_negocio || c.usuario}</div>
            <div class="fila-monto" style="color:${c.debe > 0 ? '#FBBF24' : '#4ADE80'}">
              ${c.debe > 0 ? c.debe_fmt : "Al día"}</div>
          </div>
          <div class="fila-detalle">${c.vendedor} · apostado ${c.apostado_fmt}</div>
          <div class="fila-detalle">Paga ${pct(c.porcentaje)}% →
            <b style="color:#93C5FD">StableTrack ${c.para_stabletrack_fmt}</b></div>
          <div class="fila-detalle">Ya cobrado: ${c.cobrado_fmt}</div>
        </div>`).join("")}
    </div>`;

  cont.querySelectorAll("[data-ok],[data-no]").forEach(b => {
    b.addEventListener("click", async () => {
      const id = b.dataset.ok || b.dataset.no;
      const ok = !!b.dataset.ok;
      if (!ok && !confirm("¿Rechazar este pago? El saldo del Admin no se modifica.")) return;
      try {
        await api(rutaRol(`entregas/${id}/confirmar`), {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ confirmada: ok }),
        });
        await vistaSACobranza();
      } catch (err) { mostrarError(err.message); }
    });
  });
}

// Los Admins del Superadmin. Antes era un árbol de dos niveles (cada Admin con sus
// vendedores colgando); sin ese rol la jerarquía es superadmin → admins → clientes,
// así que es una lista plana.
async function vistaSAVendedores() {
  setTitulo("Admins");
  const cont = document.getElementById("contenido");
  // Sin "Agregar Admin": los Admin se crean en la computadora.
  cont.innerHTML = `
    <div id="sa-equipo" style="margin-top:10px"><div class="cargando">Cargando…</div></div>`;

  async function cargar() {
    const box = document.getElementById("sa-equipo");
    box.innerHTML = '<div class="cargando">Cargando…</div>';
    const eq = await api(rutaRol("equipo"));
    if (!eq.admins.length) {
      box.innerHTML = `<div class="card"><div class="vacio">Todavía no tienes Admins.
        Créalos con el botón de arriba.</div></div>`;
      return;
    }
    box.innerHTML = `<div class="card">` + eq.admins.map(a => `
      <div class="fila" data-adm="${a.id}" style="cursor:pointer">
        <div class="fila-izq"><div class="fila-nombre">🛡️ ${a.nombre}</div>
          <div class="fila-detalle">${a.n_directos} cliente(s)</div></div>
        ${a.habilitado ? '<span class="chip chip-verde">ACTIVO</span>'
                       : '<span class="chip chip-rojo">INACTIVO</span>'}
      </div>`).join("") + `</div>`;
    box.querySelectorAll(".fila[data-adm]").forEach(f =>
      f.addEventListener("click", () => abrirDetalleVendedor(Number(f.dataset.adm), vistaSAVendedores)));
  }

  await cargar();
}

function abrirEditarVendedor(vid, v, alTerminar) {
  const slot = document.getElementById("vd-form-slot");
  if (!slot) return;
  slot.innerHTML = `<div class="card" style="margin-top:10px">
    <div class="card-titulo">Editar datos</div>
    ${campoHtml("vE-nombre", "Nombre", v.nombre || "")}
    ${campoHtml("vE-apellido", "Apellido", v.apellido || "")}
    ${campoHtml("vE-pais", "País", v.pais || "")}
    ${campoHtml("vE-email", "Email", v.email || "")}
    ${campoHtml("vE-telefono", "Teléfono", v.telefono || "")}
    <div class="acciones-ticket">
      <button class="btn btn-verde" id="vE-guardar">Guardar cambios</button>
      <button class="btn btn-secundario" id="vE-cancelar">Cancelar</button>
    </div></div>`;
  slot.scrollIntoView({ behavior: "smooth", block: "nearest" });
  document.getElementById("vE-cancelar").addEventListener("click", () => { slot.innerHTML = ""; });
  document.getElementById("vE-guardar").addEventListener("click", async () => {
    const val = (id) => document.getElementById(id).value.trim();
    try {
      await api(rutaRol(`vendedores/${vid}`), {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          nombre: val("vE-nombre"), apellido: val("vE-apellido"), pais: val("vE-pais"),
          email: val("vE-email"), telefono: val("vE-telefono"),
        }),
      });
      alert("Datos actualizados.");
      if (alTerminar) alTerminar(); else irA(VISTA_ACTUAL);
    } catch (err) { mostrarError(err.message); }
  });
}

// ── Ficha de un vendedor o admin (Superadmin y Admin) ──────────────────────
// Tocar un Admin tiene que llevarte a SU negocio: quiénes son sus clientes,
// cuánto le deben, cuánto gana él y cuánto tiene que entregarte. Antes esto era
// un cuadrito con un solo botón ("Inhabilitar") y no había manera de ver su
// cartera desde el teléfono.
async function abrirDetalleVendedor(vid, alTerminar) {
  const esSuper = SESION.rol === "superadmin";
  const v = await api(rutaRol(`vendedores/${vid}`));
  const volver = () => { if (alTerminar) alTerminar(); else irA(VISTA_ACTUAL); };

  const clientes = v.clientes.length
    ? v.clientes.map(c => `
      <div class="fila" data-cid="${c.id}" style="cursor:pointer">
        <div class="fila-izq">
          <div class="fila-nombre">🏇 ${c.nombre_negocio || c.usuario}</div>
          <div class="fila-detalle">${pct(c.porcentaje)}% · apostado ${c.apostado_fmt}</div>
        </div>
        <span style="color:${c.debe > 0 ? "#FCA5A5" : "#4ADE80"};flex-shrink:0">debe ${c.debe_fmt} ›</span>
      </div>`).join("")
    : `<div class="vacio">Todavía no tiene clientes.</div>`;

  abrirDetalle({
    titulo: v.nombre,
    sub: "Admin",
    html: `
      <div class="kpi-grid">
        <div class="card"><div class="card-titulo">Le deben sus clientes</div>
          <div class="card-valor" style="color:#FBBF24">${v.por_cobrar_fmt}</div></div>
        <div class="card"><div class="card-titulo">Tiene que entregar</div>
          <div class="card-valor" style="color:#FCA5A5">${v.debe_entregar_fmt}</div></div>
      </div>

      <div class="card">
        <div class="card-titulo">${v.nombre}</div>
        <div class="card-sub">Usuario: ${v.usuario} · ${v.n_clientes} cliente(s)</div>
        <div class="card-sub">Apostado por su cartera: ${v.apostado_fmt}</div>
        <div class="card-sub">Lo que gana él: ${v.gana_fmt}</div>
        <div class="card-sub">Ya entregó: ${v.entregado_fmt}${
          v.pendiente_fmt && v.pendiente_fmt !== "$0"
            ? ` · esperando tu confirmación: ${v.pendiente_fmt}` : ""}</div>
        <div style="margin:6px 0">${v.habilitado
          ? '<span class="chip chip-verde">ACTIVO</span>'
          : '<span class="chip chip-rojo">INACTIVO</span>'}</div>
        <div class="acciones-ticket">
          <!-- Solo MIRAR. Editar sus datos, pactar el reparto y eliminarlo se
               hacen en la computadora: son decisiones que no se toman de paso.
               Queda inhabilitar, que es la unica urgente estando fuera. -->
          <button class="btn ${v.habilitado ? "btn-ambar" : "btn-verde"}" id="vd-toggle">${
            v.habilitado ? "🚫 Inhabilitar" : "✓ Habilitar"}</button>

        </div>
        <div id="vd-form-slot"></div>
      </div>

      <div class="card">
        <div class="card-titulo">Sus clientes</div>
        ${clientes}
      </div>`,
  });



  // El reparto se pacta CON CADA ADMIN, no de forma general: por eso vive acá y
  // no en Configuración. Vacío = ese Admin usa el valor general.
  // El bloque de "Reparto pactado" salio del movil: se pacta en la
  // computadora. El Admin lo sigue VIENDO en su Mi cuenta.

  // Desde acá se entra a la ficha del cliente, para cobrarle o editarlo sin
  // tener que volver a buscarlo en otra pestaña.
  document.querySelectorAll("#det-cuerpo .fila[data-cid]").forEach(f =>
    f.addEventListener("click", () =>
      abrirDetalleCliente(Number(f.dataset.cid), () => abrirDetalleVendedor(vid, alTerminar))));

  document.getElementById("vd-editar")?.addEventListener("click", () =>
    abrirEditarVendedor(vid, v, alTerminar));

  document.getElementById("vd-toggle")?.addEventListener("click", async () => {
    let clave = "";
    if (v.habilitado) {
      const r = await mostrarModal({
        titulo: "Inhabilitar Admin",
        texto: "No va a poder entrar hasta que lo vuelvas a habilitar.",
        pedirClave: true, textoOk: "Inhabilitar", claseOk: "btn-rojo" });
      if (!r.ok) return;
      clave = r.clave;
    }
    try {
      await api(rutaRol(`vendedores/${vid}/habilitado`), {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ habilitado: !v.habilitado, password: clave }),
      });
      volver();
    } catch (err) { mostrarError(err.message); }
  });

  // Acá vivían «Convertir en Admin» y «Reasignar admin»: los dos actuaban sobre un
  // VENDEDOR. Sin ese rol no hay a quién ascender ni de dónde mover a nadie.

  const btnBorrar = document.getElementById("vd-eliminar");
  if (btnBorrar) btnBorrar.addEventListener("click", async () => {
    const r = await mostrarModal({
      titulo: "Eliminar Admin", pedirClave: true, textoOk: "Eliminar", claseOk: "btn-rojo",
      etiquetaClave: "Tu contraseña de superadmin",
      texto: `¿ELIMINAR PERMANENTEMENTE a ${v.nombre}?\nSus clientes pasan a ser directos tuyos. No se puede deshacer.`,
    });
    if (!r.ok) return;
    try {
      await api(`/api/superadmin/vendedores/${vid}/eliminar`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password: r.clave }),
      });
      alert("Admin eliminado.");
      volver();
    } catch (err) { mostrarError(err.message); }
  });
}

async function vistaSANotificaciones() {
  setTitulo("Notificaciones");
  const cont = document.getElementById("contenido");
  cont.innerHTML = '<div class="cargando">Cargando…</div>';
  const items = await api(rutaRol("notificaciones"));
  if (!items.length) { cont.innerHTML = '<div class="vacio">✅ No hay notificaciones pendientes.</div>'; return; }
  const iconos = { eliminar_ticket: "🗑", reset_clave: "🔑", pago_reportado: "💵" };
  const accionTxt = {
    eliminar_ticket: "Solicita ELIMINAR un ticket",
    reset_clave: "Solicita restablecer su contraseña",
    pago_reportado: "Reporta que ya pagó",
  };
  cont.innerHTML = items.map(n => `
    <div class="card" data-sid="${n.id}">
      <div class="card-titulo">${iconos[n.tipo] || "🔔"} ${accionTxt[n.tipo] || "Solicitud"}</div>
      <div class="card-sub" style="font-weight:600">Cliente: ${n.cliente_nombre}${n.tipo === "eliminar_ticket" && n.referencia ? ` · Ticket ${n.referencia}` : ""}</div>
      <div class="card-sub">${n.detalle || ""}</div>
      <div class="card-sub" style="opacity:.7">${n.fecha}</div>
      <div class="acciones-ticket">
        <button class="btn btn-verde" data-accion="aprobar">✓ Aprobar</button>
        <button class="btn btn-secundario" data-accion="rechazar">Rechazar</button>
      </div>
    </div>
  `).join("");
  cont.querySelectorAll(".card[data-sid]").forEach(card => {
    const sid = Number(card.dataset.sid);
    const n = items.find(x => x.id === sid);
    card.querySelector('[data-accion="aprobar"]').addEventListener("click", async () => {
      let nuevaClave = "";
      if (n.tipo === "reset_clave") {
        nuevaClave = prompt(`Nueva contraseña para ${n.referencia}:`) || "";
        if (!nuevaClave) return;
      }
      const r = await mostrarModal({
        titulo: "Confirmar", pedirClave: true, textoOk: "Aprobar", claseOk: "btn-verde",
        etiquetaClave: "Tu contraseña de superadmin",
        // En un pago se escribe lo que se RECIBIÓ, no se da por bueno lo que el
        // dueño dijo: de comparar las dos cifras sale si quedaron tablas o si le
        // queda saldo a favor. Viene pre-llenado con lo reportado.
        pedirMonto: n.tipo === "pago_reportado"
          ? { etiqueta: "¿Cuánto recibiste de verdad?", valor: n.monto } : null,
        texto: n.tipo === "eliminar_ticket"
          ? `¿ELIMINAR el ticket ${n.referencia}? No se puede deshacer.`
          : n.tipo === "pago_reportado"
          // Sin esta rama salía "¿Restablecer la contraseña de {…}?" con el
          // contenido interno del reporte a la vista. Y acá se está aprobando
          // plata: el texto tiene que decir exactamente qué se va a descontar.
          ? `${n.detalle}\n\nConfírmelo solo si el dinero ya llegó. Se le descuenta de su deuda.`
          : `¿Restablecer la contraseña de ${n.referencia}?`,
      });
      if (!r.ok) return;
      // El MEDIO se reconfirma igual que el monto: lo que vale es lo que vio
      // quien recibió, no lo que dijo el dueño.
      let medioReal = "";
      if (n.tipo === "pago_reportado") {
        medioReal = prompt("¿Por dónde le llegó de verdad? (efectivo, transferencia, Nequi…)",
                           "Efectivo") || "";
        if (!medioReal.trim()) { mostrarError("Hay que decir por dónde llegó."); return; }
      }
      try {
        const resp = await api(rutaRol(`notificaciones/${sid}/aprobar`), {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ password: r.clave, nueva_clave: nuevaClave,
                                 monto_real: r.monto, medio_real: medioReal.trim() }),
        });
        alert(resp.mensaje || "Listo.");
        vistaSANotificaciones();
      } catch (err) { mostrarError(err.message); }
    });
    card.querySelector('[data-accion="rechazar"]').addEventListener("click", async () => {
      if (!confirm("¿Rechazar esta solicitud?")) return;
      await api(rutaRol(`notificaciones/${sid}/rechazar`), { method: "POST" });
      vistaSANotificaciones();
    });
  });
}

async function vistaSAPagos() {
  // "Pagos" ES el historial por cliente, igual que en el Admin. Danny (21 ago
  // 2026): "el historial global debe ser global literal (adaptado a los filtros
  // de tiempo tambien) diciendote cuanto haz cobrado en total entre todos esos
  // pagos".
  //
  // Lo que habia antes era una lista de pagos sueltos con sus propios filtros y
  // su propio boton al historial. Eran dos pantallas contando lo mismo de dos
  // maneras.
  await vistaHistorialGlobal("Pagos");
}

// El hueco donde `activarMisAvisos()` pinta la lista de avisos que uno quiere
// recibir por Telegram.
//
// ESTA FUNCION FALTABA. Se llamaba desde dos sitios —la pantalla "Mi cuenta" del
// Superadmin y la del Admin— y no existia en ninguna parte, asi que "Mi cuenta"
// no se dibujaba: la pantalla entera moria con «tarjetaMisAvisosHtml is not
// defined» y en su lugar salia el triangulito de error.
//
// Todo lo demas ya estaba: `activarMisAvisos()` rellena este hueco, y el
// servidor tiene sus dos rutas (/api/equipo/mis_avisos, GET y POST). Faltaba
// unicamente el cascaron.
//
// Lo encontro la prueba a dedo del telefono del 6 sep 2026, recorriendo las
// nueve secciones una por una. Ningun analisis del codigo lo habia visto, porque
// el archivo parsea perfecto: el fallo solo aparece al ABRIR esa pantalla.
function tarjetaMisAvisosHtml() {
  return `<div class="card">
    <div class="card-titulo">🔔 Qué avisos quiero recibir</div>
    <div class="card-sub">Llegan a tu Telegram. Lo que desmarques deja de
      llegarte a vos; a los demás les sigue llegando igual.</div>
    <div id="ma-lista"><div class="cargando">Cargando…</div></div>
  </div>`;
}


async function activarMisAvisos() {
  const slot = document.getElementById("ma-lista");
  if (!slot) return;
  let d;
  try { d = await api("/api/equipo/mis_avisos"); }
  catch { slot.innerHTML = '<div class="vacio">No se pudo cargar.</div>'; return; }
  slot.innerHTML =
    (d.telegram_conectado ? "" :
      `<div class="card-sub" style="color:#FBBF24">⚠ Todavía no conectó su Telegram:
        marque lo que quiera, pero no le va a llegar nada hasta que lo conecte.</div>`) +
    d.avisos.map(a => `
      <label class="fila" style="cursor:pointer">
        <span class="fila-izq"><span class="fila-nombre">${esc(a.etiqueta)}</span></span>
        <input type="checkbox" data-av="${esc(a.tipo)}" ${a.on ? "checked" : ""}>
      </label>`).join("") +
    `<button class="btn btn-verde" id="ma-guardar" style="margin-top:8px">Guardar</button>`;
  document.getElementById("ma-guardar").addEventListener("click", async (e) => {
    e.target.disabled = true;
    const apagados = [...slot.querySelectorAll("[data-av]")]
      .filter(c => !c.checked).map(c => c.dataset.av);
    try {
      const r = await api("/api/equipo/mis_avisos", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ apagados }),
      });
      alert(r.mensaje);
    } catch (err) { mostrarError(err.message); }
    e.target.disabled = false;
  });
}

async function vistaSACuenta() {
  setTitulo("Mi cuenta", "Superadmin");
  // La Configuración del Superadmin vivía SOLO en la computadora: desde el
  // teléfono no se podía cambiar el usuario ni conectar los grupos de Telegram.
  // (El reparto NO va acá: se pacta con cada Admin, en su ficha.)
  // Si la carga falla NO se pinta el formulario: saldría con los campos vacíos y
  // guardar borraría los dos IDs de Telegram sin que nadie lo pidiera.
  let cfg = null;
  try { cfg = await api("/api/superadmin/config"); } catch (err) { cfg = null; }
  const tarjetaCfg = cfg === null ? `
    <div class="card">
      <div class="card-titulo">⚙️ Configuración</div>
      <div class="card-sub">No se pudo cargar. Vuelve a entrar a esta pantalla:
        no se muestra el formulario en blanco para no borrar lo que ya está
        guardado.</div>
    </div>` : `
    <div class="card">
      <div class="card-titulo">👤 Tus datos</div>
      <div class="card-sub" style="margin:0 0 8px">Usuario: <b>${esc(cfg.usuario || "SUPERADMIN")}</b>
        (no se cambia). Tus clientes directos ven estos datos en Ayuda para
        escribirte o llamarte.</div>
      ${campoHtml("sa-c-nombre", "Nombre", esc(cfg.contacto_nombre || ""))}
      ${campoHtml("sa-c-apellido", "Apellido", esc(cfg.contacto_apellido || ""))}
      ${campoHtml("sa-c-tel", "Teléfono", esc(cfg.contacto_telefono || ""))}
      ${campoHtml("sa-c-email", "Correo", esc(cfg.contacto_email || ""))}
    </div>
    <div class="card">
      <div class="card-titulo">💬 Grupos de Telegram</div>
      ${campoHtml("sa-chat-sa", "Grupo Superadmin (el tuyo)", esc(cfg.chat_superadmin || ""))}
      <div class="card-sub" style="margin:-4px 0 8px">Pagos, solicitudes y entregas,
        más la copia 👁 de lo de cada Admin.</div>
      ${campoHtml("sa-chat-tec", "Grupo Técnico", esc(cfg.chat_tecnico || ""))}
      <div class="card-sub" style="margin:-4px 0 8px">Solo fuentes caídas y avisos
        del sistema, con el estado completo.</div>
      <button class="btn btn-verde" id="sa-cfg-guardar">Guardar configuración</button>
    </div>`;
  document.getElementById("contenido").innerHTML =
    formClaveHtml("sc") + tarjetaCfg + tarjetaMisAvisosHtml();
  activarMisAvisos();
  const btnCfg = document.getElementById("sa-cfg-guardar");
  if (btnCfg) btnCfg.addEventListener("click", async () => {
    const v = (id) => document.getElementById(id).value.trim();
    try {
      const r = await api("/api/superadmin/config", {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          contacto_nombre: v("sa-c-nombre"),
          contacto_apellido: v("sa-c-apellido"),
          contacto_telefono: v("sa-c-tel"),
          contacto_email: v("sa-c-email"),
          chat_superadmin: v("sa-chat-sa"),
          chat_tecnico: v("sa-chat-tec"),
        }),
      });
      alert(r.cambios && r.cambios.length
        ? "Guardado: " + r.cambios.join(", ") + "."
        : "No había nada que cambiar.");
    } catch (err) { mostrarError(err.message); }
  });
  document.getElementById("sc-guardar").addEventListener("click", async () => {
    const datos = leerClaveForm("sc");
    if (!datos) return;
    try {
      await api("/api/superadmin/clave", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(datos),
      });
      alert("Contraseña actualizada.");
      limpiarClaveForm("sc");
    } catch (err) { mostrarError(err.message); }
  });
}

async function vistaSASalud() {
  setTitulo("Salud de conexión");
  const s = await api(rutaRol("salud"));
  // LAS MISMAS PALABRAS QUE EL ESCRITORIO Y QUE TELEGRAM.
  //
  // Antes esta pantalla escribía sus propios nombres y su propio "● CONECTADO /
  // ⚠ SIN RESPUESTA", y la ventana del escritorio decía "✓ conectado" para lo
  // mismo. Danny (29 ago 2026): "el lenguaje no es el mismo... eso es un error
  // grave". Ahora el servidor manda ya resuelto el estado, la frase y la
  // etiqueta; acá solo se pintan.
  const CLASE = { ok: "chip-verde", aviso: "chip-ambar",
                  caido: "chip-rojo", na: "chip-gris" };
  const MARCA = { ok: "●", aviso: "⚠", caido: "⚠", na: "○" };
  const fila = (f) => `
    <div class="fila">
      <div class="fila-izq">
        <div class="fila-nombre">${esc(f.nombre)}</div>
        <div class="fila-detalle">${esc(f.que_hace)}</div>
        <div class="fila-detalle">${esc(f.detalle)}</div>
        ${f.extra ? `<div class="fila-detalle">${esc(f.extra)}</div>` : ""}
      </div>
      <span class="chip ${CLASE[f.estado] || "chip-rojo"}">${MARCA[f.estado] || "⚠"} ${esc(f.etiqueta || "")}</span>
    </div>`;
  // RECUPERAR UNA FUENTE DESDE EL TELEFONO. Danny (13 nov 2026): "Podemos
  // ubicar una manera de poder recuperar el Stake a traves de un telefono?".
  // La pagina ya existia (/fuentes, con la pantalla del servidor) pero no habia
  // forma de llegar desde aca. Solo el Superadmin: es su usuario el que entra.
  const recuperar = SESION.rol === "superadmin"
    ? `<a class="btn" href="/fuentes" target="_blank" rel="noopener"
          style="display:block;text-align:center;margin-bottom:12px">
         🛠 Recuperar una fuente (pantalla del servidor)</a>` : "";
  document.getElementById("contenido").innerHTML = recuperar +
    (s.fuentes || []).map(fila).join("") +
    tarjetaMananaHtml(s) + tarjetaLentasHtml(s);
}

// Cartelera de MAÑANA. Se precarga con anticipación pero no se muestra a los
// cajeros hasta las 7 am del día que corre: acá se ve lo precargado igual,
// porque el punto es saber si ya llegó.
function tarjetaMananaHtml(s) {
  const m = s.manana || {};
  const detalle = Object.entries(m.carreras || {})
    .sort((a, b) => a[0].localeCompare(b[0]))
    .map(([p, n]) => `${esc(p)} (${n})`).join(" · ");
  return `<div class="card">
    <div class="card-titulo">📅 Cartelera de mañana (${esc(m.fecha || "")})</div>
    ${m.n_pistas
      ? `<div class="card-valor">${m.n_pistas} pista(s) · ${m.n_carreras} carrera(s)</div>
         <div class="card-sub">${detalle}</div>`
      : `<div class="card-sub">Todavía no ha llegado nada. Stake la manda una vez,
           a las 23:00, desde el navegador con el userscript abierto.</div>`}
    <div class="card-sub" style="margin-top:6px">
      ${s.hoy_publicada
        ? "La de hoy ya está publicada."
        : `La de hoy no se publica hasta las ${s.hora_publicar}:00 —
           antes de esa hora TwinSpires y TVG todavía la están llenando.`}
    </div>
  </div>`;
}

// Pistas de HOY que van a cerrar tarde porque no las cubre ni Stake ni
// TwinSpires. Estaba calculado y no lo mostraba ninguna pantalla.
function tarjetaLentasHtml(s) {
  const l = s.pistas_lentas || [];
  if (!l.length) {
    return `<div class="card">
      <div class="card-titulo">⏱ Pistas que cierran lento</div>
      <div class="card-sub">Ninguna: hoy todas están cubiertas por Stake o TwinSpires.</div>
    </div>`;
  }
  return `<div class="card">
    <div class="card-titulo">⏱ Pistas que cierran lento (${l.length})</div>
    <div class="card-sub" style="margin-bottom:6px">No las cubre ni Stake ni TwinSpires:
      cierran por el tope y por TVG, que es correcto pero lento.</div>
    ${l.map(p => `<div class="fila"><div class="fila-izq">
        <div class="fila-nombre">${esc(p.nombre || p.codigo || "")}</div>
        <div class="fila-detalle">${p.carreras || 0} carrera(s)</div>
      </div></div>`).join("")}
  </div>`;
}

// ── Vistas: VENDEDOR ──────────────────────────────────────────────────────
/** La deuda nunca es negativa: si pagó de más, eso queda en "cobrado" y la deuda
 *  es cero. El saldo a favor no existe en este negocio. */









// Conectar el Telegram propio. Igual que en la computadora: se abre el bot, se
// pulsa START y el programa captura el chat. Sirve para Vendedor, Admin y Dueño —
// antes solo se podía desde el escritorio, así que quien trabaja con el teléfono
// no tenía forma de recibir sus avisos.
function tarjetaTelegramHtml(conAvisos) {
  // El boton de "que avisos quiero recibir" va JUNTO a donde se conecta el
  // Telegram: es el mismo tema. Antes habia que buscarlo en otra pantalla.
  return `<div class="card">
    <div class="card-titulo">📱 Conectar tu Telegram</div>
    <div class="card-sub" id="tg-estado">Comprobando…</div>
    <div id="tg-pasos"></div>
    ${conAvisos ? `
    <button class="btn" id="tg-avisos" style="margin-top:8px">🔔 Elegir qué avisos quiero recibir</button>
    <div class="card-sub" style="margin-top:4px">Este chat recibe lo de TODOS tus
      locales juntos. Cada local tiene además los suyos, en «Mis locales».</div>
    <div id="tg-avisos-slot"></div>` : ""}
  </div>`;
}


// Los avisos del chat UNIFICADO del dueño: los de todos sus locales juntos.
async function activarAvisosUnificados() {
  const b = document.getElementById("tg-avisos");
  if (!b) return;
  b.addEventListener("click", async () => {
    const slot = document.getElementById("tg-avisos-slot");
    if (slot.innerHTML.trim()) { slot.innerHTML = ""; return; }
    slot.innerHTML = '<div class="cargando">Cargando…</div>';
    let cfg;
    try { cfg = await api("/api/dueno/avisos"); }
    catch (err) { slot.innerHTML = `<div class="vacio">⚠ ${err.message}</div>`; return; }
    slot.innerHTML = `<div id="tgav-lista" style="margin-top:6px"></div>
      <button class="btn btn-verde" id="tgav-guardar" style="margin-top:6px">Guardar avisos</button>`;
    pintarAlertas("tgav-lista", cfg.alertas || []);
    document.getElementById("tgav-guardar").addEventListener("click", async () => {
      try {
        await api("/api/dueno/avisos", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ alertas: leerAlertas("tgav-lista") }),
        });
        alert("Avisos guardados.");
      } catch (err) { mostrarError(err.message); }
    });
  });
}

async function activarTarjetaTelegram() {
  const estado = document.getElementById("tg-estado");
  const pasos = document.getElementById("tg-pasos");
  if (!estado || !pasos) return;
  let info;
  try {
    info = await api("/api/telegram/enlace");
  } catch (err) {
    estado.textContent = err.message;
    return;
  }
  estado.innerHTML = info.conectado
    ? '<span class="chip chip-verde">CONECTADO</span> Ya recibes los avisos.'
    : "Todavía no está conectado.";
  pasos.innerHTML = `
    <div class="card-sub" style="margin-top:8px">
      1) Abre el bot y pulsa <b>START</b>.<br>2) Vuelve aquí y toca «Ya pulsé Start».
    </div>
    <a class="btn btn-verde" href="${info.enlace}" target="_blank" rel="noopener"
       style="display:block;text-align:center;margin-top:8px">Abrir el bot en Telegram</a>
    <button class="btn" id="tg-capturar" style="margin-top:8px">Ya pulsé Start</button>`;
  document.getElementById("tg-capturar").addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    const txt = btn.textContent;
    btn.textContent = "Buscando tu mensaje…"; btn.disabled = true;
    try {
      const r = await api("/api/telegram/capturar", { method: "POST" });
      estado.innerHTML = '<span class="chip chip-verde">CONECTADO</span> ' + r.mensaje;
      pasos.innerHTML = "";
    } catch (err) {
      mostrarError(err.message);
      btn.textContent = txt; btn.disabled = false;
    }
  });
}


// ── PERFIL ADMIN (su cartera = sus clientes + los de sus vendedores) ────────
async function vistaAdminResumen() {
  setTitulo("Mi resumen", SESION.nombre || "");
  const cont = document.getElementById("contenido");
  cont.innerHTML = '<div class="cargando">Cargando…</div>';
  const [r, cta] = await Promise.all([
    api(`/api/admin/resumen`), api("/api/admin/cuenta")]);
  cont.innerHTML = `
    <div class="kpi-grid">
      <div class="card"><div class="card-titulo">Clientes</div>
        <div class="card-valor">${r.n_clientes}</div></div>
      <div class="card"><div class="card-titulo">Tickets</div>
        <div class="card-valor" style="color:#93C5FD">${dato(r.n_tickets)}</div></div>
      <div class="card"><div class="card-titulo">Apostado</div>
        <div class="card-valor" style="color:#FBBF24">${dato(r.apostado_fmt)}</div></div>
    </div>
    <!-- Igual que el Superadmin, pero de SU cartera. -->
    <div class="card" style="border-left:3px solid #4ADE80">
      <div class="card-titulo">💚 Vas ganando esta semana</div>
      <div class="card-valor" style="color:#4ADE80;font-size:26px">${esc(r.gano_semana_fmt || "$0")}</div>
      <div class="card-sub">Del lunes ${esc(r.semana_desde || "")} al domingo ${esc(r.semana_hasta || "")}
        · no baja cuando te pagan, es lo que se generó</div>
    </div>
    <div class="card">
      <div class="card-titulo">Deuda de tu cartera</div>
      <div class="card-valor" style="color:${r.deuda_cartera > 0 ? '#FBBF24' : '#4ADE80'}">${dato(r.deuda_cartera_fmt)}</div>
      <div class="card-sub">Suma de lo que deben todos tus clientes, en vivo.</div>
    </div>
    <!-- Un Admin ve SOLO lo suyo. Aca salian tres tarjetas que no le
         corresponden: "deuda de clientes de administradores" (carteras ajenas),
         "de superadmin" y la "deuda total" del sistema entero. Encima salian
         VACIAS, porque el servidor ni siquiera manda esos campos al Admin. -->
    <!-- Sin "Yo debo al Superadmin": el reparto interno salio del programa. Lo
         que un cliente genera es entero de quien lo lleva. -->
    <button class="btn btn-verde" id="adm-pago-cli" style="margin-bottom:8px">💵 Reportar pago de un cliente</button>
    <div id="adm-pago-form"></div>`;
  const slot = document.getElementById("adm-pago-form");
  document.getElementById("adm-pago-cli").addEventListener("click", async () => {
    const cartera = await api("/api/admin/cartera");
    const clientes = (cartera.clientes || []).map(c => ({ id: c.id, nombre: c.nombre, debe_fmt: c.deuda_fmt }));
    flujoPagoCliente(slot, clientes, (cid) => `/api/admin/clientes/${cid}/pago`, vistaAdminResumen);
  });
}
async function vistaAdminCartera() {
  setTitulo("Mi cartera", SESION.nombre || "");
  const cont = document.getElementById("contenido");
  cont.innerHTML = '<div class="cargando">Cargando…</div>';
  const r = await api("/api/admin/cartera");
  // Sin la lista de vendedores: el Admin ya no tiene a nadie debajo, su cartera
  // son sus clientes y punto. Y «Agregar» lleva directo al alta de cliente, sin
  // preguntar qué, porque ya solo hay una respuesta posible.
  const clis = (r.clientes || []).map(c =>
    `<div class="fila" data-cid="${c.id}" style="cursor:pointer"><span>🏇 ${c.nombre}</span>` +
    // Con saldo a favor decía "debe $0", indistinguible de uno al día.
    (c.saldo_favor > 0
      ? `<span style="color:#4ADE80">a favor ${esc(c.saldo_favor_fmt)} ›</span></div>`
      : `<span style="color:${c.deuda > 0 ? '#FCA5A5' : '#4ADE80'}">debe ${c.deuda_fmt} ›</span></div>`)
  ).join("") || `<div class="vacio">Tu cartera está vacía por ahora.</div>`;
  cont.innerHTML = `
    <div class="card"><div class="card-titulo">Clientes de mi cartera</div>${clis}</div>`;
  // SIN BOTON DE CREAR. Danny (16 y 22 ago 2026): "para crear un nuevo
  // cliente u otra cosa todo tiene que ser por la version de escritorio...
  // lo que no se puede es crear nada, en el superadmin tampoco". El
  // servidor ya lo rechaza (ver SOLO_DESDE_LA_COMPUTADORA); esto quita el
  // boton para no ofrecer lo que no se va a poder hacer.
  cont.querySelectorAll(".fila[data-cid]").forEach(el =>
    el.addEventListener("click", () => abrirDetalleCliente(Number(el.dataset.cid), vistaAdminCartera)));
}

async function vistaAdminCuenta() {
  setTitulo("Mi cuenta", "Admin");
  const cont = document.getElementById("contenido");
  // Sin tarjeta de "Reparto pactado": el reparto interno salio del programa.
  const rep = "";

  cont.innerHTML = `<div class="card"><div class="card-titulo">Seguridad</div>${formClaveHtml("ac")}</div>`
    + rep + tarjetaTelegramHtml() + tarjetaMisAvisosHtml();
  activarMisAvisos();
  activarTarjetaTelegram();
  activarAvisosUnificados();
  document.getElementById("ac-guardar").addEventListener("click", async () => {
    const datos = leerClaveForm("ac");
    if (!datos) return;
    try {
      await api("/api/admin/clave", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(datos),
      });
      alert("Contraseña actualizada.");
      limpiarClaveForm("ac");
    } catch (err) { mostrarError(err.message); }
  });
}

async function vistaAdminPagos() {
  // "Pagos" ES el historial por cliente. Danny (21 ago 2026): "al entrar en pagos
  // deberia es salir lo que hoy sale dentro del boton Historial global (por
  // cliente), no tiene nada de sentido lo que actualmente es Pagos".
  //
  // Lo que habia antes era un formulario para pagarle al Superadmin y el historial
  // de esos pagos. Eso ya no existe: el reparto interno salio del programa y lo
  // que un cliente genera es entero de quien lo lleva. Un Admin no le paga a
  // nadie; cobra a sus clientes. Por eso esta pantalla ahora muestra cuanto lleva
  // pagado cada uno.
  await vistaHistorialGlobal("Pagos");
}

// ── Historial global de cobros (Admin y Superadmin) ─────────────────────────
// Cuánto lleva pagado CADA cliente, con sus locales y cuántas veces pagó. Es
// control: NO va pago por pago —para eso está la lista de "Historial de pagos"—.
// Los porcentajes con los que se calculó cada cifra del historial. Sin ellos una
// cantidad no se puede auditar: no se sabe con qué vara se midió.
function fmtPct(v) {
  const t = Number(v || 0).toFixed(2).replace(/0+$/, "").replace(/\.$/, "");
  return (t || "0").replace(".", ",");
}

function porcentajesFila(f) {
  // Solo el porcentaje con el que se le cobra al cliente. Danny (21 ago 2026):
  // "sigue apareciendo lo del reparto y no se que, el reparto ya no existe".
  // Antes esta linea terminaba en "reparto SA X% / Admin Y%": ese reparto salio
  // del programa, lo que un cliente genera es entero de quien lo lleva.
  let t = `cobra ${fmtPct(f.pct_cliente)}%`;
  if (f.pct_locales && f.pct_locales.length) {
    t += " (" + f.pct_locales.map(([n, v]) => `${esc(n)} ${fmtPct(v)}%`).join(", ") + ")";
  }
  return t;
}

const PERIODOS_COBROS = [
  { id: "hoy", txt: "Hoy" }, { id: "ayer", txt: "Ayer" },
  { id: "semana", txt: "Esta semana" }, { id: "mes", txt: "Este mes" },
  { id: "anio", txt: "Este año" }, { id: "todo", txt: "Todo" },
];
let periodoHist = "mes";

async function vistaHistorialGlobal(titulo) {
  // ESTO ES "PAGOS". Danny (21 ago 2026): "lo que esta actualmente en el boton
  // Pagos de primero es incorrecto, lo correcto es lo que esta dentro de
  // historial global". Y con filtros de tiempo, con el total de todo lo cobrado
  // en ese periodo, y con el PDF saliendo de acuerdo al filtro marcado.
  setTitulo(titulo || "Historial global", "Lo que lleva pagado cada cliente");
  const cont = document.getElementById("contenido");
  cont.innerHTML = '<div class="cargando">Cargando…</div>';
  let h;
  try { h = await api(rutaRol("historial_cobros") + "?periodo=" + periodoHist); }
  catch (err) { mostrarError(err.message); return; }

  // Las tres cifras NO son la misma y por eso van con su nombre completo: una es
  // lo que ya entró, otra lo que le toca a uno de todo lo generado (haya entrado
  // o no), y otra lo que falta por cobrar.
  const filas = (h.filas || []).map(f => {
    const estado = f.saldo_favor > 0
      ? `<span style="color:#4ADE80">a favor ${esc(f.saldo_favor_fmt)}</span>`
      : (f.debe > 0 ? `<span style="color:#FCA5A5">debe ${esc(f.debe_fmt)}</span>`
                    : `<span style="color:#4ADE80">al día</span>`);
    return `<div class="fila" style="flex-direction:column; align-items:stretch; gap:2px">
      <div style="display:flex; justify-content:space-between">
        <div class="fila-nombre">${esc(f.nombre)}</div>
        <div class="fila-monto">${esc(f.total_pagado_fmt)}</div>
      </div>
      <div class="fila-detalle">${esc((f.locales || []).join(", ") || "sin locales")}</div>
      <div class="fila-detalle">${f.n_pagos} pago(s)${
        f.ultimo_pago ? " · último " + esc(f.ultimo_pago) : ""} · ${estado}</div>
      <div class="fila-detalle" style="color:var(--azul-claro)">${porcentajesFila(f)}</div>
    </div>`;
  }).join("") || '<div class="vacio">Todavía no hay cobros registrados.</div>';

  cont.innerHTML = `
    <div class="filtros" id="cobros-periodos" style="margin-bottom:8px">
      ${PERIODOS_COBROS.map(p => `<button class="periodo-chip${
        p.id === periodoHist ? " activo" : ""}" data-id="${p.id}">${p.txt}</button>`).join("")}
    </div>
    <div class="kpi-grid">
      <div class="card" style="border-left:3px solid #4ADE80">
        <div class="card-titulo">💰 Cobrado en total (${esc(h.periodo_txt || "Todo")})</div>
        <div class="card-valor" style="color:#4ADE80;font-size:24px">${esc(h.total_pagado_fmt)}</div>
        <div class="card-sub">${h.n_pagos} pago(s) de ${h.n_clientes} cliente(s)${
          h.desde ? " · " + esc(h.desde) + " a " + esc(h.hasta) : ""}</div>
      </div>
      <!-- Se quito "Tu parte de todo lo generado": era la tajada que dejaba el
           reparto interno, que ya no existe. Lo que un cliente genera es entero
           de quien lo lleva, asi que esa cifra ya no significaba nada. -->
    </div>
    <div class="card">
      <div class="card-sub">Todavía por cobrar: <b>${esc(h.por_cobrar_fmt)}</b></div>
      ${h.saldo_favor > 0 ? `<div class="card-sub" style="color:#4ADE80">
        Saldos a favor de clientes: <b>${esc(h.saldo_favor_fmt)}</b></div>` : ""}
    </div>
    <button class="btn btn-secundario" id="hg-pdf" style="margin:4px 0 10px">📥 Descargar en PDF</button>
    <div class="card"><div class="card-titulo">Por cliente</div>${filas}</div>`;

  document.querySelectorAll("#cobros-periodos .periodo-chip").forEach(chip =>
    chip.addEventListener("click", () => {
      periodoHist = chip.dataset.id;
      vistaHistorialGlobal(titulo);
    }));

  document.getElementById("hg-pdf").addEventListener("click", async (e) => {
    e.target.disabled = true;
    // El PDF sale con el MISMO periodo que se esta viendo.
    try {
      await descargarArchivo(rutaRol("historial_cobros.pdf") + "?periodo=" + periodoHist,
                             `historial_cobros_${periodoHist}.pdf`);
    } catch (err) { mostrarError(err.message); }
    e.target.disabled = false;
  });
}

const RENDER = {
  resumen: vistaResumen, historial: vistaHistorial, carreras: vistaCarreras, cierres: vistaCierres,
  cajeros: vistaCajeros, cuenta: vistaCuenta,
  soporte: vistaSoporte, mislocales: vistaMisLocales,
  sa_resumen: vistaSAResumen, sa_cobranza: vistaSACobranza,
  sa_clientes: vistaSAClientes, sa_vendedores: vistaSAVendedores, sa_salud: vistaSASalud,
  sa_notificaciones: vistaSANotificaciones, sa_cuenta: vistaSACuenta, sa_pagos: vistaSAPagos,
  admin_resumen: vistaAdminResumen, admin_cartera: vistaAdminCartera,
  admin_pagos: vistaAdminPagos, admin_cuenta: vistaAdminCuenta,
  staff_carreras: vistaStaffCarreras,
};

// ── EN VIVO ───────────────────────────────────────────────────────────────
// Danny (31 ago 2026): "los numeros se actualizan en vivo no?... no esperar a que
// uno tenga que cerrar y abrir de nuevo".
//
// El telefono NO tenia NADA: cada pantalla cargaba una sola vez, al entrar. Si
// estabas mirando el resumen y entraba un ticket, las cifras se quedaban como
// estaban hasta que cambiaras de pestaña y volvieras.
//
// Solo se repintan las vistas de MIRAR. Las que tienen formularios (cuenta,
// notificaciones, la configuracion) quedan fuera: repintarlas mientras alguien
// escribe le borra lo escrito.
const VISTAS_EN_VIVO = new Set([
  "resumen", "historial", "carreras", "cierres", "cajeros", "mislocales",
  "sa_resumen", "sa_cobranza", "sa_clientes", "sa_salud", "sa_pagos",
  "admin_resumen", "admin_cartera", "admin_pagos", "staff_carreras",
]);

async function refrescoEnVivo() {
  try {
    // Con la app en segundo plano no se pide nada: es un telefono, y esto correria
    // con la pantalla apagada gastando bateria y datos para nada.
    if (document.visibilityState !== "visible") return;
    if (!SESION || !VISTA_ACTUAL || !VISTAS_EN_VIVO.has(VISTA_ACTUAL)) return;
    // Si hay una ficha o un formulario abierto encima, no se toca: estas en medio
    // de algo. El hueco de formularios es el mismo que vigila vigilarHueco().
    const hueco = document.getElementById("cli-form-slot");
    if (hueco && hueco.innerHTML.trim()) return;
    // NI SI SE ENTRO A UNA FICHA. Antes se repintaba la seccion igual: el
    // Superadmin abria un cliente y a los 15 s volvia solo a la lista, y el
    // toque que iba a "Habilitar" caia en otra cosa. Lo mismo con un local del
    // Dueño, o con un ticket abierto en el Historial. Encontrado recorriendo la
    // pagina el 27 oct 2026.
    if (GEN_VISTA !== GEN_PINTADA) return;
    if (document.querySelector("#contenido [data-ficha]")) return;
    // activeElement, NO ":focus". El selector :focus solo casa si la VENTANA
    // ademas tiene el foco; se probo y con la ventana en segundo plano daba false
    // teniendo el cursor dentro del campo, o sea que habria repintado encima de
    // alguien escribiendo. activeElement dice quien tiene el cursor y punto.
    const act = document.activeElement;
    if (act && /^(INPUT|TEXTAREA|SELECT)$/.test(act.tagName)) return;
    // SIN PARPADEO. Cada seccion se pinta desde cero (pone «Cargando…», pide los
    // datos y dibuja), y eso cada 15 s se veia como un parpadeo: poco
    // profesional (Danny, 27 oct 2026). Mientras se arma la nueva, encima queda
    // una FOTO de lo que ya se estaba viendo; al terminar se quita y aparece
    // todo de una vez. El scroll se conserva (el que se mueve es #contenido,
    // no la ventana).
    const cont = document.getElementById("contenido");
    const y = window.scrollY, yc = cont ? cont.scrollTop : 0;
    let foto = null;
    if (cont) {
      const r = cont.getBoundingClientRect();
      foto = cont.cloneNode(true);
      foto.removeAttribute("id");
      foto.setAttribute("aria-hidden", "true");
      // EL MISMO RELLENO. Sin el id la foto perdia el padding de #contenido (12
      // px) y todo saltaba un poco a cada vuelta: era el parpadeo que seguia
      // viendo Danny (27 oct 2026). Va al lado de #contenido, no al final del
      // body, para que herede lo mismo que el.
      const cs = getComputedStyle(cont);
      Object.assign(foto.style, {
        position: "fixed", left: r.left + "px", top: r.top + "px",
        width: r.width + "px", height: r.height + "px", overflow: "hidden",
        zIndex: "40", pointerEvents: "none", margin: "0",
        padding: cs.padding, boxSizing: cs.boxSizing,
        background: getComputedStyle(document.body).backgroundColor,
      });
      cont.parentNode.insertBefore(foto, cont.nextSibling);
      foto.scrollTop = yc;
    }
    try {
      await RENDER[VISTA_ACTUAL]();
      GEN_PINTADA = GEN_VISTA;
      window.scrollTo(0, y);
      if (cont) cont.scrollTop = yc;
    } finally {
      if (foto) foto.remove();
    }
  } catch (err) {
    // Un fallo de red no puede tumbar el ciclo ni pintar un error encima de algo
    // que se esta viendo bien: se ignora y se reintenta en la proxima vuelta.
  }
}
setInterval(refrescoEnVivo, 15000);

// ── Arranque ──────────────────────────────────────────────────────────────
if (SESION) entrarApp();

// ── El cartel de "esto es la version de telefono" ───────────────────────────
// Se dibuja solo en un computador (lo decide el CSS: raton + pantalla ancha).
// Aca solo se rellena el boton de descarga con lo que el servidor tenga
// publicado. No hay salida a la version de telefono: en un computador se usa el
// programa instalado.
//
// EL BOTON NO MIENTE: si no hay ninguna version publicada lo dice en vez de
// ofrecer un enlace que daria error. Hoy -23 oct 2026- no hay ninguna.
(function carteldeEscritorio() {
  const caja = document.getElementById("pantalla-escritorio");
  if (!caja) return;
  // Si el CSS no lo esta mostrando, estamos en un telefono: no se pide nada.
  if (getComputedStyle(caja).display === "none") return;

  // Los dos botones (Colombia y Venezuela) bajan el MISMO instalador.
  const botones = Array.from(document.querySelectorAll(".esc-descargar"));
  const boton  = {
    set href(h) { botones.forEach(b => b.href = h); },
    removeAttribute(a) { botones.forEach(b => b.removeAttribute(a)); },
    classList: { add(c) { botones.forEach(b => b.classList.add(c)); } },
  };
  const estado = document.getElementById("esc-estado");

  // EN UN COMPUTADOR, SOLO LA DESCARGA. Danny (27 oct 2026): "vamos a dejar la
  // pagina solo para la version de telefono y en el escritorio es solo para
  // descargar el software". En el computador se trabaja con el programa
  // instalado. Se borra lo que guardaba la salida vieja ("Seguir en el navegador").
  try { localStorage.removeItem("st_ver_igual"); } catch (e) {}

  fetch("/api/version")
    .then(r => r.json())
    .then(v => {
      if (v && v.version && v.archivo) {
        // EL INSTALADOR si esta; si no, el paquete de siempre.
        boton.href = v.instalador_url || ("/api/descargar/" + encodeURIComponent(v.archivo));
        const peso = v.instalador_url ? v.instalador_bytes : v.bytes;
        const mb = peso ? (peso / 1048576).toFixed(0) + " MB · " : "";
        // Sin numero de version: al cliente no le dice nada (Danny, 26 oct 2026).
        estado.textContent = mb.replace(/ · $/, "");
      } else {
        boton.removeAttribute("href");
        boton.classList.add("btn-secundario");
        estado.textContent = "Todavía no está disponible para descargar.";
      }
    })
    .catch(() => {
      boton.removeAttribute("href");
      estado.textContent = "No se pudo consultar la descarga.";
    });
})();
