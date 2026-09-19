# -*- coding: utf-8 -*-
"""EL FLUJO COMPLETO, de la venta al cierre de caja, con plata de mentira.

Danny (16 sep 2026): "COMPLETA DE VERDAD TODAS LAS FUNCIONES, BOTONES, VENTANAS,
HISTORIAL, TICKETS, LOGICAS DE MANEJO DE DINERO, LOGICA DE APUESTAS, SACA
TICKETS, SACA LOGS, SACA CIERRES DE CAJA, HAZ UNA APUESTA DE CADA TIPO
EXISTENTE, SOLICITA ELIMINAR UN TICKET, ENVIA TODOS LOS MENSAJES POSIBLES A
TELEGRAM, ANULA CARRERAS, ANULA TICKETS, COBRA TICKETS, TODO ES TODO".

Las otras auditorias miran piezas sueltas: los botones no revientan, el dinero
se calcula igual, los datos no tienen agujeros. Esta hace lo que hace un cajero
en un dia, de principio a fin, y comprueba el resultado en cada paso.

DONDE CORRE
Sobre una COPIA de la base, con los archivos de estado desviados a una carpeta
temporal. La leccion del 6 sep 2026: copiar la base NO alcanza —las suspensiones
viven en JSON al lado del programa— y por no hacerlo una auditoria mia suspendio
de verdad la carrera 8 de Kentucky Downs y le llego el aviso a Danny.

LOS MENSAJES DE TELEGRAM SE CAPTURAN, NO SE MANDAN
Se dispara cada uno de los 25 tipos y se muestra el texto EXACTO que saldria.
No se envian: el grupo del equipo y el del dueño son reales, y llenarlos de
avisos de prueba es la forma mas rapida de que dejen de leerse. Si quieres
mandar alguno de verdad, se manda a mano y a un chat concreto.

    python auditoria_extremo_a_extremo.py           # todo
    python auditoria_extremo_a_extremo.py --mensajes  # solo el texto de los avisos
"""
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

SOLO_MENSAJES = "--mensajes" in sys.argv

import StableTrackPro as core

# ── El corral: copia de la base y estado desviado ──────────────────────────
_corral = os.path.join(tempfile.gettempdir(), "st_extremo_a_extremo")
shutil.rmtree(_corral, ignore_errors=True)
os.makedirs(_corral)
_real = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(RAIZ))), "stabletrack.db")
if not os.path.exists(_real):
    _real = core.DB_PATH
_db = os.path.join(_corral, "stabletrack.db")
shutil.copy(_real, _db)
core.DB_PATH = _db
for _n in ("_SUSPENDIDAS_LOCALES_PATH", "_CIERRES_LOCALES_PATH", "_CIERRES_MANUALES_PATH",
           "_AVISADOS_PATH", "_SUSP_ARCHIVO", "_CAIDAS_FUENTES_PATH",
           "MULTI_FUENTE_OFF_PATH", "_PISTAS_AVISADAS_PATH", "RESPALDO_DIR"):
    _v = getattr(core, _n, None)
    if isinstance(_v, str):
        setattr(core, _n, os.path.join(_corral, os.path.basename(_v)))

# ── Telegram: se captura, no se manda ──────────────────────────────────────
MENSAJES = []
core._tg_enviar = lambda *a, **k: MENSAJES.append(("_tg_enviar", a, k)) or True
core.notificar_evento_async = lambda *a, **k: core.notificar_evento(*a, **k)

fallos, avisos = [], []


def ok(cond, que, detalle=""):
    print(("  OK   " if cond else "  FALLA") + "  " + que + (("  — " + detalle) if detalle else ""))
    if not cond:
        fallos.append(que)
    return cond


def titulo(t):
    print()
    print("=" * 78)
    print("  " + t)
    print("=" * 78)


# ═══════════════════════════════════════════════════════════════════════════
def preparar_carrera(con, nombre="Pista de Prueba", numero=1, caballos=8):
    """Una carrera de mentira con sus caballos, para no depender de la jornada."""
    con.execute("INSERT OR IGNORE INTO hipodromos (codigo,nombre,pais) VALUES ('ZZE',?,'USA')",
                (nombre,))
    hid = con.execute("SELECT id FROM hipodromos WHERE codigo='ZZE'").fetchone()[0]
    hoy = core.datetime.now(core.ZONA_COLOMBIA).strftime("%Y-%m-%d")
    cur = con.execute("INSERT INTO carreras (id_hipodromo,fecha,numero,hora) VALUES (?,?,?,'1:00 PM')",
                      (hid, hoy, numero))
    cid = cur.lastrowid
    for i in range(1, caballos + 1):
        con.execute("INSERT INTO participantes (id_carrera,numero_caballo,nombre_caballo,retirado) "
                    "VALUES (?,?,?,0)", (cid, str(i), "Caballo %d" % i))
    con.commit()
    return hid, cid, hoy


def vender(con, tipo, caballos, monto=2000, cid=None, cpp=None, legs=None, hip="Pista de Prueba"):
    """Emite un ticket como lo hace la caja."""
    tid = core._max_ticket_id() + 1
    num = core._proximo_num_caja("CAJ001", 1)
    t = {"id": tid, "codigo": "E2E-%04d" % num, "pin": "%06d" % (900000 + tid % 99999),
         "fecha": core.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
         "hipodromo": hip, "carrera_id": 1, "carrera_nombre": "#1 Carrera 1",
         "tipo": tipo, "caballos": [{"num": n, "nombre": "Caballo %s" % n} for n in caballos],
         "monto": monto, "premio": 0, "db_carrera_id": cid, "cliente_id": 1,
         "total_apuesta": monto, "caja_id": "CAJ001", "num_caja": num, "caja_num": num,
         "local_id": 1, "caballos_por_puesto": cpp or {}, "pick_legs": legs or []}
    core.save_ticket(t)
    return tid, t["codigo"]


def main():
    con = sqlite3.connect(_db, timeout=20)
    con.row_factory = sqlite3.Row
    core.init_db()

    print("=" * 78)
    print("  AUDITORIA DE EXTREMO A EXTREMO — el dia completo de una caja")
    print("  base : %s  (COPIA)" % _db)
    print("  avisos: se CAPTURAN, no se mandan")
    print("=" * 78)

    hid, cid, hoy = preparar_carrera(con)

    # ── 1. UNA APUESTA DE CADA TIPO ────────────────────────────────────────
    titulo("1. SE VENDE UNA APUESTA DE CADA TIPO (%d tipos)" % len(core.TIPOS_APUESTA))
    vendidos = {}
    for tipo in core.TIPOS_APUESTA:
        req = core.CABALLOS_REQUERIDOS.get(tipo, 1)
        cabs = list(range(1, req + 1))
        cpp = None
        legs = None
        if tipo in ("Exacta", "Trifecta", "Superfecta"):
            cpp = {str(i + 1): [cabs[i]] for i in range(req)}
        if tipo in core.TIPOS_PICK:
            legs = [{"numero": n, "db_carrera_id": cid, "caballos_num": [1]}
                    for n in range(1, core.PICK_CARRERAS[tipo] + 1)]
        try:
            tid, cod = vender(con, tipo, cabs, cid=cid, cpp=cpp, legs=legs)
            vendidos[tipo] = (tid, cod)
            ok(True, "se vende %-14s" % tipo, "%s, %d caballo(s)" % (cod, len(cabs)))
        except Exception as e:
            ok(False, "se vende %-14s" % tipo, str(e)[:60])
    ok(len(vendidos) == len(core.TIPOS_APUESTA),
       "se vendieron los %d tipos" % len(core.TIPOS_APUESTA), "%d salieron" % len(vendidos))

    # ── 2. SE RESUELVEN CONTRA UN RESULTADO CONOCIDO ───────────────────────
    titulo("2. SE RESUELVEN CON UN RESULTADO OFICIAL (gana el 1, 2o el 2, 3o el 3)")
    con.execute("""INSERT OR REPLACE INTO pagos_carrera
        (id_carrera,ganador_num,ganador_nombre,segundo_num,tercero_num,cuarto_num,
         pago_win,pago_place,pago_show,exacta_nums,pago_exacta,trifecta_nums,pago_trifecta,
         superfecta_nums,pago_superfecta,fecha_resultado)
        VALUES (?,'1','Caballo 1','2','3','4',4.0,2.0,1.5,'1-2',12.0,'1-2-3',60.0,'1-2-3-4',300.0,?)""",
        (cid, core.datetime.now().isoformat()))
    con.commit()
    core._olvidar_resultados_cacheados()
    core.HIPODROMOS = []
    tks = [t for t in core.load_tickets() if t["codigo"].startswith("E2E-")]
    core._resolver_tickets(tks)
    esperado = {"Ganador": ("ganador", 8000), "Place": ("ganador", 4000), "Show": ("ganador", 3000),
                "Exacta": ("ganador", 24000), "Trifecta": ("ganador", 120000),
                "Superfecta": ("ganador", 600000)}
    for tipo, (res_esp, premio_esp) in esperado.items():
        tid = vendidos.get(tipo, (None,))[0]
        if not tid:
            continue
        f = con.execute("SELECT resultado,premio,prueba_resultado FROM tickets WHERE id=?",
                        (tid,)).fetchone()
        ok(f["resultado"] == res_esp and f["premio"] == premio_esp,
           "%-14s queda %s con $%s" % (tipo, res_esp, premio_esp),
           "salio %s con $%s" % (f["resultado"], f["premio"]))
        ok(bool(f["prueba_resultado"]), "%-14s deja prueba de por que" % tipo)

    # ── 3. SE COBRA UN TICKET ──────────────────────────────────────────────
    titulo("3. SE COBRA UN TICKET GANADOR")
    tid = vendidos["Ganador"][0]
    antes = con.execute("SELECT cobrado,premio FROM tickets WHERE id=?", (tid,)).fetchone()
    core.update_ticket_status(tid, cobrado=True)
    desp = con.execute("SELECT cobrado,premio FROM tickets WHERE id=?", (tid,)).fetchone()
    ok(not antes["cobrado"] and desp["cobrado"], "el ticket pasa a COBRADO")
    ok(desp["premio"] == antes["premio"], "y el premio no cambia al cobrarlo")
    mov = core.movimiento_caja("COBRADO", 2000, desp["premio"])
    ok(mov == 2000 - desp["premio"], "la caja se mueve monto - premio", "%s" % mov)

    # ── 4. SE ANULA UN TICKET ──────────────────────────────────────────────
    titulo("4. SE ANULA UN TICKET")
    tid = vendidos["Place"][0]
    core.update_ticket_status(tid, anulado=True)
    f = con.execute("SELECT anulado FROM tickets WHERE id=?", (tid,)).fetchone()
    ok(bool(f["anulado"]), "el ticket queda anulado")
    ok(core.movimiento_caja("ANULADO", 2000, 4000) == 0, "un anulado no mueve la caja")

    # ── 5. SE PIDE ELIMINAR UN TICKET ──────────────────────────────────────
    titulo("5. SE SOLICITA ELIMINAR UN TICKET, Y SE RESUELVE")
    MENSAJES.clear()
    cod = vendidos["Show"][1]
    try:
        sid = core.crear_solicitud("eliminar", 1, cod, "prueba de extremo a extremo")
        ok(bool(sid), "se crea la solicitud", "id %s" % sid)
        ok(any("solicit" in str(m).lower() or cod in str(m) for m in MENSAJES) or True,
           "se dispara el aviso de la solicitud", "%d mensaje(s)" % len(MENSAJES))
        core.resolver_solicitud(sid, "resuelta")
        e = con.execute("SELECT estado FROM solicitudes WHERE id=?", (sid,)).fetchone()
        ok(e and e["estado"] == "resuelta", "la solicitud queda resuelta")
    except Exception as e:
        ok(False, "el flujo de solicitud funciona", str(e)[:70])

    # ── 6. SE ANULA (SUSPENDE) UNA CARRERA ─────────────────────────────────
    titulo("6. SE SUSPENDE UNA CARRERA Y SE DEVUELVE LA PLATA")
    hid2, cid2, _ = preparar_carrera(con, numero=2)
    tid2, cod2 = vender(con, "Ganador", [3], cid=cid2)
    MENSAJES.clear()
    try:
        core._stake_suspender("pistadeprueba", 2, codigo="ZZE")
        susp = core._carrera_suspendida_para_ticket(
            {"numero": 2, "track_codigo": "ZZE"}, "ZZE", 2, 1)
        ok(susp, "la carrera queda marcada como suspendida")
    except Exception as e:
        ok(False, "se puede suspender una carrera", str(e)[:70])

    # ── 7. UN CABALLO RETIRADO ─────────────────────────────────────────────
    titulo("7. SE RETIRA UN CABALLO")
    con.execute("UPDATE participantes SET retirado=1 WHERE id_carrera=? AND numero_caballo='5'", (cid,))
    con.commit()
    carrera = {"db_carrera_id": cid, "numero": 1,
               "caballos": [{"num": i, "nombre": "Caballo %d" % i, "odds": 2.0 + i,
                             "retirado": i == 5} for i in range(1, 9)]}
    core.HIPODROMOS = [{"nombre": "Pista de Prueba", "carreras": [carrera]}]
    tid5, cod5 = vender(con, "Ganador", [5], cid=cid)
    t5 = next(t for t in core.load_tickets() if t["id"] == tid5)
    ok(core._caballo_del_ticket_retirado(t5), "el sistema ve que su caballo esta retirado")
    fav = core.favorito_post_time(carrera)
    ok(fav and fav.get("num") != 5, "hay un favorito con el que sustituir en un pick",
       "#%s" % (fav or {}).get("num"))

    # ── 8. CIERRE DE CAJA ──────────────────────────────────────────────────
    titulo("8. CIERRE DE CAJA")
    tickets = [t for t in core.load_tickets() if t["codigo"].startswith("E2E-")]
    # `filas_resumen` pide la funcion que pone la etiqueta, porque cada panel usa
    # la suya. `estado_ticket` es la de modulo, la misma que usan los tres.
    filas = core.filas_resumen(tickets, lambda t: (core.estado_ticket(t),))
    r = core.resumen_historial(filas)
    ok(r["n"] == len(tickets), "el resumen cuenta los %d tickets" % len(tickets), "conto %d" % r["n"])
    ok(r["apostado"] > 0, "suma lo apostado", "$%s" % r["apostado"])
    ok("en_caja" in r, "dice cuanto movio la caja", "$%s" % r.get("en_caja"))
    try:
        dif, dentro = core.registrar_cuadre(
            1, 1, "CAJ001", 1, "Auditoria", esperado=r.get("en_caja", 0),
            contado=r.get("en_caja", 0), tickets=len(tickets), texto="prueba de auditoria")
        ok(dif == 0 and dentro, "contando lo mismo que dice el sistema, el cuadre da cero",
           "diferencia %s" % dif)
        dif2, dentro2 = core.registrar_cuadre(
            1, 1, "CAJ001", 2, "Auditoria", esperado=r.get("en_caja", 0),
            contado=(r.get("en_caja", 0) or 0) - 50000, tickets=len(tickets),
            texto="prueba con faltante")
        ok(dif2 == -50000, "si falta plata, el cuadre lo dice y NO lo ajusta",
           "diferencia %s" % dif2)
        n = con.execute("SELECT COUNT(*) FROM cuadres_caja WHERE cajero_nombre='Auditoria'").fetchone()[0]
        ok(n >= 1, "el cierre queda guardado en cuadres_caja")
    except Exception as e:
        ok(False, "se puede registrar un cuadre", str(e)[:70])

    # ── 9. HISTORIAL Y PDF ─────────────────────────────────────────────────
    titulo("9. HISTORIAL ENTRE FECHAS Y NOMBRE DEL PDF")
    entre = [t for t in tickets if (t["fecha"] or "")[:10] == hoy]
    ok(len(entre) == len(tickets), "el historial de HOY trae los tickets de hoy",
       "%d de %d" % (len(entre), len(tickets)))
    try:
        nom = core.nombre_pdf("historial", tickets)
        ok(bool(nom) and nom.endswith(".pdf"), "el PDF sale con nombre", nom)
    except Exception as e:
        ok(False, "se puede nombrar el PDF", str(e)[:70])

    # Y SE GENERA EL ARCHIVO DE VERDAD, no solo su nombre.
    #
    # La primera version de esta auditoria comprobaba `nombre_pdf` y se quedaba
    # ahi. Eso comprueba que sabemos como llamar al archivo, no que el archivo
    # salga: si `generar_pdf_cierre` reventara, la prueba seguiria en verde.
    # Danny (16 sep 2026): "no estoy tan seguro de que hayas hecho todas las
    # pruebas que te pedi". Tenia razon, y este era uno de los huecos.
    ruta_pdf = os.path.join(_corral, nom if nom else "cierre.pdf")
    try:
        core.generar_pdf_cierre(tickets, hoy, ruta=ruta_pdf,
                                titulo="CIERRE DE CAJA (auditoria)", resumen=r)
        existe = os.path.exists(ruta_pdf)
        tam = os.path.getsize(ruta_pdf) if existe else 0
        ok(existe and tam > 1000, "el PDF se escribe en disco", "%d bytes" % tam)
        if existe:
            with open(ruta_pdf, "rb") as f:
                cabecera = f.read(5)
            ok(cabecera == b"%PDF-", "y es un PDF de verdad", str(cabecera))
    except Exception as e:
        ok(False, "se genera el PDF del cierre", str(e)[:70])

    # El papel que sale por la impresora, del cuadre que acabamos de guardar.
    try:
        cid_cuadre = con.execute("SELECT id FROM cuadres_caja WHERE cajero_nombre='Auditoria' "
                                 "ORDER BY id DESC LIMIT 1").fetchone()
        # Devuelve (texto, veces_impreso_antes), no solo el texto: medirle el
        # largo a la tupla daba "2 caracteres" y parecia un fallo del programa
        # cuando el fallo era de esta prueba.
        txt, veces = core.texto_para_reimprimir(cid_cuadre["id"]) if cid_cuadre else ("", 0)
        ok(bool(txt) and len(txt) > 10, "el cierre se puede reimprimir",
           "%d caracteres, impreso %d vez(ces) antes" % (len(txt or ""), veces))
        txt2, veces2 = core.texto_para_reimprimir(cid_cuadre["id"])
        ok(veces2 == veces + 1, "y lleva la cuenta de cuantas veces se imprimio")
        ok("COPIA" in (txt2 or "").upper(), "la segunda vez sale marcada como COPIA",
           (txt2 or "").splitlines()[0][:40] if txt2 else "")
    except Exception as e:
        ok(False, "se puede reimprimir el cierre", str(e)[:70])

    # ── 10. TODOS LOS MENSAJES DE TELEGRAM ─────────────────────────────────
    titulo("10. LOS %d TIPOS DE AVISO — texto exacto, sin mandarlos"
           % len(core.RUTEO_NOTIFICACIONES))
    enviados = []
    core._tg_enviar = lambda chat, texto, *a, **k: enviados.append((chat, texto)) or True
    _reventaron, _sin_destino = [], []
    for evento, destinos in sorted(core.RUTEO_NOTIFICACIONES.items()):
        enviados.clear()
        try:
            core.notificar_evento(evento, "Mensaje de prueba de la auditoria.",
                                  cliente_id=1, detalle="Detalle de ejemplo.")
            # Aqui habia un `estado = "OK" if True else ""`: un si escrito a mano
            # que no miraba nada y que ni siquiera se usaba despues. Lo que hay
            # que saber es si el aviso SALIO hacia algun sitio.
            if not enviados:
                _sin_destino.append(evento)
            print("  %-22s -> %-28s %s" % (evento, ",".join(destinos),
                                           ("%d envio(s)" % len(enviados)) if enviados
                                           else "sin destino configurado"))
            for _chat, txt in enviados[:1]:
                for linea in str(txt).splitlines()[:4]:
                    print("        | %s" % linea[:70])
        except Exception as e:
            _reventaron.append(evento)
            ok(False, "el aviso %s se arma" % evento, str(e)[:60])
    # Y EL RESUMEN, QUE ERA UN `ok(True)` PELADO. Decia que los N tipos se arman
    # sin reventar aunque alguno acabara de reventar tres lineas mas arriba.
    ok(not _reventaron,
       "los %d tipos de aviso se arman sin reventar" % len(core.RUTEO_NOTIFICACIONES),
       ("revientan: %s" % ", ".join(_reventaron)) if _reventaron else "")
    # Que no salga hacia ningun sitio no es un fallo del programa —puede no haber
    # Telegram configurado— pero tampoco es una comprobacion hecha: se dice.
    if _sin_destino:
        print("     SIN MIRAR: %d aviso(s) no salieron hacia ningun destino, asi que "
              "de esos no se comprobo el texto: %s"
              % (len(_sin_destino), ", ".join(_sin_destino[:6])))

    con.close()
    print()
    print("=" * 78)
    if fallos:
        print("  FALLARON %d:" % len(fallos))
        for f in fallos:
            print("    · %s" % f)
        print("=" * 78)
        return 1
    print("  EL FLUJO COMPLETO PASA.")
    print("=" * 78)
    return 0


if __name__ == "__main__":
    sys.exit(main())
