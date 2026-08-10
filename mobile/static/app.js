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

// ── Utilidades ────────────────────────────────────────────────────────────
async function api(path, opts = {}) {
  const headers = opts.headers || {};
  if (SESION) headers["Authorization"] = "Bearer " + SESION.token;
  const r = await fetch(API + path, { ...opts, headers });
  if (r.status === 401) {
    cerrarSesion();
    throw new Error("Sesión vencida");
  }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    // Un 404 aquí casi nunca es "no hay datos": es que el servidor está corriendo
    // una versión anterior y no conoce esta ruta todavía. Decir "Not Found" no le
    // sirve a nadie — se explica qué pasó y qué hacer.
    if (r.status === 404 && !data.detail) {
      throw new Error("Esta sección no existe en el servidor que está corriendo. "
        + "Cierra la ventana negra del servidor y vuelve a abrirla (SERVIDOR_MOVIL.bat).");
    }
    throw new Error(data.detail || `No se pudo cargar (error ${r.status})`);
  }
  return data;
}

// Botón de "Cierre en PDF" — el mismo documento que saca la computadora. Lo
// tienen el Dueño, el Admin y el Superadmin; el Vendedor no (el servidor
// tampoco se lo permite).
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
                        etiquetaClave = "Tu contraseña" }) {
  const ov = document.getElementById("modal-overlay");
  const campoClave = document.getElementById("modal-campo-clave");
  const inClave = document.getElementById("modal-clave");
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
  btnOk.textContent = textoOk;
  btnOk.className = "btn" + (claseOk ? " " + claseOk : "");
  ov.classList.remove("oculto");
  if (pedirClave) setTimeout(() => inClave.focus(), 50);

  return new Promise((resolve) => {
    function cerrar(resultado) {
      ov.classList.add("oculto");
      btnOk.removeEventListener("click", onOk);
      btnCancel.removeEventListener("click", onCancel);
      inClave.removeEventListener("keydown", onKey);
      resolve(resultado);
    }
    function onOk() {
      if (pedirClave && !inClave.value) { err.textContent = "Ingrese su contraseña."; return; }
      cerrar({ ok: true, clave: inClave.value });
    }
    function onCancel() { cerrar({ ok: false }); }
    function onKey(e) { if (e.key === "Enter") onOk(); }
    btnOk.addEventListener("click", onOk);
    btnCancel.addEventListener("click", onCancel);
    inClave.addEventListener("keydown", onKey);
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

function chipsPeriodoHtml(vista) {
  const sel = PERIODO_ELEGIDO[vista] || "hoy";
  return `<div class="periodo-chips" data-panel="${vista}">
    ${PERIODOS_PANEL.map(p =>
      `<div class="periodo-chip${p.id === sel ? " activo" : ""}" data-id="${p.id}">${p.nombre}</div>`
    ).join("")}</div>`;
}

function activarChipsPeriodo(vista, alCambiar) {
  document.querySelectorAll(`[data-panel="${vista}"] .periodo-chip`).forEach(chip =>
    chip.addEventListener("click", () => {
      PERIODO_ELEGIDO[vista] = chip.dataset.id;
      alCambiar(chip.dataset.id);
    }));
}

function periodoDe(vista) {
  return PERIODO_ELEGIDO[vista] || "hoy";
}

const TABS = {
  "dueño": [
    { id: "resumen", icono: "📊", nombre: "Resumen" },
    { id: "historial", icono: "📋", nombre: "Historial" },
    { id: "carreras", icono: "🏁", nombre: "Carreras" },
    { id: "cierres", icono: "💵", nombre: "Cierres" },
    { id: "cajeros", icono: "👥", nombre: "Cajeros" },
    { id: "hipodromos", icono: "🏇", nombre: "Hipódromos" },
    { id: "config", icono: "⚙️", nombre: "Ajustes" },
    { id: "soporte", icono: "💬", nombre: "Soporte" },
    { id: "cuenta", icono: "👤", nombre: "Mi cuenta" },
  ],
  "superadmin": [
    { id: "sa_resumen", icono: "📊", nombre: "Resumen" },
    { id: "sa_clientes", icono: "🏢", nombre: "Clientes" },
    { id: "sa_cobranza", icono: "🧾", nombre: "Cobranza" },
    { id: "sa_vendedores", icono: "🤝", nombre: "Equipo" },
    { id: "sa_pagos", icono: "💵", nombre: "Pagos" },
    { id: "sa_notificaciones", icono: "🔔", nombre: "Avisos" },
    { id: "sa_soporte", icono: "💬", nombre: "Soporte" },
    { id: "sa_salud", icono: "📡", nombre: "Salud" },
    { id: "sa_cuenta", icono: "👤", nombre: "Mi cuenta" },
  ],
  "vendedor": [
    { id: "vend_resumen", icono: "📊", nombre: "Resumen" },
    { id: "vend_clientes", icono: "🏢", nombre: "Mis clientes" },
    { id: "vend_agregar", icono: "➕", nombre: "Agregar" },
    { id: "vend_pagos", icono: "💵", nombre: "Pagos" },
    { id: "vend_cuenta", icono: "👤", nombre: "Mi cuenta" },
  ],
  "admin": [
    { id: "admin_resumen", icono: "📊", nombre: "Resumen" },
    { id: "admin_cartera", icono: "🏢", nombre: "Mi cartera" },
    { id: "sa_cobranza", icono: "🧾", nombre: "Cobranza" },
    { id: "sa_vendedores", icono: "🤝", nombre: "Equipo" },
    { id: "admin_pagos", icono: "💰", nombre: "Pagos" },
    { id: "sa_notificaciones", icono: "🔔", nombre: "Avisos" },
    { id: "sa_soporte", icono: "💬", nombre: "Soporte" },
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
}

function marcarTabActiva(vista) {
  document.querySelectorAll(".tab").forEach(b => {
    b.classList.toggle("activo", b.dataset.vista === vista);
  });
}

async function irA(vista) {
  if (!vista) return;
  VISTA_ACTUAL = vista;
  marcarTabActiva(vista);
  const cont = document.getElementById("contenido");
  cont.innerHTML = '<div class="cargando">Cargando…</div>';
  try {
    await RENDER[vista]();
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
function abrirDetalle({ titulo, sub, html, volverA }) {
  const destino = volverA || VISTA_ACTUAL;
  setTitulo(titulo, sub);
  const cont = document.getElementById("contenido");
  cont.innerHTML = `
    <button class="btn btn-secundario" id="det-volver">← Volver</button>
    <div id="det-cuerpo" style="margin-top:10px">${html}</div>`;
  cont.scrollTop = 0;
  window.scrollTo({ top: 0 });
  document.getElementById("det-volver").addEventListener("click", () => irA(destino));
  return document.getElementById("det-cuerpo");
}


function setTitulo(t, sub) {
  document.getElementById("titulo-vista").textContent = t;
  document.getElementById("sub-vista").textContent = sub || "";
}

// Colores por estado (pedido de Danny): verde = plata a favor (el cliente
// perdió), rojo = plata que debemos (ganó y falta pagarle), negro/neutro =
// todavía no se sabe (carrera sin correr). Mismo criterio que el escritorio.
function chipEstado(estado) {
  const map = {
    "Abierto": "negro", "Pendiente": "rojo", "Perdedor": "verde",
    "Cobrado": "azul", "Reembolso": "naranja", "Suspendida": "ambar",
    "Vencido": "gris", "Anulado": "gris",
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
async function vistaResumen() {
  setTitulo("Resumen general", SESION.nombre_negocio || "");
  const locales = await api("/api/dueno/locales");
  let localSel = "";
  async function cargar() {
    const r = await api("/api/dueno/resumen" + (localSel ? `?local_id=${localSel}` : ""));
    renderResumen(r, locales, localSel);
    const sel = document.getElementById("resumen-local");
    if (sel) sel.addEventListener("change", () => { localSel = sel.value; cargar(); });
  }
  await cargar();
}

function renderResumen(r, locales, localSel) {
  document.getElementById("contenido").innerHTML = `
    ${htmlSelectorLocal("resumen-local", locales, localSel)}
    <div class="kpi-grid">
      <div class="card">
        <div class="card-titulo">Apostado hoy</div>
        <div class="card-valor">${r.apostado_hoy_fmt}</div>
      </div>
      <div class="card">
        <div class="card-titulo">Pagado hoy</div>
        <div class="card-valor" style="color:#4ADE80">${r.pagado_hoy_fmt}</div>
      </div>
      <div class="card">
        <div class="card-titulo">Utilidad hoy</div>
        <div class="card-valor" style="color:${r.utilidad_hoy >= 0 ? '#4ADE80' : '#FCA5A5'}">${r.utilidad_hoy_fmt}</div>
      </div>
      <div class="card">
        <div class="card-titulo">Tu deuda</div>
        <div class="card-valor" style="color:#FBBF24">${r.deuda_fmt}</div>
      </div>
    </div>
    <div class="card">
      <div class="card-titulo">Tickets hoy</div>
      <div class="card-sub">${r.emitidos_hoy} emitidos · ${r.anulados_hoy} anulados
        · ${r.vencidos_hoy} vencidos · ${r.reembolso_hoy} reembolsados</div>
      ${r.reembolso_hoy ? `<div class="card-sub">Monto reembolsado: ${r.reembolso_hoy_fmt}</div>` : ""}
    </div>
  `;
}

async function vistaHistorial() {
  setTitulo("Historial de tickets");
  const cont = document.getElementById("contenido");
  cont.innerHTML = `<div class="cargando">Cargando…</div>`;
  const [filtros, locales] = await Promise.all([
    api("/api/dueno/historial_filtros"),
    api("/api/dueno/locales"),
  ]);
  const opt = (v, t) => `<option value="${v}">${t}</option>`;
  cont.innerHTML = `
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
      ${locales.length ? `<select id="hist-local">
        <option value="">Local: Todos</option>
        ${locales.map(l => opt(l.id, l.nombre)).join("")}
      </select>` : ""}
      <input type="date" id="hist-dia" title="Desde (o un día exacto)">
      <input type="date" id="hist-hasta" title="Hasta — déjalo vacío para ver un solo día">
    </div>
    <div id="hist-lista"><div class="cargando">Cargando…</div></div>
  `;
  // Arranca en HOY: lo primero que se quiere ver al abrir el historial es el día
  // que está corriendo, no todos los tickets de la historia del negocio.
  let periodo = "hoy";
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
    if (localSel && localSel.value) params.set("local_id", localSel.value);
    if (desde) params.set("desde", desde);
    if (hasta) params.set("hasta", hasta);
    if (buscar) params.set("buscar", buscar);
    pintarChips();
    const tickets = await api("/api/dueno/historial?" + params.toString());
    const lista = document.getElementById("hist-lista");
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
  ["hist-estado", "hist-tipo", "hist-hipodromo", "hist-cajero", "hist-local"]
    .forEach(id => document.getElementById(id)?.addEventListener("change", cargar));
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
    <div class="card-sub">Cajero: ${t.cajero} · ${t.fecha}</div>
    <div class="card-sub">Apostado: ${t.monto_fmt}${t.premio ? " · Premio: " + t.premio_fmt : ""}</div>
    <div style="margin-top:6px">${chipEstado(t.estado)}</div>
    <div class="acciones-ticket">
      ${(!t.anulado && !t.cobrado) ? '<button class="btn btn-verde" id="accion-cobrar">💵 Cobrar ticket</button>' : ""}
      ${(!t.anulado && !t.cobrado) ? '<button class="btn btn-ambar" id="accion-anular">🚫 Anular ticket</button>' : ""}
      ${(!t.cobrado) ? '<button class="btn btn-rojo" id="accion-eliminar">🗑 Solicitar eliminación</button>' : ""}
      <button class="btn btn-secundario" id="accion-cerrar">Cerrar</button>
    </div>
  `;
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

async function vistaCierres() {
  setTitulo("Cierres por caja");
  const cont = document.getElementById("contenido");
  const locales = await api("/api/dueno/locales");
  cont.innerHTML = `
    ${htmlSelectorLocal("cierre-local", locales, "")}
    <div class="periodo-chips" id="cierre-periodos">
      ${PERIODOS_CIERRE.map(p => `<div class="periodo-chip" data-id="${p.id}">${p.nombre}</div>`).join("")}
    </div>
    <div id="cierre-lista"><div class="cargando">Cargando…</div></div>
    <div id="cierre-notas"></div>
    <button class="btn btn-secundario" id="cierre-pdf" style="margin-top:10px;">📥 Descargar cierre (PDF)</button>
  `;
  let periodoActivo = "semana";
  let localSel = "";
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
        </div>
      `).join("");
    }
    const notasEl = document.getElementById("cierre-notas");
    notasEl.innerHTML = notas.length ? `
      <div class="card" style="margin-top:10px;">
        <div class="card-titulo">📝 Notas</div>
        ${notas.map(n => `<div class="card-sub">${n.fecha} — ${n.texto}</div>`).join("")}
      </div>` : "";
  }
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
async function vistaCarreras() {
  setTitulo("Cerrar carrera", "Solo para casos que la fuente automática no cerró");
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
    <div class="buscador"><input type="text" id="carreras-buscar" placeholder="Buscar hipódromo o número de carrera…"></div>
    <div id="carreras-lista"><div class="cargando">Cargando…</div></div>
  `;
  const selLocal = document.getElementById("carreras-local");
  if (selLocal) selLocal.addEventListener("change", () => { localSel = selLocal.value; cargar(); });
  let hipsCache = [];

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
    }
    if (!hips.length) {
      lista.innerHTML = q
        ? '<div class="vacio">Sin carreras que coincidan con la búsqueda.</div>'
        : '<div class="vacio">✓ No hay carreras abiertas en este momento — ya cerraron todas o falta que empiece el día.</div>';
      return;
    }
    lista.innerHTML = hips.map(h => `
      <div class="hip-card">
        <div class="hip-card-head"><div class="hip-card-nombre">${h.nombre}</div></div>
        ${h.carreras.map(c => `
          <div class="carrera-fila">
            <div class="carrera-fila-info">Carrera ${c.numero}${c.hora ? " · " + c.hora : ""}</div>
            <div class="carrera-fila-botones">
              <button class="btn-mini ambar" data-accion="suspender" data-hip="${h.codigo}" data-nombre="${h.nombre}"
                      data-num="${c.numero}" data-dbid="${c.db_id}">Suspender</button>
              <button class="btn-mini rojo" data-accion="cerrar" data-hip="${h.codigo}" data-nombre="${h.nombre}"
                      data-num="${c.numero}" data-dbid="${c.db_id}">Cerrar</button>
            </div>
          </div>
        `).join("")}
      </div>
    `).join("");
    lista.querySelectorAll("button[data-accion]").forEach(btn => {
      btn.addEventListener("click", () => accionarCarrera(btn.dataset, localSel, cargar));
    });
  }

  async function cargar() {
    document.getElementById("carreras-lista").innerHTML = '<div class="cargando">Cargando…</div>';
    hipsCache = await api("/api/dueno/carreras_cerrables" + (localSel ? `?local_id=${localSel}` : ""));
    pintar();
  }
  document.getElementById("carreras-buscar").addEventListener("input", pintar);
  await cargar();
}

async function accionarCarrera(ds, localSel, alTerminar) {
  const esCierre = ds.accion === "cerrar";
  const donde = localSel ? "el local seleccionado" : "TODOS los locales";
  const r = await mostrarModal({
    titulo: esCierre ? "Cerrar carrera" : "Suspender carrera",
    texto: esCierre
      ? `¿Cerrar la carrera #${ds.num} de ${ds.nombre}?\nDejará de aceptar apuestas en ${donde}.`
      : `¿Marcar SUSPENDIDA la carrera #${ds.num} de ${ds.nombre}?\nSe DEVUELVE el dinero (reembolso) de los tickets en ${donde}.`,
    pedirClave: true,
    textoOk: esCierre ? "Cerrar" : "Suspender",
    claseOk: esCierre ? "btn-rojo" : "btn-ambar",
    etiquetaClave: "Tu contraseña de dueño",
  });
  if (!r.ok) return;
  try {
    const resp = await api(esCierre ? "/api/dueno/cerrar_carrera" : "/api/dueno/suspender_carrera", {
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

async function vistaCajeros() {
  setTitulo("Cajeros");
  const cont = document.getElementById("contenido");
  const locales = await api("/api/dueno/locales");
  cont.innerHTML = `
    <button class="btn btn-verde" id="caj-nuevo">➕ Nuevo cajero</button>
    <div style="margin-top:10px">${htmlSelectorLocal("cajeros-local", locales, "")}</div>
    <div id="cajeros-lista"><div class="cargando">Cargando…</div></div>`;
  let localSel = "";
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
  document.getElementById("cajeros-local")?.addEventListener("change", (e) => { localSel = e.target.value; cargar(); });
  document.getElementById("caj-nuevo").addEventListener("click", () => abrirFormNuevoCajero(locales, cargar));
  await cargar();
}

function abrirFormNuevoCajero(locales, alTerminar) {
  const cont = document.getElementById("contenido");
  const card = document.createElement("div");
  card.className = "card";
  card.innerHTML = `
    <div class="card-titulo">Nuevo cajero</div>
    ${campoHtml("nc-nombre", "Nombre del cajero")}
    ${campoHtml("nc-usuario", "Usuario de acceso (opcional)")}
    ${campoHtml("nc-password", "Contraseña", "", "password")}
    ${locales.length ? `<div class="campo"><label>Local</label>
      <select id="nc-local" style="width:100%;background:var(--panel);color:var(--texto);border:1px solid var(--borde);border-radius:10px;padding:12px;">
        ${locales.map(l => `<option value="${l.id}">${l.nombre}</option>`).join("")}
      </select></div>` : ""}
    <div class="card-sub">Si deja el usuario vacío se genera uno solo. El número de caja lo asigna el sistema.</div>
    <div class="acciones-ticket">
      <button class="btn btn-verde" id="nc-crear">Crear cajero</button>
      <button class="btn btn-secundario" id="nc-cancelar">Cancelar</button>
    </div>`;
  cont.prepend(card);
  card.scrollIntoView({ behavior: "smooth", block: "start" });
  document.getElementById("nc-cancelar").addEventListener("click", () => card.remove());
  document.getElementById("nc-crear").addEventListener("click", async () => {
    const v = (id) => document.getElementById(id)?.value.trim() ?? "";
    if (!v("nc-nombre")) { mostrarError("Escriba un nombre para el cajero."); return; }
    if (v("nc-password").length < 4) { mostrarError("La contraseña debe tener al menos 4 caracteres."); return; }
    try {
      const r = await api("/api/dueno/cajeros", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          nombre: v("nc-nombre"), password: v("nc-password"),
          usuario_login: v("nc-usuario"),
          local_id: document.getElementById("nc-local") ? Number(document.getElementById("nc-local").value) : null,
        }),
      });
      alert(`Cajero ${r.login} creado.`);
      card.remove(); if (alTerminar) alTerminar();
    } catch (err) { mostrarError(err.message); }
  });
}

function abrirDetalleCajero(c, alTerminar) {
  const cont = document.getElementById("contenido");
  const card = document.createElement("div");
  card.className = "card";
  card.innerHTML = `
    <div class="card-titulo">${c.nombre}</div>
    <div class="card-sub">${c.login} · ID ${String(c.caja_num).padStart(4, "0")}</div>
    <div style="margin:6px 0">${c.activo ? '<span class="chip chip-verde">ACTIVO</span>' : '<span class="chip chip-gris">INACTIVO</span>'}</div>
    <div class="acciones-ticket">
      <button class="btn ${c.activo ? 'btn-ambar' : 'btn-verde'}" id="cj-toggle">${c.activo ? '🚫 Desactivar' : '✓ Activar'}</button>
      <button class="btn" id="cj-editar">✏️ Editar datos</button>
      <button class="btn" id="cj-clave">🔑 Cambiar su contraseña</button>
      <button class="btn btn-rojo" id="cj-eliminar">🗑 Eliminar cajero</button>
      <button class="btn btn-secundario" id="cj-cerrar">Cerrar</button>
    </div>
    <div id="cj-form-slot"></div>`;
  cont.prepend(card);
  card.scrollIntoView({ behavior: "smooth", block: "start" });
  const cerrarYRecargar = () => { card.remove(); if (alTerminar) alTerminar(); };
  document.getElementById("cj-cerrar").addEventListener("click", () => card.remove());

  document.getElementById("cj-toggle").addEventListener("click", async () => {
    try {
      await api(`/api/dueno/cajeros/${encodeURIComponent(c.login)}`, {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ activo: !c.activo }),
      });
      cerrarYRecargar();
    } catch (err) { mostrarError(err.message); }
  });

  document.getElementById("cj-editar").addEventListener("click", () => {
    document.getElementById("cj-form-slot").innerHTML = `
      ${campoHtml("cj-nombre", "Nombre", c.nombre)}
      ${campoHtml("cj-usuario", "Usuario de acceso", c.usuario_login)}
      <button class="btn btn-verde" id="cj-guardar" style="margin-top:6px">Guardar cambios</button>`;
    document.getElementById("cj-guardar").addEventListener("click", async () => {
      const v = (id) => document.getElementById(id).value.trim();
      if (!v("cj-nombre")) { mostrarError("El nombre no puede quedar vacío."); return; }
      try {
        await api(`/api/dueno/cajeros/${encodeURIComponent(c.login)}`, {
          method: "PUT", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ nombre: v("cj-nombre"), usuario_login: v("cj-usuario") }),
        });
        alert("Cajero actualizado.");
        cerrarYRecargar();
      } catch (err) { mostrarError(err.message); }
    });
  });

  // La clave del cajero la cambia el DUEÑO confirmando con la SUYA (él es la
  // autoridad sobre sus cajas). La nueva se escribe dos veces, como en todo el programa.
  document.getElementById("cj-clave").addEventListener("click", () => {
    document.getElementById("cj-form-slot").innerHTML = `
      ${campoHtml("cjc-actual", "TU contraseña de dueño", "", "password")}
      ${campoHtml("cjc-nueva", "Nueva contraseña del cajero", "", "password")}
      ${campoHtml("cjc-repetir", "Repetir la nueva", "", "password")}
      <button class="btn btn-verde" id="cjc-guardar" style="margin-top:6px">Cambiar contraseña</button>`;
    document.getElementById("cjc-guardar").addEventListener("click", async () => {
      const datos = leerClaveForm("cjc");
      if (!datos) return;
      try {
        await api(`/api/dueno/cajeros/${encodeURIComponent(c.login)}/clave`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify(datos),
        });
        alert(`Contraseña de ${c.nombre} actualizada.`);
        card.remove();
      } catch (err) { mostrarError(err.message); }
    });
  });

  document.getElementById("cj-eliminar").addEventListener("click", async () => {
    const r = await mostrarModal({
      titulo: "Eliminar cajero",
      texto: `¿Eliminar a ${c.nombre} (${c.login}) para siempre?\n\nLos tickets que ya emitió quedan en el historial. Si solo desea cerrarle el acceso temporalmente, use «Desactivar».`,
      pedirClave: true,
      etiquetaClave: "Tu contraseña de dueño",
      textoOk: "Eliminar",
      claseOk: "btn-rojo",
    });
    if (!r.ok) return;
    try {
      await api(`/api/dueno/cajeros/${encodeURIComponent(c.login)}/eliminar`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ clave: r.clave }),
      });
      cerrarYRecargar();
    } catch (err) { mostrarError(err.message); }
  });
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
      <div class="card-sub">País: ${c.pais || "—"}</div>
    </div>
    <div class="card">
      <div class="card-titulo">Comisión</div>
      <div class="card-sub">${pct(c.porcentaje)}% · Deuda actual: ${c.deuda_fmt}</div>
    </div>
    ${formClaveHtml("dc")}
    ${tarjetaTelegramHtml()}
    <div class="card">
      <div class="card-titulo">Mis locales</div>
      <div class="card-sub" style="margin-bottom:8px">Toque un local para corregir sus datos. Para
        tener MÁS locales hay que pedírselos al superadmin.</div>
      <div id="dc-locales"><div class="cargando">Cargando…</div></div>
    </div>
  `;
  activarTarjetaTelegram();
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
  await cargarLocalesDueno();
}

async function cargarLocalesDueno() {
  const slot = document.getElementById("dc-locales");
  if (!slot) return;
  const locales = await api("/api/dueno/locales");
  if (!locales.length) { slot.innerHTML = '<div class="vacio">Sin locales.</div>'; return; }
  slot.innerHTML = locales.map(l => `
    <div class="fila" data-lid="${l.id}" style="cursor:pointer">
      <div class="fila-izq">
        <div class="fila-nombre">🏢 ${l.nombre}</div>
        <div class="fila-detalle">${[l.ciudad, l.encargado && "Encargado: " + l.encargado].filter(Boolean).join(" · ") || "Sin datos de contacto"}</div>
      </div>
      <span class="chip chip-azul">EDITAR</span>
    </div>`).join("");
  slot.querySelectorAll(".fila[data-lid]").forEach(f => {
    const l = locales.find(x => x.id === Number(f.dataset.lid));
    f.addEventListener("click", () => abrirEditarLocalDueno(l));
  });
}

function abrirEditarLocalDueno(l) {
  const cont = document.getElementById("contenido");
  const card = document.createElement("div");
  card.className = "card";
  card.innerHTML = `
    <div class="card-titulo">Editar ${l.nombre}</div>
    ${campoHtml("dl-nombre", "Nombre del local", l.nombre)}
    ${campoHtml("dl-encargado", "Encargado", l.encargado)}
    ${campoHtml("dl-direccion", "Dirección", l.direccion)}
    ${campoHtml("dl-ciudad", "Ciudad", l.ciudad)}
    ${campoHtml("dl-pais", "País", l.pais)}
    ${campoHtml("dl-telefono", "Teléfono", l.telefono)}
    ${campoHtml("dl-email", "Email", l.email)}
    <div class="card-sub">Límite de cajeros: ${l.limite_cajeros || 0} — lo fija el superadmin.</div>
    <div class="acciones-ticket">
      <button class="btn btn-verde" id="dl-guardar">Guardar cambios</button>
      <button class="btn btn-secundario" id="dl-cancelar">Cancelar</button>
    </div>`;
  cont.prepend(card);
  card.scrollIntoView({ behavior: "smooth", block: "start" });
  document.getElementById("dl-cancelar").addEventListener("click", () => card.remove());
  document.getElementById("dl-guardar").addEventListener("click", async () => {
    const v = (id) => document.getElementById(id).value.trim();
    if (!v("dl-nombre")) { mostrarError("El nombre del local no puede quedar vacío."); return; }
    try {
      await api(`/api/dueno/locales/${l.id}`, {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          nombre: v("dl-nombre"), encargado: v("dl-encargado"), direccion: v("dl-direccion"),
          ciudad: v("dl-ciudad"), pais: v("dl-pais"), telefono: v("dl-telefono"), email: v("dl-email"),
        }),
      });
      alert("Local actualizado.");
      card.remove();
      await cargarLocalesDueno();
    } catch (err) { mostrarError(err.message); }
  });
}

// ── Hipódromos permitidos (Dueño) ──────────────────────────────────────────
// Verde = se aceptan apuestas. Si quedan TODOS marcados se guarda "sin restricción",
// igual que en la computadora: así también entran pistas del feed en vivo que no
// están en la tabla local.
async function vistaHipodromos() {
  setTitulo("Hipódromos permitidos", "Verde = se aceptan apuestas");
  const cont = document.getElementById("contenido");
  cont.innerHTML = '<div class="cargando">Cargando…</div>';
  const r = await api("/api/dueno/hipodromos");
  const paises = [...new Set(r.hipodromos.map(h => h.pais))].sort();
  // Marcado en memoria: así el buscador y el filtro por país pueden ocultar filas
  // sin perder lo que ya se había tildado. Antes el estado vivía solo en los
  // checkboxes del DOM, y al repintar la lista se perdía.
  const marcados = new Set(r.hipodromos.filter(h => h.activo).map(h => h.codigo));

  cont.innerHTML = `
    <div class="card">
      <div class="card-sub" id="hip-estado"></div>
      <div style="display:flex; gap:8px; margin-top:8px">
        <button class="btn" id="hip-todos" style="flex:1">✔ Todos</button>
        <button class="btn" id="hip-ninguno" style="flex:1">✕ Ninguno</button>
      </div>
    </div>
    <div class="buscador"><input type="text" id="hip-buscar" placeholder="Buscar hipódromo…"></div>
    <div class="filtros">
      <select id="hip-pais">
        <option value="">País: todos</option>
        ${paises.map(p => `<option value="${p}">${p}</option>`).join("")}
      </select>
    </div>
    <div id="hip-lista"></div>
    <button class="btn btn-verde" id="hip-guardar">💾 Guardar hipódromos</button>`;

  const total = r.hipodromos.length;

  function pintarEstado() {
    const n = marcados.size;
    // Los botones muestran el estado ACTUAL, no solo disparan la acción: verde
    // cuando están todos, rojo cuando no hay ninguno.
    const bTodos = document.getElementById("hip-todos");
    const bNinguno = document.getElementById("hip-ninguno");
    bTodos.className = "btn" + (n === total ? " btn-verde" : " btn-gris");
    bNinguno.className = "btn" + (n === 0 ? " btn-rojo" : " btn-gris");
    document.getElementById("hip-estado").innerHTML =
      n === total ? "Sin restricción: se aceptan <b>todas</b> las pistas."
      : n === 0 ? "⚠ No hay ninguna pista permitida: los cajeros no podrán apostar."
      : `<b>${n}</b> de ${total} pistas permitidas.`;
  }

  function pintarLista() {
    const q = document.getElementById("hip-buscar").value.trim().toLowerCase();
    const pais = document.getElementById("hip-pais").value;
    const visibles = r.hipodromos.filter(h =>
      (!pais || h.pais === pais) &&
      (!q || h.nombre.toLowerCase().includes(q) || h.codigo.toLowerCase().includes(q)));
    const lista = document.getElementById("hip-lista");
    if (!visibles.length) {
      lista.innerHTML = '<div class="vacio">Ningún hipódromo coincide con la búsqueda.</div>';
      return;
    }
    const porPais = {};
    visibles.forEach(h => { (porPais[h.pais] ||= []).push(h); });
    // Cada hipódromo se pinta VERDE si está permitido y GRIS si está desactivado,
    // igual que en la computadora. Se toca la fila entera para prender/apagar: es
    // mucho más fácil de acertar con el dedo que una casilla chiquita.
    lista.innerHTML = Object.entries(porPais).map(([p, hs]) => `
      <div class="card">
        <div class="card-titulo">${p} · ${hs.length}</div>
        ${hs.map(h => `
          <div class="hip-fila ${marcados.has(h.codigo) ? "on" : "off"}" data-cod="${h.codigo}">
            <div class="fila-izq">
              <div class="fila-nombre">${h.nombre}</div>
              <div class="fila-detalle">${h.codigo}</div>
            </div>
            <span class="hip-marca">${marcados.has(h.codigo) ? "✔" : "✕"}</span>
          </div>`).join("")}
      </div>`).join("");
    lista.querySelectorAll(".hip-fila").forEach(fila => {
      fila.addEventListener("click", () => {
        const cod = fila.dataset.cod;
        const activar = !marcados.has(cod);
        activar ? marcados.add(cod) : marcados.delete(cod);
        fila.classList.toggle("on", activar);
        fila.classList.toggle("off", !activar);
        fila.querySelector(".hip-marca").textContent = activar ? "✔" : "✕";
        pintarEstado();
      });
    });
  }

  function repintar() { pintarLista(); pintarEstado(); }

  document.getElementById("hip-todos").addEventListener("click", () => {
    r.hipodromos.forEach(h => marcados.add(h.codigo)); repintar();
  });
  document.getElementById("hip-ninguno").addEventListener("click", () => {
    marcados.clear(); repintar();
  });
  document.getElementById("hip-pais").addEventListener("change", pintarLista);
  let timer;
  document.getElementById("hip-buscar").addEventListener("input", () => {
    clearTimeout(timer); timer = setTimeout(pintarLista, 250);
  });
  document.getElementById("hip-guardar").addEventListener("click", async () => {
    const codigos = [...marcados];
    try {
      await api("/api/dueno/hipodromos", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ codigos }),
      });
      alert(codigos.length && codigos.length < total
        ? `Listo: ${codigos.length} hipódromos permitidos.`
        : "Listo: sin restricción, se aceptan todas las pistas.");
      await vistaHipodromos();
    } catch (err) { mostrarError(err.message); }
  });
  repintar();
}

// ── Configuración del negocio (Dueño) ──────────────────────────────────────
// Un solo botón de guardar para toda la pantalla, igual que en la computadora.
// El nombre de la impresora NO está aquí a propósito: depende de la PC de cada caja.
async function vistaConfig() {
  setTitulo("Ajustes del negocio");
  const cont = document.getElementById("contenido");
  cont.innerHTML = '<div class="cargando">Cargando…</div>';
  const c = await api("/api/dueno/config");
  cont.innerHTML = `
    <div class="card">
      <div class="card-titulo">Incentivo al jugador</div>
      <div class="campo"><label>Tipo</label>
        <select id="cf-inc-tipo" style="width:100%;background:var(--panel);color:var(--texto);border:1px solid var(--borde);border-radius:10px;padding:12px;">
          <option value="fijo" ${c.incentivo_tipo === "fijo" ? "selected" : ""}>Cantidad fija por ticket</option>
          <option value="pct" ${c.incentivo_tipo === "pct" ? "selected" : ""}>Porcentaje (%)</option>
        </select></div>
      ${campoHtml("cf-inc", "Valor", c.incentivo || "", "number")}
      <div class="card-sub">Se suma al premio de cada ticket ganador. 0 = ninguno.</div>
    </div>
    <div class="card">
      <div class="card-titulo">Límites de apuesta por ticket</div>
      ${campoHtml("cf-lim-min", "Mínimo por ticket", c.limite_min || "", "number")}
      ${campoHtml("cf-lim-max", "Máximo por ticket", c.limite_max || "", "number")}
      <div class="card-sub">0 o vacío = sin límite. El cajero no podrá emitir tickets fuera de ese rango.</div>
    </div>
    <div class="card">
      <div class="card-titulo">🐎 Suspensión automática por pocos caballos</div>
      ${campoHtml("cf-mincab", "Suspender si quedan (o menos)", c.min_caballos_suspender || "", "number")}
      <div class="card-sub">Si una carrera abierta queda con esa cantidad de caballos activos o menos,
        se suspende sola en TODOS tus locales y se reembolsan sus tickets. 0 = desactivado.</div>
    </div>
    <div class="card">
      <div class="card-titulo">Ajustes del sistema</div>
      ${campoHtml("cf-horas", "Horas para cobrar un premio", c.horas_cobro, "number")}
      ${campoHtml("cf-offline", "Minutos de cierre sin internet", c.offline_cierre_minutos, "number")}
      <div class="card-sub">El nombre de la impresora se configura en la computadora de cada caja,
        no desde aquí.</div>
    </div>
    <div class="card">
      <div class="card-titulo">🔔 Alertas que desea recibir</div>
      ${c.alertas.map((a, i) => `
        <div style="padding:8px 0; border-bottom:1px solid var(--borde)">
          <label style="display:flex; align-items:center; gap:8px; cursor:pointer">
            <input type="checkbox" class="cf-alerta-on" data-i="${i}" ${a.on ? "checked" : ""}
                   style="width:20px;height:20px;flex-shrink:0">
            <span style="font-size:13px">${a.etiqueta}</span>
          </label>
          <div class="campo" style="margin:6px 0 0">
            <label>${a.umbral_label}</label>
            <input type="number" class="cf-alerta-um" data-i="${i}" data-tipo="${a.tipo}" value="${a.umbral}">
          </div>
        </div>`).join("")}
      <div class="card-sub" style="margin-top:6px">Las alertas te llegan por Telegram.</div>
    </div>
    ${c.topes_puestos ? `<div class="card">
      <div class="card-titulo">📊 Topes de pool</div>
      <div class="card-sub">Tiene <b>${c.topes_puestos}</b> tope(s) puestos y siguen aplicándose.
        Se configuran desde la computadora: son por hipódromo y por carrera, y aquí quedaban
        demasiado enredados de usar.</div>
    </div>` : ""}
    <button class="btn btn-verde" id="cf-guardar">💾 GUARDAR TODA LA CONFIGURACIÓN</button>`;

  document.getElementById("cf-guardar").addEventListener("click", async () => {
    const v = (id) => document.getElementById(id).value.trim();
    const alertas = [...document.querySelectorAll(".cf-alerta-um")].map(inp => ({
      tipo: inp.dataset.tipo,
      umbral: Number(inp.value || 0),
      on: document.querySelector(`.cf-alerta-on[data-i="${inp.dataset.i}"]`).checked,
    }));
    try {
      await api("/api/dueno/config", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          incentivo: Number(v("cf-inc") || 0),
          incentivo_tipo: document.getElementById("cf-inc-tipo").value,
          horas_cobro: Number(v("cf-horas") || 24),
          offline_cierre_minutos: Number(v("cf-offline") || 5),
          limite_min: Number(v("cf-lim-min") || 0),
          limite_max: Number(v("cf-lim-max") || 0),
          min_caballos_suspender: Number(v("cf-mincab") || 0),
          alertas,
        }),
      });
      alert("Configuración guardada.");
    } catch (err) { mostrarError(err.message); }
  });
}

// ── Soporte: chat con el equipo ────────────────────────────────────────────
const NOMBRE_SOPORTE = { dueno: "Vos", marce: "Marce (asistente)", soporte: "Equipo StableTrack" };

function htmlChatSoporte(mensajes, deMi) {
  if (!mensajes.length) return '<div class="vacio">Todavía no hay mensajes. Escriba abajo.</div>';
  return mensajes.map(m => {
    const mio = m.de === deMi;
    // Se muestra quién habla en los mensajes ajenos: en el chat del dueño puede
    // contestar Marce (automático) o una persona del equipo, y no es lo mismo.
    const quien = mio ? "" : `<div class="chat-quien">${NOMBRE_SOPORTE[m.de] || m.de}</div>`;
    return `<div class="chat-burbuja ${mio ? "mia" : "suya"}">
      ${quien}
      <div class="chat-texto">${m.texto}</div>
      <div class="chat-fecha">${m.fecha || ""}</div>
    </div>`;
  }).join("");
}

async function vistaSoporte() {
  setTitulo("Soporte");
  const cont = document.getElementById("contenido");
  cont.innerHTML = `
    <div id="sop-estado"></div>
    <div id="sop-chat" class="chat-lista"><div class="cargando">Cargando…</div></div>
    <div class="chat-envio">
      <input id="sop-texto" placeholder="Escriba su mensaje…" autocomplete="off">
      <button class="btn btn-verde" id="sop-enviar" style="width:auto;padding:12px 16px">Enviar</button>
    </div>`;
  async function cargar() {
    const r = await api("/api/dueno/soporte");
    const chat = document.getElementById("sop-chat");
    if (!chat) return;
    setTitulo("Soporte", r.escalado ? "Estás con el equipo" : "Te atiende Marce");
    const estado = document.getElementById("sop-estado");
    // Igual que en la computadora: primero contesta Marce y solo si el dueño lo
    // pide, la conversación pasa a una persona del equipo.
    estado.innerHTML = r.escalado
      ? '<div class="card"><div class="card-sub">👤 Tu conversación está con el equipo. Te responden por aquí.</div></div>'
      : '<button class="btn btn-gris" id="sop-escalar" style="margin-bottom:10px">🙋 Hablar con una persona</button>';
    document.getElementById("sop-escalar")?.addEventListener("click", async () => {
      try {
        await api("/api/dueno/soporte/escalar", { method: "POST" });
        await cargar();
      } catch (err) { mostrarError(err.message); }
    });
    chat.innerHTML = htmlChatSoporte(r.mensajes, "dueno");
    chat.scrollTop = chat.scrollHeight;
  }
  async function enviar() {
    const inp = document.getElementById("sop-texto");
    const texto = inp.value.trim();
    if (!texto) return;
    try {
      await api("/api/dueno/soporte", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ texto }),
      });
      inp.value = "";
      await cargar();
    } catch (err) { mostrarError(err.message); }
  }
  document.getElementById("sop-enviar").addEventListener("click", enviar);
  document.getElementById("sop-texto").addEventListener("keydown", (e) => {
    if (e.key === "Enter") enviar();
  });
  await cargar();
}

async function vistaSASoporte() {
  setTitulo("Soporte", "Mensajes de los dueños");
  const cont = document.getElementById("contenido");
  cont.innerHTML = '<div class="cargando">Cargando…</div>';
  const convs = await api(rutaRol("soporte"));
  if (!convs.length) { cont.innerHTML = '<div class="vacio">Ningún dueño escribió todavía.</div>'; return; }
  cont.innerHTML = convs.map(c => `
    <div class="fila" data-cid="${c.cliente_id}" style="cursor:pointer">
      <div class="fila-izq">
        <div class="fila-nombre">${c.nombre}</div>
        <div class="fila-detalle">${c.total} mensaje(s) · último: ${c.ultimo || "—"}</div>
      </div>
      ${c.no_leidos ? `<span class="chip chip-rojo">${c.no_leidos} SIN LEER</span>` : '<span class="chip chip-gris">AL DÍA</span>'}
    </div>`).join("");
  cont.querySelectorAll(".fila[data-cid]").forEach(f => {
    const c = convs.find(x => x.cliente_id === Number(f.dataset.cid));
    f.addEventListener("click", () => abrirChatSA(c));
  });
}

async function abrirChatSA(c) {
  setTitulo(c.nombre, "Soporte");
  const cont = document.getElementById("contenido");
  cont.innerHTML = `
    <div style="display:flex; gap:8px">
      <button class="btn btn-gris" id="sac-volver" style="flex:1">← Volver</button>
      <button class="btn btn-verde" id="sac-cerrar" style="flex:1">✓ Dar por resuelta</button>
    </div>
    <div class="card-sub" style="margin-top:6px">Al resolverla, el cliente vuelve a ser atendido
      por el asistente automático. Si no, todos sus mensajes seguirán llegando aquí.</div>
    <div id="sac-chat" class="chat-lista" style="margin-top:10px"><div class="cargando">Cargando…</div></div>
    <div class="chat-envio">
      <input id="sac-texto" placeholder="Responder…" autocomplete="off">
      <button class="btn btn-verde" id="sac-enviar" style="width:auto;padding:12px 16px">Enviar</button>
    </div>`;
  async function cargar() {
    const msgs = await api(rutaRol(`soporte/${c.cliente_id}`));
    const chat = document.getElementById("sac-chat");
    if (!chat) return;
    chat.innerHTML = htmlChatSoporte(msgs, "soporte");
    chat.scrollTop = chat.scrollHeight;
  }
  async function enviar() {
    const inp = document.getElementById("sac-texto");
    const texto = inp.value.trim();
    if (!texto) return;
    try {
      await api(rutaRol(`soporte/${c.cliente_id}`), {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ texto }),
      });
      inp.value = "";
      await cargar();
    } catch (err) { mostrarError(err.message); }
  }
  document.getElementById("sac-volver").addEventListener("click", vistaSASoporte);
  document.getElementById("sac-cerrar").addEventListener("click", async () => {
    if (!confirm(`¿Dar por resuelta la conversación con ${c.nombre}?\n\nSe limpia el hilo y el cliente vuelve a ser atendido por el asistente automático.`)) return;
    try {
      await api(`/api/superadmin/soporte/${c.cliente_id}/cerrar`, { method: "POST" });
      await vistaSASoporte();
    } catch (err) { mostrarError(err.message); }
  });
  document.getElementById("sac-enviar").addEventListener("click", enviar);
  document.getElementById("sac-texto").addEventListener("keydown", (e) => {
    if (e.key === "Enter") enviar();
  });
  await cargar();
}

// ── Vistas: SUPERADMIN ───────────────────────────────────────────────────
async function vistaSAResumen() {
  setTitulo("Resumen general", "Superadmin");
  const r = await api(`/api/superadmin/resumen?periodo=${periodoDe("sa_resumen")}`);
  document.getElementById("contenido").innerHTML = `
    ${chipsPeriodoHtml("sa_resumen")}
    <div class="kpi-grid">
      <div class="card"><div class="card-titulo">Clientes</div><div class="card-valor">${r.clientes_activos}/${r.clientes}</div></div>
      <div class="card"><div class="card-titulo">Tickets</div><div class="card-valor">${r.tickets}</div></div>
      <div class="card"><div class="card-titulo">Apostado</div><div class="card-valor" style="font-size:16px">${dato(r.apostado_fmt)}</div></div>
      <div class="card"><div class="card-titulo">Tu comisión</div><div class="card-valor" style="font-size:16px;color:#4ADE80">${r.comision_fmt}</div></div>
    </div>
    <div class="card">
      <div class="card-titulo">⚠ Deuda de clientes</div>
      <div class="card-valor" style="color:${r.deuda_total > 0 ? '#FCA5A5' : 'var(--texto-sec)'}">${r.deuda_total_fmt}</div>
    </div>
    <div class="card">
      <div class="card-titulo">💸 Por pagar (vendedores)</div>
      <div class="card-valor" style="color:${r.deuda_vendedores > 0 ? '#FBBF24' : 'var(--texto-sec)'}">${r.deuda_vendedores_fmt}</div>
    </div>
    ${r.notificaciones_pendientes ? `<div class="card">
      <div class="card-titulo">🔔 Notificaciones</div>
      <div class="card-sub">${r.notificaciones_pendientes} pendiente(s) sin resolver</div>
    </div>` : ""}
    <button class="btn btn-verde" id="sa-pago-cli" style="margin:4px 0 10px">💵 Reportar pago de cliente</button>
    <div id="sa-pago-form"></div>
  `;
  const slot = document.getElementById("sa-pago-form");
  document.getElementById("sa-pago-cli").addEventListener("click", async () => {
    const clientes = (await api("/api/superadmin/clientes")).map(c =>
      ({ id: c.id, nombre: c.nombre_negocio || c.usuario, debe_fmt: c.deuda_fmt }));
    flujoPagoCliente(slot, clientes, (cid) => `/api/superadmin/clientes/${cid}/pago`, vistaSAResumen);
  });

  // Los mismos cinco cortes de tiempo del panel de la computadora.
  activarChipsPeriodo("sa_resumen", () => vistaSAResumen());
}
async function vistaSAClientes() {
  setTitulo("Clientes del sistema");
  const cont = document.getElementById("contenido");
  cont.innerHTML = `<button class="btn btn-verde" id="sa-btn-nuevo-cliente">➕ Nuevo cliente</button>
    <div id="sa-clientes-lista" style="margin-top:10px"><div class="cargando">Cargando…</div></div>`;
  async function cargar() {
    const lista = document.getElementById("sa-clientes-lista");
    lista.innerHTML = '<div class="cargando">Cargando…</div>';
    const clientes = await api("/api/superadmin/clientes");
    if (!clientes.length) { lista.innerHTML = '<div class="vacio">Sin clientes.</div>'; return; }
    // AGRUPADO por la cadena de mando, no una lista de nombres suelta: primero
    // cada Admin con sus vendedores debajo, después los vendedores que cuelgan
    // directo del superadmin, y al final sus clientes propios. Sin esto no había
    // forma de saber de quién era cada cliente.
    const filaCli = (c) => `
      <div class="fila" data-cid="${c.id}" style="cursor:pointer">
        <div class="fila-izq">
          <div class="fila-nombre">🏇 ${c.nombre_negocio || c.usuario}</div>
          <div class="fila-detalle">${pct(c.porcentaje)}% · deuda ${c.deuda_fmt}</div>
        </div>
        ${c.habilitado ? '<span class="chip chip-verde">ACTIVO</span>' : '<span class="chip chip-rojo">INACTIVO</span>'}
      </div>`;

    // Por vendedor dentro de un grupo, y los directos aparte.
    const porVendedor = (lista_) => {
      const vends = {};
      const directos = [];
      lista_.forEach(c => {
        if (c.vendedor_id) (vends[c.vendedor] = vends[c.vendedor] || []).push(c);
        else directos.push(c);
      });
      let h = "";
      Object.keys(vends).sort().forEach(v => {
        h += `<div class="card-sub" style="margin:8px 0 2px 6px">🤝 ${v}
                <span style="opacity:.7">— ${vends[v].length} cliente(s)</span></div>`;
        h += `<div style="border-left:3px solid #1D4ED8;margin-left:6px;padding-left:6px">
                ${vends[v].map(filaCli).join("")}</div>`;
      });
      if (directos.length) {
        h += `<div class="card-sub" style="margin:8px 0 2px 6px">👤 Sin vendedor (directos)</div>`;
        h += directos.map(filaCli).join("");
      }
      return h;
    };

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
        ${porVendedor(admins[nom])}</div>`;
    });
    if (sinAdmin.length) {
      html += `<div class="card">
        <div class="card-titulo">Tuyos (sin Admin de por medio)</div>
        <div class="card-sub">${sinAdmin.length} cliente(s)</div>
        ${porVendedor(sinAdmin)}</div>`;
    }
    lista.innerHTML = html;
    lista.querySelectorAll(".fila[data-cid]").forEach(f => {
      f.addEventListener("click", () => abrirDetalleCliente(Number(f.dataset.cid), cargar));
    });
  }
  document.getElementById("sa-btn-nuevo-cliente").addEventListener("click", () => abrirFormNuevoClienteSA(cargar));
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

function campoMargenHtml(id, margen) {
  // MISMA estructura que campoHtml. La primera versión usaba clases inventadas
  // (campo-lbl, campo-inp) que no existen en la hoja de estilos, y metía el input
  // DENTRO del <label>: en el teléfono el campo quedaba inservible.
  const m = (margen === undefined || margen === null || margen === "") ? "" : margen;
  return `<div class="campo"><label>Tu ganancia (%) por encima de la comisión fija</label>
    <input type="number" step="0.01" min="0" inputmode="decimal" id="${id}" value="${m}" placeholder="0.15"></div>
    <div class="card-sub" id="${id}-calc"></div>`;
}

function activarCampoMargen(id) {
  const inp = document.getElementById(id);
  const out = document.getElementById(id + "-calc");
  if (!inp || !out) return;
  const pintar = () => {
    const margen = Number(inp.value || 0);
    const fijo = Number(PCT_STABLETRACK || 0.45);
    const total = pct(fijo + margen);
    out.innerHTML = `Comisión fija StableTrack <b>${pct(fijo)}%</b>`
      + ` + tu ganancia <b>${pct(margen)}%</b>`
      + ` &rarr; el cliente paga <b>${total}%</b>`;
  };
  inp.addEventListener("input", pintar);
  pintar();
}

function campoHtml(id, label, valor = "", tipo = "text") {
  return `<div class="campo"><label>${label}</label>
    <input type="${tipo}" id="${id}" value="${valor ?? ""}"></div>`;
}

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
function flujoPagoSuperior(slot, montoSugerido, titulo, declararUrl, onDone) {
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
        body: JSON.stringify({ monto, medio_pago: v("fps-medio"), nota: v("fps-nota") }) });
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

function abrirFormNuevoClienteSA(alTerminar) {
  const cont = document.getElementById("contenido");
  const card = document.createElement("div");
  card.className = "card";
  card.innerHTML = `
    <div class="card-titulo">Nuevo cliente</div>
    ${campoHtml("nc-usuario", "Usuario (login)")}
    ${campoHtml("nc-password", "Contraseña")}
    ${campoHtml("nc-nombre_negocio", "Nombre del local")}
    ${campoHtml("nc-nombre", "Nombre")}
    ${campoHtml("nc-apellido", "Apellido")}
    ${campoHtml("nc-pais", "País")}
    ${campoDiaHtml("nc-dia_cobro", -1)}
    ${campoHtml("nc-email", "Email")}
    <div class="acciones-ticket">
      <button class="btn btn-verde" id="nc-crear">Crear cliente</button>
      <button class="btn btn-secundario" id="nc-cancelar">Cancelar</button>
    </div>`;
  cont.prepend(card);
  card.scrollIntoView({ behavior: "smooth", block: "start" });
  document.getElementById("nc-cancelar").addEventListener("click", () => card.remove());
  document.getElementById("nc-crear").addEventListener("click", async () => {
    const v = (id) => document.getElementById(id).value.trim();
    try {
      const resp = await api("/api/superadmin/clientes", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          usuario: v("nc-usuario"), password: v("nc-password"),
          nombre_negocio: v("nc-nombre_negocio"), nombre: v("nc-nombre"), apellido: v("nc-apellido"),
          pais: v("nc-pais"), dia_cobro: Number(v("nc-dia_cobro")),
          num_cajas: 3,   // cajeros por local
          email: v("nc-email"),
        }),
      });
      alert(`Cliente creado. Código de activación:\n\n${resp.codigo}`);
      card.remove();
      if (alTerminar) alTerminar();
    } catch (err) { mostrarError(err.message); }
  });
}

// ── Ficha de un cliente (Superadmin y Admin) ───────────────────────────────
// UNA sola función para los dos roles. Antes había dos casi idénticas
// (abrirDetalleClienteSA y abrirDetalleClienteAdmin) que solo se diferenciaban
// en el prefijo del endpoint; cada arreglo había que hacerlo dos veces y una
// siempre se quedaba atrás. Ahora `rutaRol` elige la rama del servidor y el rol
// decide qué botones se pintan.
//
// Lo que el Admin NO puede hacer, y por eso ni ve el botón: eliminar de forma
// permanente. Todo lo demás (editar, cobrar, habilitar, ver tickets y códigos)
// lo hace igual que el superadmin, sobre los clientes suyos y los de sus
// vendedores. El servidor lo verifica de nuevo, no se confía en la pantalla.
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
      <div class="card-sub">Usuario: ${c.usuario}${c.directo ? " · directo" : ""}</div>
      <div class="card-sub">Nombre: ${[c.nombre, c.apellido].filter(Boolean).join(" ") || "—"}</div>
      <div class="card-sub">País: ${c.pais || "—"}</div>
      <div class="card-sub">Locales: ${c.num_locales ?? "—"}</div>
      <div class="card-sub">Contacto: ${c.contacto || "—"}</div>
      <div class="card-sub">Email: ${c.email || "—"}</div>
      <div class="card-sub">Medios de pago: ${c.medios_pago || "—"}</div>
      <div class="card-sub">Notas: ${c.notas || "—"}</div>
      <div class="card-sub">Cobro: ${c.dia_cobro_txt || (c.dia_cobro >= 0 ? DIAS_SEMANA[c.dia_cobro] : "sin día fijo")}</div>
      <div class="card-sub" style="margin-top:6px">Paga <b>${pct(c.porcentaje)}%</b>
        &nbsp;→&nbsp; StableTrack ${pct(PCT_STABLETRACK)}% (fijo)${
          c.porcentaje > PCT_STABLETRACK
            ? ` · vendedor ${pct(c.porcentaje - PCT_STABLETRACK)}%` : ""}</div>
      <div class="card-sub">Deuda actual: <b>${c.deuda_fmt}</b></div>
      <div style="margin:6px 0">${c.habilitado ? '<span class="chip chip-verde">HABILITADO</span>' : '<span class="chip chip-rojo">INHABILITADO</span>'}</div>
      <div class="acciones-ticket">
        <button class="btn btn-verde" id="cli-editar">✏️ Editar datos</button>
        <button class="btn btn-verde" id="cli-pago">💵 Registrar pago</button>
        <button class="btn" id="cli-tickets">📋 Ver tickets</button>
        <button class="btn" id="cli-cierre">📄 Cierre en PDF</button>
        <button class="btn" id="cli-local">🏪 Agregar local</button>
        <button class="btn" id="cli-codigo">🔑 Códigos por local</button>
        <button class="btn ${c.habilitado ? "btn-ambar" : "btn-verde"}" id="cli-toggle">${c.habilitado ? "🚫 Inhabilitar" : "✓ Habilitar"}</button>
        ${esSuper ? '<button class="btn" id="cli-transferir">🔀 Transferir a otro responsable</button>' : ""}
        ${esSuper ? '<button class="btn btn-rojo" id="cli-eliminar">🗑 Eliminar cliente (permanente)</button>' : ""}
      </div>
      <div id="cli-form-slot"></div></div>`,
  });

  document.getElementById("cli-editar").addEventListener("click", () => {
    document.getElementById("cli-form-slot").innerHTML = `
      <div class="card" style="margin-top:10px">
      <div class="card-titulo">Editar datos</div>
      ${campoHtml("ed-nombre_negocio", "Nombre del negocio", c.nombre_negocio)}
      ${campoHtml("ed-nombre", "Nombre", c.nombre)}
      ${campoHtml("ed-apellido", "Apellido", c.apellido)}
      ${campoHtml("ed-pais", "País", c.pais)}
      ${campoHtml("ed-contacto", "Teléfono / contacto", c.contacto)}
      ${campoHtml("ed-email", "Email", c.email)}
      ${campoDiaHtml("ed-dia_cobro", c.dia_cobro)}
      ${campoHtml("ed-medios_pago", "Medios de pago", c.medios_pago)}
      ${campoHtml("ed-notas", "Notas", c.notas)}
      <button class="btn btn-verde" id="ed-guardar">Guardar cambios</button></div>`;
    document.getElementById("ed-guardar").addEventListener("click", async () => {
      const v = (id) => document.getElementById(id).value.trim();
      try {
        await api(rutaRol(`clientes/${cid}`), {
          method: "PUT", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            nombre_negocio: v("ed-nombre_negocio"), nombre: v("ed-nombre"),
            apellido: v("ed-apellido"), pais: v("ed-pais"),
            contacto: v("ed-contacto"), email: v("ed-email"),
            dia_cobro: Number(v("ed-dia_cobro")),
            medios_pago: v("ed-medios_pago"), notas: v("ed-notas"),
          }),
        });
        alert("Datos actualizados.");
        volver();
      } catch (err) { mostrarError(err.message); }
    });
  });

  document.getElementById("cli-toggle").addEventListener("click", async () => {
    try {
      await api(rutaRol(`clientes/${cid}/habilitado`), {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ habilitado: !c.habilitado }),
      });
      volver();
    } catch (err) { mostrarError(err.message); }
  });

  document.getElementById("cli-pago").addEventListener("click", () => {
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
  document.getElementById("cli-cierre").addEventListener("click", () =>
    pedirCierrePdf(rutaRol(`clientes/${cid}/cierre.pdf`),
                   `cierre_${(c.nombre_negocio || c.usuario).replace(/ /g, "_")}`));

  document.getElementById("cli-local").addEventListener("click", () => {
    document.getElementById("cli-form-slot").innerHTML = `
      <div class="card" style="margin-top:10px">
      <div class="card-titulo">Nuevo local</div>
      <div class="card-sub" style="margin-bottom:8px">Cada local tiene su propio código de activación y su propio límite de cajeros.</div>
      ${campoHtml("nl-nombre", "Nombre del local")}
      ${campoHtml("nl-cajeros", "Cajeros de este local", "3", "number")}
      <button class="btn btn-verde" id="nl-crear">Crear local</button></div>`;
    document.getElementById("nl-crear").addEventListener("click", async () => {
      const nombre = document.getElementById("nl-nombre").value.trim();
      if (!nombre) { mostrarError("El local necesita un nombre."); return; }
      try {
        await api(rutaRol(`clientes/${cid}/local`), {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ nombre, limite_cajeros: Number(document.getElementById("nl-cajeros").value || 3) }),
        });
        alert("Local creado. Ya tiene su código de activación.");
        volver();
      } catch (err) { mostrarError(err.message); }
    });
  });

  document.getElementById("cli-codigo").addEventListener("click", async () => {
    try {
      const locs = await api(rutaRol(`clientes/${cid}/codigos_local`));
      if (!locs.length) { alert("Este cliente no tiene locales todavía."); return; }
      const txt = locs.map(l => `• ${l.local}:  ${l.codigo}   (${l.num_cajeros} cajero/s)`).join("\n");
      alert(`Códigos de activación POR LOCAL\nEntrégaselos al cliente. Cada local tiene el suyo.\n\n${txt}`);
    } catch (err) { mostrarError(err.message); }
  });

  document.getElementById("cli-tickets").addEventListener("click", () =>
    abrirTicketsCliente(cid, c.nombre_negocio || c.usuario));

  // Mover un cliente de responsable: SOLO el superadmin, y el candado de verdad
  // está en el núcleo (no basta con esconder el botón). Se muestra a quién lo
  // lleva hoy para que se vea qué está cambiando.
  const btnTransf = document.getElementById("cli-transferir");
  if (btnTransf) btnTransf.addEventListener("click", async () => {
    const d = await api("/api/superadmin/destinos");
    const opV = d.vendedores.map(v =>
      `<option value="v${v.id}">Vendedor: ${v.nombre} (${v.admin})</option>`).join("");
    const opA = d.admins.map(x =>
      `<option value="a${x.id}">Admin: ${x.nombre} — como cliente directo suyo</option>`).join("");
    document.getElementById("cli-form-slot").innerHTML = `
      <div class="card" style="margin-top:10px">
      <div class="card-titulo">Transferir a otro responsable</div>
      <div class="card-sub" style="margin-bottom:8px">
        Hoy lo lleva <b>${c.vendedor || c.encargado || "—"}</b>. Lo que el cliente paga
        no cambia: solo cambia quién lo atiende y a quién le entra la comisión.</div>
      <div class="campo"><label>Nuevo responsable</label>
        <select id="tr-destino">
          <option value="s0">Cliente directo del Superadmin (sin vendedor)</option>
          ${opV}${opA}
        </select></div>
      <button class="btn btn-verde" id="tr-ok">Transferir</button></div>`;
    document.getElementById("tr-ok").addEventListener("click", async () => {
      const val = document.getElementById("tr-destino").value;
      const id = Number(val.slice(1));
      const cuerpo = val[0] === "v" ? { vendedor_id: id }
                   : val[0] === "a" ? { admin_id: id }
                   : { vendedor_id: null, admin_id: null };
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

async function abrirTicketsCliente(cid, nombre) {
  const cont = document.getElementById("contenido");
  const card = document.createElement("div");
  card.className = "card";
  card.innerHTML = `<div class="card-titulo">Tickets — ${nombre}</div>
    <div id="sat-local-slot"></div>
    <div class="buscador"><input type="text" id="sat-buscar" placeholder="Buscar código o hipódromo…"></div>
    <div id="sat-lista"><div class="cargando">Cargando…</div></div>
    <button class="btn btn-secundario" id="sat-cerrar" style="margin-top:8px">Cerrar</button>`;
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
    const tickets = await api(rutaRol(`clientes/${cid}/tickets?` + params.toString()));
    const lista = document.getElementById("sat-lista");
    if (!tickets.length) { lista.innerHTML = '<div class="vacio">Sin tickets.</div>'; return; }
    lista.innerHTML = tickets.map((t, i) => `
      <div class="ticket-row ${i % 2 ? 'impar' : 'par'}" style="cursor:default">
        <div class="ticket-top"><span>${t.codigo}</span><span>${t.monto_fmt}</span></div>
        <div class="ticket-bottom">
          <span>${t.hipodromo} · ${t.tipo}${t.carrera_num ? " · Carrera #" + t.carrera_num : ""}</span>
          ${chipEstado(t.estado)}
        </div>
      </div>`).join("");
  }
  let timer;
  document.getElementById("sat-buscar").addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(cargar, 300); });
  await cargar();
}

// ── Cobranza (Superadmin): lo que deben los clientes de TODOS los vendedores ──
// Solo importa el porcentaje de StableTrack; lo que el vendedor cargue por encima
// es asunto suyo, pero se muestra para que se entienda de dónde sale cada número.
async function vistaSACobranza() {
  setTitulo("Cobranza", "Saldos en tiempo real");
  const cont = document.getElementById("contenido");
  cont.innerHTML = '<div class="cargando">Cargando…</div>';
  const [r, vendedores, entregas] = await Promise.all([
    api(rutaRol("cobranza")),
    api(rutaRol("deuda_vendedores")),
    api(rutaRol("entregas")),
  ]);
  // Las dos ramas del servidor no devuelven lo mismo: el superadmin manda una
  // lista plana de TODAS las entregas, y el admin un objeto ya separado (lo de sus
  // vendedores por un lado, sus propios pagos por otro). Acá se aplana a lo que
  // esta pantalla necesita: lo que está esperando confirmación.
  const pendientes = Array.isArray(entregas)
    ? entregas.filter(e => e.estado === "declarada")
    : (entregas.por_confirmar || []);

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
      <div class="card"><div class="card-titulo">Comisión por cobrar (${pct(r.pct_stabletrack)}%)</div>
        <div class="card-valor" style="color:#FBBF24">${r.total_para_stabletrack_fmt}</div></div>
      <div class="card"><div class="card-titulo">Deuda de clientes</div>
        <div class="card-valor">${r.total_deuda_fmt}</div></div>
    </div>

    <div class="card">
      <div class="card-titulo">Por vendedor</div>
      ${vendedores.length ? vendedores.map(v => `
        <div class="fila">
          <div class="fila-izq">
            <div class="fila-nombre">${v.nombre}</div>
            <div class="fila-detalle">${v.clientes} cliente(s) · comisión ${v.para_stabletrack_fmt} ·
              liquidado ${v.entregado_confirmado_fmt}</div>
          </div>
          <div class="fila-monto" style="color:${v.debe_entregar > 0 ? '#FBBF24' : '#4ADE80'}">
            ${v.debe_entregar > 0 ? v.debe_entregar_fmt : "Al día"}</div>
        </div>`).join("") : '<div class="card-sub">No hay vendedores todavía.</div>'}
    </div>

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
          <div class="fila-detalle">${pct(c.porcentaje)}% total →
            <b style="color:#93C5FD">StableTrack ${c.para_stabletrack_fmt}</b>
            (${pct(c.pct_stabletrack)}%) · vendedor ${c.para_vendedor_fmt} (${pct(c.pct_vendedor)}%)</div>
          <div class="fila-detalle">Ya cobrado: ${c.cobrado_fmt}</div>
        </div>`).join("")}
    </div>`;

  cont.querySelectorAll("[data-ok],[data-no]").forEach(b => {
    b.addEventListener("click", async () => {
      const id = b.dataset.ok || b.dataset.no;
      const ok = !!b.dataset.ok;
      if (!ok && !confirm("¿Rechazar este pago? El saldo del vendedor no se modifica.")) return;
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

async function vistaSAVendedores() {
  setTitulo("Equipo");
  const cont = document.getElementById("contenido");
  cont.innerHTML = `<button class="btn btn-verde" id="sa-btn-nuevo-vend">➕ Agregar</button>
    <div id="sa-equipo" style="margin-top:10px"><div class="cargando">Cargando…</div></div>`;

  function filaVendedorHtml(v, indent) {
    const p = indent ? 'padding-left:10px' : '';
    return `<div class="fila" data-vid="${v.id}" style="cursor:pointer">
      <div class="fila-izq"><div class="fila-nombre" style="${p}">🤝 ${v.nombre}</div>
        <div class="fila-detalle" style="${p}">${v.clientes} cliente(s)</div></div>
      ${v.habilitado ? '<span class="chip chip-verde">ACTIVO</span>' : '<span class="chip chip-rojo">INACTIVO</span>'}
    </div>`;
  }
  function buscarEnEquipo(eq, vid) {
    for (const a of eq.admins) { const f = a.vendedores.find(v => v.id === vid); if (f) return f; }
    return eq.vendedores_directos.find(v => v.id === vid);
  }

  async function cargar() {
    const box = document.getElementById("sa-equipo");
    box.innerHTML = '<div class="cargando">Cargando…</div>';
    const eq = await api(rutaRol("equipo"));
    let html = "";
    html += eq.admins.map(a => {
      const vends = a.vendedores.map(v => filaVendedorHtml(v, true)).join("")
        || `<div class="fila" style="opacity:.6"><span class="card-sub" style="padding-left:16px">Sin vendedores</span></div>`;
      return `<div class="card">
        <div class="fila" data-adm="${a.id}" style="cursor:pointer">
          <div class="fila-izq"><div class="fila-nombre">🛡️ ${a.nombre} <span class="card-sub">(Admin)</span></div>
            <div class="fila-detalle">${a.vendedores.length} vendedor(es) · ${a.n_directos} cliente(s) directo(s)</div></div>
          ${a.habilitado ? '<span class="chip chip-verde">ACTIVO</span>' : '<span class="chip chip-rojo">INACTIVO</span>'}
        </div>
        <div style="border-left:3px solid #3730A3;margin:8px 0 0 6px;padding-left:6px">${vends}</div>
      </div>`;
    }).join("");
    html += `<div class="card"><div class="card-titulo">Mis vendedores directos</div>` +
      (eq.vendedores_directos.map(v => filaVendedorHtml(v, false)).join("")
       || `<div class="vacio">Ninguno.</div>`) + `</div>`;
    box.innerHTML = html;
    box.querySelectorAll(".fila[data-vid]").forEach(f =>
      f.addEventListener("click", () => {
        const v = buscarEnEquipo(eq, Number(f.dataset.vid));
        if (v) abrirDetalleVendedor(v.id, cargar);
      }));
    box.querySelectorAll(".fila[data-adm]").forEach(f =>
      f.addEventListener("click", () => {
        const a = eq.admins.find(x => x.id === Number(f.dataset.adm));
        if (a) abrirDetalleVendedor(a.id, cargar);
      }));
  }
  document.getElementById("sa-btn-nuevo-vend").addEventListener("click", () => abrirAgregarPerfilSA(cargar));
  await cargar();
}

// Chooser: el Superadmin puede crear Vendedor O Admin (el Admin no puede crear Admin).
function abrirAgregarPerfilSA(alTerminar) {
  const cont = document.getElementById("contenido");
  const card = document.createElement("div");
  card.className = "card";
  // Crear Admins es potestad EXCLUSIVA del superadmin. Si el que está dentro es
  // un Admin, la opción no se pinta (y el servidor la rechaza igual).
  const esSuper = SESION.rol === "superadmin";
  card.innerHTML = `<div class="card-titulo">¿Qué quieres agregar?</div>
    <button class="btn btn-verde" id="ap-vend" style="margin-bottom:8px">🤝 Vendedor</button>
    ${esSuper ? '<button class="btn" id="ap-admin" style="margin-bottom:8px">🛡️ Admin</button>' : ''}
    <button class="btn btn-secundario" id="ap-cancel">Cancelar</button>`;
  cont.prepend(card);
  card.scrollIntoView({ behavior: "smooth", block: "start" });
  document.getElementById("ap-cancel").addEventListener("click", () => card.remove());
  document.getElementById("ap-vend").addEventListener("click", () => { card.remove(); abrirFormNuevoVendedorSA(alTerminar, "vendedor"); });
  const btnAdm = document.getElementById("ap-admin");
  if (btnAdm) btnAdm.addEventListener("click", () => { card.remove(); abrirFormNuevoVendedorSA(alTerminar, "admin"); });
}

function abrirFormNuevoVendedorSA(alTerminar, tipo = "vendedor") {
  const esAdmin = tipo === "admin";
  const cont = document.getElementById("contenido");
  const card = document.createElement("div");
  card.className = "card";
  card.innerHTML = `
    <div class="card-titulo">${esAdmin ? "Nuevo Admin" : "Nuevo vendedor"}</div>
    <div class="card-sub" style="margin-bottom:10px">${esAdmin
      ? "Gestiona su propia cartera (sus clientes y sus vendedores). No puede crear otros Admin."
      : "Entra con su usuario y clave, y ve únicamente a sus propios clientes."}</div>
    ${campoHtml("nv-usuario", "Usuario")}
    ${campoHtml("nv-nombre", "Nombre")}
    ${campoHtml("nv-apellido", "Apellido")}
    ${campoHtml("nv-pais", "País")}
    ${campoHtml("nv-email", "Email")}
    ${campoHtml("nv-telefono", "Teléfono")}
    <div class="campo">
      <label>Clave de acceso</label>
      <input type="password" id="nv-password">
    </div>
    <div class="acciones-ticket">
      <button class="btn btn-verde" id="nv-crear">Crear ${esAdmin ? "Admin" : "vendedor"}</button>
      <button class="btn btn-secundario" id="nv-cancelar">Cancelar</button>
    </div>`;
  cont.prepend(card);
  card.scrollIntoView({ behavior: "smooth", block: "start" });
  document.getElementById("nv-cancelar").addEventListener("click", () => card.remove());
  document.getElementById("nv-crear").addEventListener("click", async () => {
    const v = (id) => document.getElementById(id).value.trim();
    try {
      await api(rutaRol("vendedores"), {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          tipo, usuario: v("nv-usuario"), nombre: v("nv-nombre"),
          apellido: v("nv-apellido"), pais: v("nv-pais"), email: v("nv-email"),
          telefono: v("nv-telefono"), porcentaje: 0.45,
          password: v("nv-password"),
        }),
      });
      alert(`${esAdmin ? "Admin" : "Vendedor"} creado.`);
      card.remove(); if (alTerminar) alTerminar();
    } catch (err) { mostrarError(err.message); }
  });
}

// Editar los datos de un vendedor o admin. El superadmin puede con todos; el
// Admin, solo con los de su propio equipo (el servidor lo verifica igual).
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
// Tocar un vendedor tiene que llevarte a SU negocio: quiénes son sus clientes,
// cuánto le deben, cuánto gana él y cuánto tiene que entregar. Antes, desde el
// perfil Admin, esto era un cuadrito con un solo botón ("Inhabilitar") y no
// había manera de ver su cartera desde el teléfono.
async function abrirDetalleVendedor(vid, alTerminar) {
  const esSuper = SESION.rol === "superadmin";
  const v = await api(rutaRol(`vendedores/${vid}`));
  const volver = () => { if (alTerminar) alTerminar(); else irA(VISTA_ACTUAL); };
  const esAdmin = v.tipo === "admin";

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
    sub: esAdmin ? "Admin" : "Vendedor",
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
          <button class="btn btn-verde" id="vd-editar">✏️ Editar datos</button>
          <button class="btn ${v.habilitado ? "btn-ambar" : "btn-verde"}" id="vd-toggle">${
            v.habilitado ? "🚫 Inhabilitar" : "✓ Habilitar"}</button>
          ${esSuper && !esAdmin ? `
          <button class="btn" id="vd-a-admin">🔼 Convertir en Admin</button>
          <button class="btn" id="vd-reasignar">🔀 Reasignar admin</button>` : ""}
          ${esSuper ? '<button class="btn btn-rojo" id="vd-eliminar">🗑 Eliminar (permanente)</button>' : ""}
        </div>
        <div id="vd-form-slot"></div>
      </div>

      <div class="card">
        <div class="card-titulo">Sus clientes</div>
        ${clientes}
      </div>`,
  });

  // Desde acá se entra a la ficha del cliente, para cobrarle o editarlo sin
  // tener que volver a buscarlo en otra pestaña.
  document.querySelectorAll("#det-cuerpo .fila[data-cid]").forEach(f =>
    f.addEventListener("click", () =>
      abrirDetalleCliente(Number(f.dataset.cid), () => abrirDetalleVendedor(vid, alTerminar))));

  document.getElementById("vd-editar").addEventListener("click", () =>
    abrirEditarVendedor(vid, v, alTerminar));

  document.getElementById("vd-toggle").addEventListener("click", async () => {
    try {
      await api(rutaRol(`vendedores/${vid}/habilitado`), {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ habilitado: !v.habilitado }),
      });
      volver();
    } catch (err) { mostrarError(err.message); }
  });

  const btnAAdmin = document.getElementById("vd-a-admin");
  if (btnAAdmin) btnAAdmin.addEventListener("click", async () => {
    if (!confirm(`¿Convertir a ${v.nombre} en Admin?\nSe lleva toda su cartera y pasa a colgar directamente del superadmin.`)) return;
    try {
      await api(`/api/superadmin/vendedores/${vid}/convertir_admin`, { method: "POST" });
      alert(`${v.nombre} ahora es Admin.`);
      volver();
    } catch (err) { mostrarError(err.message); }
  });

  const btnReasig = document.getElementById("vd-reasignar");
  if (btnReasig) btnReasig.addEventListener("click", async () => {
    const eq = await api("/api/superadmin/equipo");
    let msg = "¿A qué Admin lo mueves? (se lleva sus clientes)\n\n0 = Directo del superadmin\n";
    eq.admins.forEach((a, i) => { msg += `${i + 1} = ${a.nombre}\n`; });
    const sel = prompt(msg, "0");
    if (sel === null) return;
    const idx = Number(sel);
    const admin_id = idx === 0 ? null : (eq.admins[idx - 1] ? eq.admins[idx - 1].id : undefined);
    if (admin_id === undefined) { mostrarError("Opción inválida."); return; }
    try {
      await api(`/api/superadmin/vendedores/${vid}/admin`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ admin_id }),
      });
      alert("Vendedor reasignado.");
      volver();
    } catch (err) { mostrarError(err.message); }
  });

  const btnBorrar = document.getElementById("vd-eliminar");
  if (btnBorrar) btnBorrar.addEventListener("click", async () => {
    const r = await mostrarModal({
      titulo: "Eliminar vendedor", pedirClave: true, textoOk: "Eliminar", claseOk: "btn-rojo",
      etiquetaClave: "Tu contraseña de superadmin",
      texto: `¿ELIMINAR PERMANENTEMENTE a ${v.nombre}?\nSus clientes quedan sin vendedor. No se puede deshacer.`,
    });
    if (!r.ok) return;
    try {
      await api(`/api/superadmin/vendedores/${vid}/eliminar`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password: r.clave }),
      });
      alert("Vendedor eliminado.");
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
  const iconos = { eliminar_ticket: "🗑", reset_clave: "🔑" };
  const accionTxt = {
    eliminar_ticket: "Solicita ELIMINAR un ticket",
    reset_clave: "Solicita restablecer su contraseña",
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
        texto: n.tipo === "eliminar_ticket"
          ? `¿ELIMINAR el ticket ${n.referencia}? No se puede deshacer.`
          : `¿Restablecer la contraseña de ${n.referencia}?`,
      });
      if (!r.ok) return;
      try {
        const resp = await api(rutaRol(`notificaciones/${sid}/aprobar`), {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ password: r.clave, nueva_clave: nuevaClave }),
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
  setTitulo("Historial de pagos", "Todos los clientes");
  const cont = document.getElementById("contenido");
  // Un historial sin filtros es una lista larga donde no se encuentra nada. La
  // búsqueda mira el cliente, su VENDEDOR y su ADMIN: se escribe el nombre de
  // cualquiera de los tres y salen sus pagos.
  cont.innerHTML = `
    <div class="filtros-grid">
      <input type="date" id="pg-desde" title="Desde">
      <input type="date" id="pg-hasta" title="Hasta">
    </div>
    <div class="buscador">
      <input type="text" id="pg-buscar" placeholder="Cliente, vendedor o admin…">
    </div>
    <div id="pg-lista"><div class="cargando">Cargando…</div></div>`;

  async function cargar() {
    const q = new URLSearchParams();
    const v = (id) => document.getElementById(id).value.trim();
    if (v("pg-desde")) q.set("desde", v("pg-desde"));
    if (v("pg-hasta")) q.set("hasta", v("pg-hasta"));
    if (v("pg-buscar")) q.set("buscar", v("pg-buscar"));
    const lista = document.getElementById("pg-lista");
    lista.innerHTML = '<div class="cargando">Cargando…</div>';
    let pagos;
    try {
      pagos = await api("/api/superadmin/pagos?" + q.toString());
    } catch (err) { lista.innerHTML = `<div class="vacio">⚠ ${err.message}</div>`; return; }
    if (!pagos.length) {
      lista.innerHTML = '<div class="vacio">Ningún pago con esos filtros.</div>';
      return;
    }
    const total = pagos.length;
    lista.innerHTML = `<div class="card-sub" style="margin-bottom:6px">${total} pago(s)</div>`
      + pagos.map(p => `
      <div class="fila" style="flex-direction:column; align-items:stretch; gap:2px;">
        <div style="display:flex; justify-content:space-between;">
          <div class="fila-nombre">${p.cliente}</div>
          <div class="fila-monto" style="color:#4ADE80">${p.monto_fmt}</div>
        </div>
        <div class="fila-detalle">${p.fecha} · ${p.medio_pago}${p.nota ? " · " + p.nota : ""}</div>
        <div class="fila-detalle" style="opacity:.75">🤝 ${p.vendedor} · 🛡️ ${p.admin}</div>
      </div>`).join("");
  }

  let timer;
  document.getElementById("pg-buscar").addEventListener("input", () => {
    clearTimeout(timer); timer = setTimeout(cargar, 300);
  });
  document.getElementById("pg-desde").addEventListener("change", cargar);
  document.getElementById("pg-hasta").addEventListener("change", cargar);
  await cargar();
}

async function vistaSACuenta() {
  setTitulo("Mi cuenta", "Superadmin");
  document.getElementById("contenido").innerHTML = formClaveHtml("sc");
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
  const fila = (nombre, ok, detalle) => `
    <div class="fila">
      <div class="fila-izq">
        <div class="fila-nombre">${nombre}</div>
        <div class="fila-detalle">${detalle}</div>
      </div>
      <span class="chip ${ok ? 'chip-verde' : 'chip-rojo'}">${ok ? '● CONECTADO' : '⚠ SIN RESPUESTA'}</span>
    </div>`;
  document.getElementById("contenido").innerHTML =
    fila("TVG", s.tvg.ok, "Odds, resultados, tarjeta del día") +
    fila("TwinSpires", s.twinspires.ok, s.twinspires.hace_seg != null ? `hace ${Math.round(s.twinspires.hace_seg)}s` : "nunca reportó") +
    fila("Daemon de resultados", s.resultados.ok, s.resultados.hace_seg != null ? `hace ${Math.round(s.resultados.hace_seg)}s` : "nunca reportó") +
    fila("Stake", s.stake.ok, s.stake.latido_hace_seg != null ? `latido hace ${Math.round(s.stake.latido_hace_seg)}s` : "sin latido nunca");
}

// ── Vistas: VENDEDOR ──────────────────────────────────────────────────────
/** La deuda nunca es negativa: si pagó de más, eso queda en "cobrado" y la deuda
 *  es cero. El saldo a favor no existe en este negocio. */
function textoDeuda(monto, fmt) {
  return monto > 0 ? "Debe " + fmt : "Al día";
}

async function vistaVendResumen() {
  setTitulo("Mi resumen", SESION.nombre || "");
  const cont = document.getElementById("contenido");
  cont.innerHTML = '<div class="cargando">Cargando…</div>';
  const r = await api(`/api/vendedor/resumen?periodo=${periodoDe("vend_resumen")}`);
  // Tres bloques que siguen la plata en el orden en que se mueve de verdad:
  // le cobro al cliente → me queda mi margen → le entrego su parte a StableTrack.
  cont.innerHTML = `
    ${chipsPeriodoHtml("vend_resumen")}
    <div class="card">
      <div class="card-titulo">Cartera de clientes</div>
      <div class="kpi-grid" style="margin-bottom:0">
        <div class="card"><div class="card-titulo">Clientes</div>
          <div class="card-valor">${r.clientes}</div></div>
        <div class="card"><div class="card-titulo">Por cobrar</div>
          <div class="card-valor" style="color:#FBBF24">${r.deuda_clientes_fmt}</div></div>
      </div>
      <div class="card-sub" style="margin-top:8px">Generado ${r.generado_total_fmt} ·
        ya cobrado ${r.cobrado_a_clientes_fmt}</div>
    </div>
    <div class="card">
      <div class="card-titulo">Mi comisión</div>
      <div class="card-valor" style="color:#4ADE80">${r.mi_margen_fmt}</div>
      <div class="card-sub">Margen sobre el ${pct(r.pct_stabletrack)}% de StableTrack.</div>
    </div>
    <div class="card">
      <div class="card-titulo">Pago a StableTrack</div>
      <div class="card-valor" style="color:${r.debe_entregar > 0 ? '#FBBF24' : '#4ADE80'}">${r.debe_entregar_fmt}</div>
      <div class="card-sub">Comisión StableTrack ${r.para_stabletrack_fmt} ·
        liquidado ${r.entregado_confirmado_fmt}</div>
      ${r.entregado_pendiente > 0
        ? `<div class="card-sub" style="color:#FBBF24;margin-top:4px">⏳ ${r.entregado_pendiente_fmt} declarado, pendiente de confirmación.</div>`
        : ""}
      <div class="card-sub" style="margin-top:8px">Para reportar un pago (de cliente o a StableTrack) usa la pestaña «💵 Pagos».</div>
    </div>
    <div class="card">
      <div class="card-titulo">Historial de pagos</div>
      <div id="vr-entregas"><div class="cargando">Cargando…</div></div>
    </div>`;

  async function cargarEntregas() {
    const es = await api("/api/vendedor/entregas");
    const slot = document.getElementById("vr-entregas");
    if (!slot) return;
    if (!es.length) { slot.innerHTML = '<div class="card-sub">Sin pagos registrados.</div>'; return; }
    const chip = { declarada: '<span class="chip chip-ambar">PENDIENTE</span>',
                   confirmada: '<span class="chip chip-verde">CONFIRMADA</span>',
                   rechazada: '<span class="chip chip-rojo">RECHAZADA</span>' };
    slot.innerHTML = es.map(e => `
      <div class="fila">
        <div class="fila-izq">
          <div class="fila-nombre">${e.monto_fmt}</div>
          <div class="fila-detalle">${e.fecha}${e.medio_pago ? " · " + e.medio_pago : ""}${e.nota ? " · " + e.nota : ""}</div>
        </div>
        ${chip[e.estado] || ""}
      </div>`).join("");
  }

  await cargarEntregas();

  // Los mismos cinco cortes de tiempo del panel de la computadora.
  activarChipsPeriodo("vend_resumen", () => vistaVendResumen());
}
async function vistaVendClientes() {
  setTitulo("Mis clientes");
  const cont = document.getElementById("contenido");
  cont.innerHTML = `<div class="card-sub" style="margin-bottom:8px">Para agregar un cliente o un local usa la pestaña «➕ Agregar».</div>
    <div id="vc-lista"><div class="cargando">Cargando…</div></div>`;
  async function cargar() {
    const lista = document.getElementById("vc-lista");
    lista.innerHTML = '<div class="cargando">Cargando…</div>';
    const clientes = await api("/api/vendedor/clientes");
    if (!clientes.length) { lista.innerHTML = '<div class="vacio">Todavía no tiene clientes.</div>'; return; }
    lista.innerHTML = clientes.map(c => `
      <div class="fila" data-cid="${c.id}" style="cursor:pointer">
        <div class="fila-izq">
          <div class="fila-nombre">${c.nombre_negocio || c.usuario}</div>
          <div class="fila-detalle">${pct(c.porcentaje)}% total = ${pct(c.pct_stabletrack)}% StableTrack (fijo) + ${pct(c.pct_vendedor)}% tuyo</div>
          <div class="fila-detalle" style="color:${c.debe > 0 ? '#FBBF24' : '#4ADE80'}">
            ${textoDeuda(c.debe, c.debe_fmt)}${c.debe > 0 ? ` · comisión StableTrack ${c.para_stabletrack_fmt}` : ""}
          </div>
        </div>
        ${c.habilitado ? '<span class="chip chip-verde">ACTIVO</span>' : '<span class="chip chip-rojo">INACTIVO</span>'}
      </div>
    `).join("");
    lista.querySelectorAll(".fila[data-cid]").forEach(f => {
      const c = clientes.find(x => x.id === Number(f.dataset.cid));
      f.addEventListener("click", () => abrirDetalleClienteVend(c, cargar));
    });
  }
  await cargar();
}

function abrirFormNuevoClienteVend(alTerminar) {
  const cont = document.getElementById("contenido");
  const card = document.createElement("div");
  card.className = "card";
  card.innerHTML = `
    <div class="card-titulo">Nuevo cliente</div>
    ${campoHtml("vnc-nombre_negocio", "Nombre del local")}
    ${campoHtml("vnc-nombre", "Nombre")}
    ${campoHtml("vnc-apellido", "Apellido")}
    ${campoHtml("vnc-pais", "País")}
    ${campoHtml("vnc-usuario", "Usuario (login)")}
    ${campoHtml("vnc-password", "Contraseña")}
    ${campoMargenHtml("vnc-margen", "")}
    ${campoDiaHtml("vnc-dia_cobro", -1)}
    <div class="acciones-ticket">
      <button class="btn btn-verde" id="vnc-crear">Crear cliente</button>
      <button class="btn btn-secundario" id="vnc-cancelar">Cancelar</button>
    </div>`;
  cont.prepend(card);
  card.scrollIntoView({ behavior: "smooth", block: "start" });
  activarCampoMargen("vnc-margen");
  document.getElementById("vnc-cancelar").addEventListener("click", () => card.remove());
  document.getElementById("vnc-crear").addEventListener("click", async () => {
    const v = (id) => document.getElementById(id).value.trim();
    try {
      await api("/api/vendedor/clientes", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          usuario: v("vnc-usuario"), password: v("vnc-password"),
          nombre_negocio: v("vnc-nombre_negocio"), nombre: v("vnc-nombre"), apellido: v("vnc-apellido"),
          pais: v("vnc-pais"),
          num_cajas: 3, margen: Number(v("vnc-margen") || 0),   // cajeros por local, no acá
          dia_cobro: Number(v("vnc-dia_cobro")),
        }),
      });
      alert(`Cliente '${v("vnc-usuario")}' creado y asignado a usted.`);
      card.remove(); if (alTerminar) alTerminar();
    } catch (err) { mostrarError(err.message); }
  });
}

async function vistaVendAgregar() {
  setTitulo("Agregar");
  const cont = document.getElementById("contenido");
  cont.innerHTML = `
    <div class="card">
      <div class="card-titulo">¿Qué quieres agregar?</div>
      <button class="btn btn-verde" id="ag-cliente" style="margin-top:8px">🏇 Nuevo cliente</button>
      <div class="card-sub" style="margin:2px 0 10px">Un dueño de local nuevo, asignado a ti.</div>
      <button class="btn btn-secundario" id="ag-local">🏪 Nuevo local (a un cliente)</button>
      <div class="card-sub" style="margin-top:2px">A uno de tus clientes que ya existe. Ahí defines sus cajeros.</div>
    </div>`;
  document.getElementById("ag-cliente").addEventListener("click", () => abrirFormNuevoClienteVend());
  document.getElementById("ag-local").addEventListener("click", abrirFormNuevoLocalVend);
}

async function abrirFormNuevoLocalVend() {
  const clientes = await api("/api/vendedor/clientes");
  if (!clientes.length) { mostrarError("Primero crea un cliente."); return; }
  const cont = document.getElementById("contenido");
  const card = document.createElement("div");
  card.className = "card";
  card.innerHTML = `
    <div class="card-titulo">Nuevo local</div>
    <div class="campo"><label>Cliente</label>
      <select id="nl-cid">${clientes.map(c => `<option value="${c.id}">${c.nombre_negocio || c.usuario}</option>`).join("")}</select></div>
    ${campoHtml("nl-nombre", "Nombre del local")}
    ${campoHtml("nl-cajeros", "N° de cajeros de este local", "3")}
    <div class="acciones-ticket">
      <button class="btn btn-verde" id="nl-crear">Crear local</button>
      <button class="btn btn-secundario" id="nl-cancelar">Cancelar</button>
    </div>`;
  cont.prepend(card);
  card.scrollIntoView({ behavior: "smooth", block: "start" });
  document.getElementById("nl-cancelar").addEventListener("click", () => card.remove());
  document.getElementById("nl-crear").addEventListener("click", async () => {
    const v = (id) => document.getElementById(id).value.trim();
    const cid = Number(document.getElementById("nl-cid").value);
    if (!v("nl-nombre")) { mostrarError("El local necesita un nombre."); return; }
    try {
      await api(`/api/vendedor/clientes/${cid}/local`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ nombre: v("nl-nombre"), limite_cajeros: Number(v("nl-cajeros") || 3) }),
      });
      alert("Local creado.");
      card.remove();
    } catch (err) { mostrarError(err.message); }
  });
}

function abrirDetalleClienteVend(c, alTerminar) {
  const cont = document.getElementById("contenido");
  const card = document.createElement("div");
  card.className = "card";
  card.innerHTML = `
    <div class="card-titulo">${c.nombre_negocio || c.usuario}</div>
    <div class="card-sub">${pct(c.porcentaje)}% de comisión</div>
    <div style="margin:6px 0">${c.habilitado ? '<span class="chip chip-verde">ACTIVO</span>' : '<span class="chip chip-rojo">INACTIVO</span>'}</div>
    <div class="acciones-ticket">
      <button class="btn ${c.habilitado ? 'btn-ambar' : 'btn-verde'}" id="vd-toggle">${c.habilitado ? '🚫 Inhabilitar' : '✓ Habilitar'}</button>
      <button class="btn btn-verde" id="vd-pago">💵 Registrar pago</button>
      <button class="btn" id="vd-comisiones">📊 Ver comisiones</button>
      <button class="btn" id="vd-locales">🏢 Ver locales</button>
      <button class="btn" id="vd-editar">✏️ Editar cliente</button>
      <button class="btn btn-secundario" id="vd-cerrar">Cerrar</button>
    </div>
    <div id="vd-form-slot"></div>`;
  cont.prepend(card);
  card.scrollIntoView({ behavior: "smooth", block: "start" });
  document.getElementById("vd-cerrar").addEventListener("click", () => card.remove());
  document.getElementById("vd-toggle").addEventListener("click", async () => {
    try {
      await api(`/api/vendedor/clientes/${c.id}/habilitado`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ habilitado: !c.habilitado }),
      });
      card.remove(); if (alTerminar) alTerminar();
    } catch (err) { mostrarError(err.message); }
  });
  document.getElementById("vd-pago").addEventListener("click", () => {
    document.getElementById("vd-form-slot").innerHTML = formPagoHtml("vcp");
    document.getElementById("vcp-guardar").addEventListener("click", async () => {
      const datos = leerPagoForm("vcp");
      if (!datos.monto || datos.monto <= 0) { mostrarError("Ingrese un monto válido."); return; }
      try {
        await api(`/api/vendedor/clientes/${c.id}/pago`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify(datos),
        });
        alert("Pago registrado.");
        card.remove(); if (alTerminar) alTerminar();
      } catch (err) { mostrarError(err.message); }
    });
  });
  document.getElementById("vd-comisiones").addEventListener("click", async () => {
    const slot = document.getElementById("vd-form-slot");
    slot.innerHTML = '<div class="cargando">Cargando…</div>';
    const r = await api(`/api/vendedor/clientes/${c.id}/comisiones`);
    slot.innerHTML = `
      <div class="card-sub">Apostado total: ${dato(r.apostado_fmt)}</div>
      <div class="card-sub">Comisión ${pct(r.porcentaje)}%: ${r.generado_fmt}</div>
      <div class="card-sub" style="margin-top:6px;font-weight:700">Pagos registrados</div>
      ${r.pagos.length ? r.pagos.map(p => `<div class="card-sub">${p.fecha} · ${p.medio_pago} · ${p.monto_fmt}${p.nota ? " · " + p.nota : ""}</div>`).join("")
        : '<div class="card-sub">Sin pagos registrados todavía.</div>'}`;
  });
  document.getElementById("vd-locales").addEventListener("click", () => cargarLocalesVend(c, alTerminar));
  document.getElementById("vd-editar").addEventListener("click", () => {
    document.getElementById("vd-form-slot").innerHTML = `
      ${campoHtml("ve-nombre_negocio", "Nombre del local", c.nombre_negocio)}
      ${campoHtml("ve-nombre", "Nombre", c.nombre)}
      ${campoHtml("ve-apellido", "Apellido", c.apellido)}
      ${campoHtml("ve-pais", "País", c.pais)}
      ${campoMargenHtml("ve-margen", pct(Math.max(0, c.porcentaje - PCT_STABLETRACK)))}
      ${campoDiaHtml("ve-dia_cobro", c.dia_cobro)}
      ${campoHtml("ve-contacto", "Contacto", c.contacto)}
      <button class="btn btn-verde" id="ve-guardar">Guardar cambios</button>`;
    activarCampoMargen("ve-margen");
    document.getElementById("ve-guardar").addEventListener("click", async () => {
      const v = (id) => document.getElementById(id).value.trim();
      try {
        await api(`/api/vendedor/clientes/${c.id}`, {
          method: "PUT", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            nombre_negocio: v("ve-nombre_negocio"), nombre: v("ve-nombre"), apellido: v("ve-apellido"),
            pais: v("ve-pais"), margen: Number(v("ve-margen") || 0),
            dia_cobro: Number(v("ve-dia_cobro")),
            contacto: v("ve-contacto"),
          }),
        });
        alert("Datos actualizados.");
        card.remove(); if (alTerminar) alTerminar();
      } catch (err) { mostrarError(err.message); }
    });
    // A propósito NO hay forma de cambiarle la clave al cliente desde aquí — una
    // vez entregada la cuenta es del cliente (pedido explícito de Danny).
  });
}

// ── Locales de un cliente (Vendedor) ───────────────────────────────────────
// Lista los locales con sus propios números; al tocar uno se abren SUS acciones
// específicas (ficha, editar, activar/desactivar). Mismo criterio que el
// desplegable de la versión de computadora.
async function cargarLocalesVend(c, alTerminar) {
  const slot = document.getElementById("vd-form-slot");
  if (!slot) return;   // la ficha del cliente ya se cerró
  slot.innerHTML = '<div class="cargando">Cargando…</div>';
  let locales;
  try {
    locales = await api(`/api/vendedor/clientes/${c.id}/locales`);
  } catch (err) { slot.innerHTML = `<div class="vacio">${err.message}</div>`; return; }
  if (!locales.length) { slot.innerHTML = '<div class="vacio">Todavía no tiene locales.</div>'; return; }
  slot.innerHTML = locales.map(l => `
    <div class="fila" data-lid="${l.id}" style="cursor:pointer">
      <div class="fila-izq">
        <div class="fila-nombre">🏢 ${l.nombre}</div>
        <div class="fila-detalle">${l.tickets || 0} tickets · ${l.apostado_fmt || "—"} apostado</div>
        <div class="fila-detalle">Comisión ${pct(l.porcentaje)}%: ${l.comision_fmt || "—"}</div>
      </div>
      ${l.activo ? '<span class="chip chip-verde">ACTIVO</span>' : '<span class="chip chip-rojo">INACTIVO</span>'}
    </div>`).join("");
  slot.querySelectorAll(".fila[data-lid]").forEach(f => {
    const l = locales.find(x => x.id === Number(f.dataset.lid));
    f.addEventListener("click", () => abrirDetalleLocalVend(l, c, alTerminar));
  });
}

function abrirDetalleLocalVend(l, c, alTerminar) {
  const cont = document.getElementById("contenido");
  const card = document.createElement("div");
  card.className = "card";
  card.innerHTML = `
    <div class="card-titulo">${l.nombre} — ${c.nombre_negocio || c.usuario}</div>
    ${(l.ciudad || l.encargado) ? `<div class="card-sub">${[l.ciudad, l.encargado ? "Encargado: " + l.encargado : ""].filter(Boolean).join(" · ")}</div>` : ""}
    <div class="card-sub">${l.tickets || 0} tickets · ${l.apostado_fmt || "—"} apostado · comisión ${l.comision_fmt || "—"}</div>
    <div class="card-sub">Límite de cajeros: ${l.limite_cajeros || 0}</div>
    <div style="margin:6px 0">${l.activo ? '<span class="chip chip-verde">ACTIVO</span>' : '<span class="chip chip-rojo">INACTIVO</span>'}</div>
    <div class="acciones-ticket">
      <button class="btn ${l.activo ? 'btn-ambar' : 'btn-verde'}" id="vl-toggle">${l.activo ? '🚫 Desactivar local' : '✓ Activar local'}</button>
      <button class="btn" id="vl-editar">✏️ Editar local</button>
      <button class="btn btn-secundario" id="vl-cerrar">Cerrar</button>
    </div>
    <div id="vl-form-slot"></div>`;
  cont.prepend(card);
  card.scrollIntoView({ behavior: "smooth", block: "start" });
  document.getElementById("vl-cerrar").addEventListener("click", () => card.remove());
  document.getElementById("vl-toggle").addEventListener("click", async () => {
    try {
      await api(`/api/vendedor/locales/${l.id}/activo`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ activo: !l.activo }),
      });
      card.remove();
      await cargarLocalesVend(c, alTerminar);
    } catch (err) { mostrarError(err.message); }
  });
  document.getElementById("vl-editar").addEventListener("click", () => {
    document.getElementById("vl-form-slot").innerHTML = `
      ${campoHtml("vl-nombre", "Nombre del local", l.nombre)}
      ${campoHtml("vl-encargado", "Encargado", l.encargado)}
      ${campoHtml("vl-direccion", "Dirección", l.direccion)}
      ${campoHtml("vl-ciudad", "Ciudad", l.ciudad)}
      ${campoHtml("vl-pais", "País", l.pais)}
      ${campoHtml("vl-telefono", "Teléfono", l.telefono)}
      ${campoHtml("vl-email", "Email", l.email)}
      ${campoHtml("vl-limite", "Límite de cajeros", l.limite_cajeros)}
      <button class="btn btn-verde" id="vl-guardar" style="margin-top:6px">Guardar cambios</button>`;
    document.getElementById("vl-guardar").addEventListener("click", async () => {
      const v = (id) => document.getElementById(id).value.trim();
      if (!v("vl-nombre")) { mostrarError("El nombre del local no puede quedar vacío."); return; }
      try {
        await api(`/api/vendedor/locales/${l.id}`, {
          method: "PUT", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            nombre: v("vl-nombre"), encargado: v("vl-encargado"), direccion: v("vl-direccion"),
            ciudad: v("vl-ciudad"), pais: v("vl-pais"), telefono: v("vl-telefono"),
            email: v("vl-email"), limite_cajeros: Number(v("vl-limite") || 0),
          }),
        });
        alert("Local actualizado.");
        card.remove();
        await cargarLocalesVend(c, alTerminar);
      } catch (err) { mostrarError(err.message); }
    });
  });
}

async function vistaVendPagos() {
  setTitulo("Pagos", "Vendedor");
  const cont = document.getElementById("contenido");
  cont.innerHTML = '<div class="cargando">Cargando…</div>';

  // MISMO panel que el escritorio (VendedorApp._ventana_pagos): resumen + DOS botones
  // (reportar pago de cliente / reportar pago a StableTrack) + historial unificado.
  async function render() {
    const [resumen, pagos, entregas] = await Promise.all([
      api("/api/vendedor/resumen"), api("/api/vendedor/pagos"), api("/api/vendedor/entregas"),
    ]);
    const movs = [];
    pagos.forEach(p => movs.push({ fecha: p.fecha, tipo: "Cobro de cliente", contra: p.cliente,
      monto_fmt: p.monto_fmt, detalle: (p.medio_pago || "") + (p.nota ? " · " + p.nota : ""),
      verde: true, estado: "Recibido" }));
    const estOf = { declarada: "PENDIENTE", confirmada: "CONFIRMADA", rechazada: "RECHAZADA" };
    entregas.forEach(e => movs.push({ fecha: e.fecha, tipo: "Pago a StableTrack", contra: "StableTrack",
      monto_fmt: e.monto_fmt, detalle: e.medio_pago || "", verde: false, estado: estOf[e.estado] || "" }));
    movs.sort((a, b) => (b.fecha || "").localeCompare(a.fecha || ""));
    const hist = movs.length ? movs.map(m => `
      <div class="fila" style="flex-direction:column;align-items:stretch;gap:2px">
        <div style="display:flex;justify-content:space-between">
          <div class="fila-nombre">${m.verde ? "💵" : "💸"} ${m.contra}</div>
          <div class="fila-monto" style="color:${m.verde ? "#4ADE80" : "#FBBF24"}">${m.monto_fmt}</div>
        </div>
        <div class="fila-detalle">${m.fecha} · ${m.tipo}${m.detalle ? " · " + m.detalle : ""}${m.estado ? " · " + m.estado : ""}</div>
      </div>`).join("") : '<div class="vacio">Sin movimientos todavía.</div>';

    cont.innerHTML = `
      <div class="card">
        <div class="card-titulo">Resumen</div>
        <div class="fila"><span>Por cobrar a clientes</span><span style="color:#FBBF24">${resumen.deuda_clientes_fmt}</span></div>
        <div class="fila"><span>Por pagar a StableTrack</span><span style="color:${resumen.debe_entregar > 0 ? '#FBBF24' : '#4ADE80'}">${resumen.debe_entregar_fmt}</span></div>
      </div>
      <button class="btn btn-verde" id="vp-cobro" style="margin-bottom:8px">💵 Reportar pago de cliente</button>
      <button class="btn btn-ambar" id="vp-liq" style="margin-bottom:10px">💸 Reportar pago a StableTrack</button>
      <div id="vp-form"></div>
      <div class="card"><div class="card-titulo">Historial de movimientos</div>${hist}</div>`;

    document.getElementById("vp-cobro").addEventListener("click", reportarPagoCliente);
    document.getElementById("vp-liq").addEventListener("click", () => reportarLiquidacion(resumen.debe_entregar));
  }

  async function reportarPagoCliente() {
    const slot = document.getElementById("vp-form");
    const clientes = await api("/api/vendedor/clientes");
    if (!clientes.length) { alert("Todavía no tienes clientes."); return; }
    const opts = clientes.map(c => `<option value="${c.id}">${c.nombre_negocio || c.usuario}</option>`).join("");
    slot.innerHTML = `<div class="card">
      <div class="card-titulo">💵 Reportar pago de cliente</div>
      <div class="campo"><label>¿De qué cliente es el pago?</label><select id="vpc-cid">${opts}</select></div>
      ${formPagoHtml("vpc")}
      <button class="btn btn-secundario" id="vpc-cancel" style="margin-top:6px">Cancelar</button>
    </div>`;
    slot.scrollIntoView({ behavior: "smooth", block: "start" });
    document.getElementById("vpc-cancel").addEventListener("click", () => { slot.innerHTML = ""; });
    document.getElementById("vpc-guardar").addEventListener("click", async () => {
      const datos = leerPagoForm("vpc");
      if (!datos.monto || datos.monto <= 0) { mostrarError("Ingrese un monto válido."); return; }
      const cid = Number(document.getElementById("vpc-cid").value);
      try {
        await api(`/api/vendedor/clientes/${cid}/pago`, {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(datos),
        });
        alert("Pago de cliente registrado.");
        await render();
      } catch (err) { mostrarError(err.message); }
    });
  }

  function reportarLiquidacion(debe) {
    const slot = document.getElementById("vp-form");
    slot.innerHTML = `<div class="card">
      <div class="card-titulo">💸 Reportar pago a StableTrack</div>
      ${campoHtml("vpl-monto", "Monto liquidado", debe || "", "number")}
      <div class="campo"><label>Medio de pago</label>
        <input type="text" id="vpl-medio" list="medios-pago-sugeridos" placeholder="Efectivo, transferencia…" autocomplete="off">
        <datalist id="medios-pago-sugeridos">${MEDIOS_PAGO_SUGERIDOS.map(m => `<option value="${m}"></option>`).join("")}</datalist>
      </div>
      ${campoHtml("vpl-nota", "Nota (opcional)")}
      <button class="btn btn-verde" id="vpl-guardar" style="margin-top:6px">Reportar pago</button>
      <button class="btn btn-secundario" id="vpl-cancel" style="margin-top:6px">Cancelar</button>
      <div class="card-sub" style="margin-top:6px">Queda pendiente hasta que tu admin o el superadmin confirmen la recepción.</div>
    </div>`;
    slot.scrollIntoView({ behavior: "smooth", block: "start" });
    document.getElementById("vpl-cancel").addEventListener("click", () => { slot.innerHTML = ""; });
    document.getElementById("vpl-guardar").addEventListener("click", async () => {
      const v = (id) => document.getElementById(id).value.trim();
      const monto = Number(v("vpl-monto") || 0);
      if (monto <= 0) { mostrarError("Ingrese el monto liquidado."); return; }
      try {
        await api("/api/vendedor/entregas", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ monto, medio_pago: v("vpl-medio"), nota: v("vpl-nota") }),
        });
        alert("Pago a StableTrack reportado. Queda pendiente de confirmación.");
        await render();
      } catch (err) { mostrarError(err.message); }
    });
  }

  await render();
}

// Conectar el Telegram propio. Igual que en la computadora: se abre el bot, se
// pulsa START y el programa captura el chat. Sirve para Vendedor, Admin y Dueño —
// antes solo se podía desde el escritorio, así que quien trabaja con el teléfono
// no tenía forma de recibir sus avisos.
function tarjetaTelegramHtml() {
  return `<div class="card">
    <div class="card-titulo">📱 Conectar tu Telegram</div>
    <div class="card-sub" id="tg-estado">Comprobando…</div>
    <div id="tg-pasos"></div>
  </div>`;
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

async function vistaVendCuenta() {
  setTitulo("Mi cuenta", "Vendedor");
  const cont = document.getElementById("contenido");
  cont.innerHTML = '<div class="cargando">Cargando…</div>';
  const c = await api("/api/vendedor/cuenta");
  cont.innerHTML = `
    <div class="card">
      <div class="card-titulo">Mis datos</div>
      ${campoHtml("vd-usuario", "Usuario (para entrar)", c.usuario)}
      ${campoHtml("vd-nombre", "Nombre", c.nombre)}
      ${campoHtml("vd-apellido", "Apellido", c.apellido)}
      ${campoHtml("vd-telefono", "Teléfono", c.telefono)}
      ${campoHtml("vd-email", "Email", c.email)}
      ${campoHtml("vd-pais", "País", c.pais)}
      <button class="btn btn-verde" id="vd-guardar-datos" style="margin-top:6px">Guardar mis datos</button>
    </div>
    ${formClaveHtml("vc")}
    ${tarjetaTelegramHtml()}`;
  activarTarjetaTelegram();
  document.getElementById("vd-guardar-datos").addEventListener("click", async () => {
    const v = (id) => document.getElementById(id).value.trim();
    if (!v("vd-usuario")) { mostrarError("El usuario no puede quedar vacío."); return; }
    try {
      await api("/api/vendedor/cuenta", {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          usuario: v("vd-usuario"), nombre: v("vd-nombre"), apellido: v("vd-apellido"),
          telefono: v("vd-telefono"), email: v("vd-email"), pais: v("vd-pais"),
        }),
      });
      alert("Sus datos quedaron actualizados.\n\nSi cambió el usuario, la próxima vez ingrese con el nuevo.");
    } catch (err) { mostrarError(err.message); }
  });
  document.getElementById("vc-guardar").addEventListener("click", async () => {
    const datos = leerClaveForm("vc");
    if (!datos) return;
    try {
      await api("/api/vendedor/clave", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(datos),
      });
      alert("Contraseña actualizada.");
      limpiarClaveForm("vc");
    } catch (err) { mostrarError(err.message); }
  });
}

// ── PERFIL ADMIN (su cartera = sus clientes + los de sus vendedores) ────────
async function vistaAdminResumen() {
  setTitulo("Mi resumen", SESION.nombre || "");
  const cont = document.getElementById("contenido");
  cont.innerHTML = '<div class="cargando">Cargando…</div>';
  const [r, cta] = await Promise.all([
    api(`/api/admin/resumen?periodo=${periodoDe("admin_resumen")}`), api("/api/admin/cuenta")]);
  cont.innerHTML = `
    ${chipsPeriodoHtml("admin_resumen")}
    <div class="kpi-grid">
      <div class="card"><div class="card-titulo">Vendedores</div>
        <div class="card-valor">${r.n_vendedores}</div></div>
      <div class="card"><div class="card-titulo">Clientes</div>
        <div class="card-valor">${r.n_clientes}</div></div>
      <!-- Estos dos SÍ dependen del período elegido arriba; los de abajo no,
           porque son saldos acumulados y no movimiento del día. -->
      <div class="card"><div class="card-titulo">Tickets</div>
        <div class="card-valor" style="color:#93C5FD">${dato(r.n_tickets)}</div></div>
      <div class="card"><div class="card-titulo">Apostado</div>
        <div class="card-valor" style="color:#FBBF24">${dato(r.apostado_fmt)}</div></div>
    </div>
    <div class="card">
      <div class="card-titulo">Tu comisión</div>
      <div class="card-valor" style="color:#4ADE80">${dato(r.mi_comision_fmt)}</div>
      <div class="card-sub">Lo que te queda a ti después de la parte del Superadmin.</div>
    </div>
    <div class="card">
      <div class="card-titulo">Deuda de tu cartera</div>
      <div class="card-valor" style="color:${r.deuda_cartera > 0 ? '#FBBF24' : '#4ADE80'}">${dato(r.deuda_cartera_fmt)}</div>
      <div class="card-sub">Suma de lo que deben todos los clientes de tu cartera, en vivo.</div>
    </div>
    <div class="card">
      <div class="card-titulo">Yo debo al Superadmin</div>
      <div class="card-valor" style="color:${cta.debo_superadmin > 0 ? '#FBBF24' : '#4ADE80'}">${dato(cta.debo_superadmin_fmt)}</div>
    </div>
    <button class="btn btn-verde" id="adm-pago-cli" style="margin-bottom:8px">💵 Reportar pago de un cliente</button>
    <button class="btn btn-ambar" id="adm-pago-super" style="margin-bottom:10px">💸 Reportar pago al Superadmin</button>
    <div id="adm-pago-form"></div>`;
  const slot = document.getElementById("adm-pago-form");
  document.getElementById("adm-pago-cli").addEventListener("click", async () => {
    const cartera = await api("/api/admin/cartera");
    const clientes = (cartera.clientes || []).map(c => ({ id: c.id, nombre: c.nombre, debe_fmt: c.deuda_fmt }));
    flujoPagoCliente(slot, clientes, (cid) => `/api/admin/clientes/${cid}/pago`, vistaAdminResumen);
  });
  document.getElementById("adm-pago-super").addEventListener("click", () => {
    flujoPagoSuperior(slot, cta.debo_superadmin, "Reportar pago al Superadmin", "/api/admin/entregas_declarar", vistaAdminResumen);
  });

  // Los mismos cinco cortes de tiempo del panel de la computadora.
  activarChipsPeriodo("admin_resumen", () => vistaAdminResumen());
}
async function vistaAdminCartera() {
  setTitulo("Mi cartera", SESION.nombre || "");
  const cont = document.getElementById("contenido");
  cont.innerHTML = '<div class="cargando">Cargando…</div>';
  const r = await api("/api/admin/cartera");
  const esc = (s) => (s || "").replace(/"/g, "&quot;");
  const vends = (r.vendedores || []).map(v =>
    `<div class="fila" data-vid="${v.id}" data-nombre="${esc(v.nombre)}" style="cursor:pointer">` +
    `<span>🤝 ${v.nombre}</span><span class="card-sub">${v.n_clientes} cliente(s) ›</span></div>`
  ).join("") || `<div class="vacio">Aún no tienes vendedores.</div>`;
  const clis = (r.clientes || []).map(c =>
    `<div class="fila" data-cid="${c.id}" style="cursor:pointer"><span>🏇 ${c.nombre}${c.directo ? ' <span class="card-sub">(directo)</span>' : ''}</span>` +
    `<span style="color:${c.deuda > 0 ? '#FCA5A5' : '#4ADE80'}">debe ${c.deuda_fmt} ›</span></div>`
  ).join("") || `<div class="vacio">Tu cartera está vacía por ahora.</div>`;
  cont.innerHTML = `
    <button class="btn btn-verde" id="adm-agregar" style="margin-bottom:10px">➕ Agregar</button>
    <div class="card"><div class="card-titulo">Mis vendedores</div>${vends}</div>
    <div class="card"><div class="card-titulo">Clientes de mi cartera</div>${clis}</div>`;
  document.getElementById("adm-agregar").addEventListener("click", () => abrirAgregarAdmin(vistaAdminCartera));
  cont.querySelectorAll(".fila[data-cid]").forEach(el =>
    el.addEventListener("click", () => abrirDetalleCliente(Number(el.dataset.cid), vistaAdminCartera)));
  cont.querySelectorAll(".fila[data-vid]").forEach(el =>
    el.addEventListener("click", () => abrirDetalleVendedor(Number(el.dataset.vid), vistaAdminCartera)));
}

// ── Admin · Agregar (Cliente directo / Vendedor de su equipo) ─────────────────
function abrirAgregarAdmin(alTerminar) {
  const cont = document.getElementById("contenido");
  const card = document.createElement("div");
  card.className = "card";
  card.innerHTML = `
    <div class="card-titulo">¿Qué quieres agregar?</div>
    <button class="btn btn-verde" id="ag-cli" style="margin-bottom:8px">🏇 Nuevo cliente (directo mío)</button>
    <button class="btn" id="ag-vend" style="margin-bottom:8px">🤝 Nuevo vendedor de mi equipo</button>
    <button class="btn btn-secundario" id="ag-cancel">Cancelar</button>`;
  cont.prepend(card);
  card.scrollIntoView({ behavior: "smooth", block: "start" });
  document.getElementById("ag-cancel").addEventListener("click", () => card.remove());
  document.getElementById("ag-cli").addEventListener("click", () => { card.remove(); abrirFormNuevoClienteAdmin(alTerminar); });
  document.getElementById("ag-vend").addEventListener("click", () => { card.remove(); abrirFormNuevoVendedorAdmin(alTerminar); });
}

function abrirFormNuevoClienteAdmin(alTerminar) {
  const cont = document.getElementById("contenido");
  const card = document.createElement("div");
  card.className = "card";
  card.innerHTML = `
    <div class="card-titulo">Nuevo cliente (directo mío)</div>
    ${campoHtml("nca-usuario", "Usuario (login)")}
    ${campoHtml("nca-password", "Contraseña")}
    ${campoHtml("nca-nombre_negocio", "Nombre del local")}
    ${campoHtml("nca-nombre", "Nombre")}
    ${campoHtml("nca-apellido", "Apellido")}
    ${campoHtml("nca-pais", "País")}
    ${campoDiaHtml("nca-dia_cobro", -1)}
    ${campoHtml("nca-email", "Email")}
    <div class="acciones-ticket">
      <button class="btn btn-verde" id="nca-crear">Crear cliente</button>
      <button class="btn btn-secundario" id="nca-cancelar">Cancelar</button>
    </div>`;
  cont.prepend(card);
  card.scrollIntoView({ behavior: "smooth", block: "start" });
  document.getElementById("nca-cancelar").addEventListener("click", () => card.remove());
  document.getElementById("nca-crear").addEventListener("click", async () => {
    const v = (id) => document.getElementById(id).value.trim();
    try {
      await api("/api/admin/clientes", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          usuario: v("nca-usuario"), password: v("nca-password"),
          nombre_negocio: v("nca-nombre_negocio"), nombre: v("nca-nombre"), apellido: v("nca-apellido"),
          pais: v("nca-pais"), dia_cobro: Number(v("nca-dia_cobro")),
          num_cajas: 3, email: v("nca-email"),
        }),
      });
      alert("Cliente creado.\nEntrégale su código desde «Códigos por local» en el detalle del cliente.");
      card.remove();
      if (alTerminar) alTerminar();
    } catch (err) { mostrarError(err.message); }
  });
}

function abrirFormNuevoVendedorAdmin(alTerminar) {
  const cont = document.getElementById("contenido");
  const card = document.createElement("div");
  card.className = "card";
  card.innerHTML = `
    <div class="card-titulo">Nuevo vendedor de mi equipo</div>
    ${campoHtml("nva-usuario", "Usuario (login)")}
    ${campoHtml("nva-password", "Contraseña")}
    ${campoHtml("nva-nombre", "Nombre")}
    ${campoHtml("nva-apellido", "Apellido")}
    ${campoHtml("nva-pais", "País")}
    ${campoHtml("nva-telefono", "Teléfono")}
    ${campoHtml("nva-email", "Email")}
    <div class="acciones-ticket">
      <button class="btn btn-verde" id="nva-crear">Crear vendedor</button>
      <button class="btn btn-secundario" id="nva-cancelar">Cancelar</button>
    </div>`;
  cont.prepend(card);
  card.scrollIntoView({ behavior: "smooth", block: "start" });
  document.getElementById("nva-cancelar").addEventListener("click", () => card.remove());
  document.getElementById("nva-crear").addEventListener("click", async () => {
    const v = (id) => document.getElementById(id).value.trim();
    try {
      await api("/api/admin/vendedores", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          tipo: "vendedor", usuario: v("nva-usuario"), password: v("nva-password"),
          nombre: v("nva-nombre"), apellido: v("nva-apellido"), pais: v("nva-pais"),
          telefono: v("nva-telefono"), email: v("nva-email"),
        }),
      });
      alert("Vendedor creado. Ya cuelga de tu equipo.");
      card.remove();
      if (alTerminar) alTerminar();
    } catch (err) { mostrarError(err.message); }
  });
}

async function vistaAdminCuenta() {
  setTitulo("Mi cuenta", "Admin");
  const cont = document.getElementById("contenido");
  cont.innerHTML = `<div class="card"><div class="card-titulo">Seguridad</div>${formClaveHtml("ac")}</div>`
    + tarjetaTelegramHtml();
  activarTarjetaTelegram();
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
  setTitulo("Pagos", "Admin");
  const cont = document.getElementById("contenido");
  cont.innerHTML = '<div class="cargando">Cargando…</div>';
  const cta = await api("/api/admin/cuenta");
  cont.innerHTML = `
    <div class="kpi-grid">
      <div class="card"><div class="card-titulo">Por cobrar a clientes</div>
        <div class="card-valor">${cta.por_cobrar_fmt}</div></div>
      <div class="card"><div class="card-titulo">Me deben mis vendedores</div>
        <div class="card-valor">${cta.me_deben_vendedores_fmt}</div></div>
      <div class="card"><div class="card-titulo">Yo debo al Superadmin</div>
        <div class="card-valor" style="color:${cta.debo_superadmin > 0 ? '#FBBF24' : '#4ADE80'}">${dato(cta.debo_superadmin_fmt)}</div></div>
    </div>
    <div class="card">
      <div class="card-titulo">⏳ Pagos de mis vendedores por confirmar</div>
      <div class="card-sub">Confirma solo si el monto coincide con lo que recibiste.</div>
      <div id="ap-confirmar"><div class="cargando">Cargando…</div></div>
    </div>
    <div class="card">
      <div class="card-titulo">💸 Reportar mi pago al Superadmin</div>
      <div id="ap-form"></div>
      <button class="btn btn-verde" id="ap-declarar" style="margin-top:6px">Reportar pago</button>
      <div class="card-sub" style="margin-top:6px">Queda pendiente hasta que el Superadmin lo confirme.</div>
    </div>
    <div class="card">
      <div class="card-titulo">Historial de mis pagos al Superadmin</div>
      <div id="ap-mispagos"><div class="cargando">Cargando…</div></div>
    </div>`;

  document.getElementById("ap-form").innerHTML = `
    ${campoHtml("ap-monto", "Monto", cta.debo_superadmin || "", "number")}
    <div class="campo"><label>Medio de pago</label>
      <input type="text" id="ap-medio" list="medios-pago-sugeridos" placeholder="Efectivo, transferencia…" autocomplete="off">
      <datalist id="medios-pago-sugeridos">${MEDIOS_PAGO_SUGERIDOS.map(m => `<option value="${m}"></option>`).join("")}</datalist>
    </div>
    ${campoHtml("ap-nota", "Nota (opcional)")}`;

  document.getElementById("ap-declarar").addEventListener("click", async () => {
    const v = (id) => document.getElementById(id).value.trim();
    const monto = Number(v("ap-monto") || 0);
    if (monto <= 0) { mostrarError("Ingrese el monto."); return; }
    try {
      await api("/api/admin/entregas_declarar", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ monto, medio_pago: v("ap-medio"), nota: v("ap-nota") }),
      });
      alert("Pago reportado. Queda pendiente hasta que el Superadmin lo confirme.");
      await vistaAdminPagos();
    } catch (err) { mostrarError(err.message); }
  });

  const e = await api("/api/admin/entregas");
  const cslot = document.getElementById("ap-confirmar");
  if (!e.por_confirmar.length) {
    cslot.innerHTML = '<div class="card-sub">Nada por confirmar por ahora.</div>';
  } else {
    cslot.innerHTML = e.por_confirmar.map(x => `
      <div class="fila" data-eid="${x.id}">
        <div class="fila-izq">
          <div class="fila-nombre">${x.vendedor} · ${x.monto_fmt}</div>
          <div class="fila-detalle">${x.fecha}${x.medio_pago ? " · " + x.medio_pago : ""}${x.nota ? " · " + x.nota : ""}</div>
        </div>
        <div class="acciones-ticket">
          <button class="btn btn-verde" data-a="conf">✓ Confirmar</button>
          <button class="btn btn-secundario" data-a="rech">✕</button>
        </div>
      </div>`).join("");
    cslot.querySelectorAll(".fila[data-eid]").forEach(f => {
      const eid = Number(f.dataset.eid);
      const conf = async (ok) => {
        try {
          await api(`/api/admin/entregas/${eid}/confirmar`, {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ confirmada: ok }),
          });
          await vistaAdminPagos();
        } catch (err) { mostrarError(err.message); }
      };
      f.querySelector('[data-a="conf"]').addEventListener("click", () => conf(true));
      f.querySelector('[data-a="rech"]').addEventListener("click", () => conf(false));
    });
  }
  const mslot = document.getElementById("ap-mispagos");
  const chip = { declarada: '<span class="chip chip-ambar">PENDIENTE</span>',
                 confirmada: '<span class="chip chip-verde">CONFIRMADA</span>',
                 rechazada: '<span class="chip chip-rojo">RECHAZADA</span>' };
  if (!e.mis_pagos.length) {
    mslot.innerHTML = '<div class="card-sub">Sin pagos registrados.</div>';
  } else {
    mslot.innerHTML = e.mis_pagos.map(x => `
      <div class="fila">
        <div class="fila-izq"><div class="fila-nombre">${x.monto_fmt}</div>
          <div class="fila-detalle">${x.fecha}${x.medio_pago ? " · " + x.medio_pago : ""}</div></div>
        ${chip[x.estado] || ""}
      </div>`).join("");
  }
}

const RENDER = {
  resumen: vistaResumen, historial: vistaHistorial, carreras: vistaCarreras, cierres: vistaCierres,
  cajeros: vistaCajeros, cuenta: vistaCuenta, hipodromos: vistaHipodromos,
  config: vistaConfig, soporte: vistaSoporte,
  sa_resumen: vistaSAResumen, sa_soporte: vistaSASoporte, sa_cobranza: vistaSACobranza,
  sa_clientes: vistaSAClientes, sa_vendedores: vistaSAVendedores, sa_salud: vistaSASalud,
  sa_notificaciones: vistaSANotificaciones, sa_cuenta: vistaSACuenta, sa_pagos: vistaSAPagos,
  vend_resumen: vistaVendResumen, vend_clientes: vistaVendClientes,
  vend_agregar: vistaVendAgregar, vend_cuenta: vistaVendCuenta,
  vend_pagos: vistaVendPagos,
  admin_resumen: vistaAdminResumen, admin_cartera: vistaAdminCartera,
  admin_pagos: vistaAdminPagos, admin_cuenta: vistaAdminCuenta,
};

// ── Arranque ──────────────────────────────────────────────────────────────
if (SESION) entrarApp();
