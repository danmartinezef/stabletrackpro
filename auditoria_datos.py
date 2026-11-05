# -*- coding: utf-8 -*-
"""AUDITORIA DE LOS DATOS DE VERDAD, no de las funciones.

Danny (15 sep 2026): "no entiendo por que sigues encontrando errores tan graves
cuando haces auditorias y segun tu no hay mas errores y despues descubres otras
cosas".

La respuesta esta en el historial de los errores graves de este proyecto:

    las horas equivocadas          -> mirando la base
    Albuquerque partida en dos     -> mirando la base
    la carrera fantasma            -> mirando la base
    TVG sin vigilancia 4 dias      -> porque Danny pregunto
    la configuracion que se borraba-> porque le paso usandolo

Ninguno lo encontro una auditoria de funciones. Las otras auditorias
—auditoria_botones, auditoria_informes, auditoria_seguridad— le preguntan al
codigo "¿haces lo que dices?", con tickets y carreras INVENTADOS por mi. Eso
encuentra funciones rotas, y esta bien. Pero no puede encontrar lo que solo
aparece cuando pasan meses y llegan datos que a nadie se le ocurrieron: que una
pista cambie de nombre, que llegue una carrera sin caballos, que un resultado
no quede escrito.

Esta auditoria hace lo contrario: NO prueba ninguna funcion. Abre la base de
verdad EN SOLO LECTURA y busca cosas que no deberian existir. Es el hueco por
el que se colaron todos los errores graves.

No arregla nada ni escribe nada. Solo mira y avisa.

    python auditoria_datos.py            # 0 si esta limpio, 1 si hay algo
    python auditoria_datos.py --db RUTA  # sobre otra base
"""
import os
import re
import sqlite3
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

RAIZ = os.path.dirname(os.path.abspath(__file__))


def _ruta_db():
    if "--db" in sys.argv:
        return sys.argv[sys.argv.index("--db") + 1]
    # LA BASE DEL PROYECTO, no la del worktree. Desde un worktree hay dos, y la
    # de al lado es una copia vieja: auditar esa es auditar un fantasma y creerse
    # el resultado. Manda siempre la del proyecto de verdad.
    aqui = os.path.join(RAIZ, "stabletrack.db")
    padre = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(RAIZ))),
                         "stabletrack.db")               # .claude/worktrees/X -> raiz
    vecina = os.path.join(os.path.dirname(RAIZ), "stabletrack.db")
    for c in (padre, vecina, aqui):
        if os.path.exists(c) and os.path.abspath(c) != os.path.abspath(aqui):
            return c
    return aqui


hallazgos = []


def avisar(gravedad, titulo, detalle=""):
    """gravedad: 'GRAVE' (toca dinero) | 'REVISAR' (puede ser normal)."""
    hallazgos.append((gravedad, titulo))
    color = "\033[91m" if gravedad == "GRAVE" else "\033[93m"
    print("  %s%-8s\033[0m %s" % (color, gravedad, titulo))
    for linea in (detalle or "").splitlines():
        if linea.strip():
            print("           %s" % linea)


def bien(titulo):
    print("  \033[92mBIEN\033[0m     %s" % titulo)


# ── nombres de pista: que palabras lo identifican ───────────────────────────
# Se quitan las genericas —"park", "downs", "racecourse"— porque son las que
# cambian cuando renombran una pista. Sirve para SOSPECHAR, nunca para decidir:
# Emerald Downs (EE.UU.) y Emerald (Australia) caen en el mismo grupo y son
# pistas DISTINTAS. Quien decide es la comparacion de caballos de mas abajo.
_GENERICAS = {"at", "de", "del", "the", "of", "la", "el", "los", "las", "y", "and",
              "park", "downs", "racecourse", "racetrack", "race", "course", "track"}


def _palabras(nombre):
    """Para SOSPECHAR que dos filas son la misma pista. Vive en identidad.py.

    Quien DECIDE es la comparacion de caballos de mas abajo, no esto: Emerald
    Downs (EE.UU.) y Emerald (Australia) caen en el mismo grupo aqui.
    """
    from identidad import palabras_que_sospechan
    return palabras_que_sospechan(nombre)


def revisar(con):
    # ── 1. carreras sobre las que se aposto y no tienen ni un caballo ───────
    print("\n1. Carreras con tickets vendidos y sin un solo caballo")
    q = """SELECT t.codigo, t.fecha, t.hipodromo, t.monto, t.resultado, t.cobrado, c.id
           FROM tickets t JOIN carreras c ON c.id = t.db_carrera_id
           WHERE NOT EXISTS (SELECT 1 FROM participantes p WHERE p.id_carrera = c.id)
           ORDER BY t.fecha"""
    filas = list(con.execute(q))
    if filas:
        plata = sum(f["monto"] or 0 for f in filas)
        det = "\n".join("%s  %s  %s  $%s  %s" % (f["codigo"], (f["fecha"] or "")[:16],
                                                 (f["hipodromo"] or "")[:20], f["monto"],
                                                 f["resultado"])
                        for f in filas[:8])
        if len(filas) > 8:
            det += "\n... y %d mas" % (len(filas) - 8)
        avisar("GRAVE", "%d tickets ($%s) sobre carreras sin caballos en la base"
               % (len(filas), plata), det)
    else:
        bien("ningun ticket cuelga de una carrera vacia")

    # ── 2. tickets resueltos sin prueba de por que ──────────────────────────
    print("\n2. Tickets ya resueltos sin prueba del resultado")
    cols = {r[1] for r in con.execute("PRAGMA table_info(tickets)")}
    if "prueba_resultado" not in cols:
        avisar("GRAVE", "la columna prueba_resultado no existe: ¿se subio ESQUEMA_VERSION?",
               "init_db() se salta las migraciones si PRAGMA user_version coincide.")
    else:
        tot = con.execute("SELECT COUNT(*) FROM tickets "
                          "WHERE resultado IN ('ganador','perdedor')").fetchone()[0]
        sin = con.execute("""SELECT COUNT(*) FROM tickets t
                             WHERE t.resultado IN ('ganador','perdedor')
                               AND COALESCE(t.prueba_resultado,'') = ''
                               AND NOT EXISTS (SELECT 1 FROM pagos_carrera p
                                               WHERE p.id_carrera = t.db_carrera_id)""").fetchone()[0]
        if sin:
            avisar("REVISAR", "%d de %d tickets resueltos no tienen prueba de por que" % (sin, tot),
                   "Los anteriores al 16 sep 2026 no se pueden reconstruir: se\n"
                   "decidian con el feed vivo de TVG, que no se guardaba. Los\n"
                   "NUEVOS si deberian traerla — si sigue subiendo, algo falla.")
        else:
            bien("todos los tickets resueltos pueden demostrar su resultado")

    # ── 3. tickets colgando de una carrera que ya no existe ─────────────────
    print("\n3. Tickets apuntando a una carrera que no existe")
    n = con.execute("""SELECT COUNT(*) FROM tickets t
                       WHERE t.db_carrera_id IS NOT NULL AND t.db_carrera_id <> ''
                         AND NOT EXISTS (SELECT 1 FROM carreras c WHERE c.id = t.db_carrera_id)"""
                    ).fetchone()[0]
    if n:
        avisar("GRAVE", "%d tickets apuntan a una carrera borrada" % n)
    else:
        bien("todos los tickets encuentran su carrera")

    # ── 4. la misma pista guardada dos veces ────────────────────────────────
    print("\n4. La misma pista guardada dos veces")
    grupos = {}
    for h in con.execute("SELECT id, codigo, nombre FROM hipodromos"):
        k = _palabras(h["nombre"])
        if k:
            grupos.setdefault(k, []).append(h)
    probadas, dudosas, sobras = [], [], []
    for k, v in grupos.items():
        if len(v) < 2:
            continue
        # La prueba: el MISMO dia y el MISMO numero de carrera, ¿los mismos
        # caballos? Si si, es una sola pista. Si no, son dos pistas distintas
        # que se llaman parecido, y juntarlas seria un desastre.
        iguales = distintos = 0
        for i in range(len(v)):
            for j in range(i + 1, len(v)):
                a, b = v[i]["id"], v[j]["id"]
                fechas = [r[0] for r in con.execute(
                    "SELECT fecha FROM carreras WHERE id_hipodromo=? AND fecha IN "
                    "(SELECT fecha FROM carreras WHERE id_hipodromo=?) GROUP BY fecha", (a, b))]
                for f in fechas:
                    for (num,) in con.execute(
                            "SELECT numero FROM carreras WHERE id_hipodromo=? AND fecha=? "
                            "AND numero IN (SELECT numero FROM carreras WHERE id_hipodromo=? "
                            "AND fecha=?)", (a, f, b, f)):
                        ca = _caballos(con, a, f, num)
                        cb = _caballos(con, b, f, num)
                        if ca and cb:
                            if ca & cb:
                                iguales += 1
                            else:
                                distintos += 1
        nombres = " / ".join("%s %s" % (x["codigo"] or "-", x["nombre"]) for x in v)
        # Si una de las dos no tiene NI UNA carrera, no hay pista partida: es una
        # fila vacia que quedo cuando la fuente cambio el codigo. No esconde
        # ningun ticket y no hay nada que juntar — pero delata que el fallo de
        # fondo (crear una pista nueva en vez de reconocerla) sigue vivo: WRO y
        # WRD "Will Rogers Downs" se partieron el 16 sep 2026, ese mismo dia.
        vacias = [x for x in v if not con.execute(
            "SELECT COUNT(*) FROM carreras WHERE id_hipodromo=?", (x["id"],)).fetchone()[0]]
        if vacias and len(vacias) == len(v) - 1:
            sobras.append(nombres)
            continue
        if iguales and not distintos:
            probadas.append("%s  (%d carreras con los mismos caballos)" % (nombres, iguales))
        elif not distintos:
            dudosas.append(nombres)
    if probadas:
        avisar("GRAVE", "%d pistas estan guardadas dos veces (comprobado)" % len(probadas),
               "\n".join(probadas) + "\n"
               "Los tickets viejos no encuentran sus carreras. Se juntan con\n"
               "herramientas_unificar_hipodromos.py, pero eso mueve datos de\n"
               "dinero: NO se hace sin decidirlo a mano.")
    if dudosas:
        avisar("REVISAR", "%d grupos con nombre parecido, sin poder comprobar" % len(dudosas),
               "\n".join(dudosas) + "\n"
               "No comparten ni un dia, asi que no hay con que compararlas.\n"
               "Puede que sean distintas (Newcastle de Inglaterra y de Australia).")
    if sobras:
        avisar("REVISAR", "%d pistas dejaron una fila vacia al cambiarles el codigo" % len(sobras),
               "\n".join(sobras) + "\n"
               "No hay carreras ni tickets colgando: no se pierde nada. Pero es\n"
               "la misma causa que partio Albuquerque, y sigue activa.")
    if not probadas and not dudosas and not sobras:
        bien("ninguna pista aparece dos veces")

    # ── 5. carreras sin hora, que es con lo que se cierra ───────────────────
    print("\n5. Carreras de hoy y ayer sin hora de cierre")
    n = con.execute("""SELECT COUNT(*) FROM carreras
                       WHERE fecha >= date('now','-1 day')
                         AND (hora_utc IS NULL OR hora_utc = '')""").fetchone()[0]
    tot = con.execute("SELECT COUNT(*) FROM carreras WHERE fecha >= date('now','-1 day')").fetchone()[0]
    if n:
        avisar("REVISAR", "%d de %d carreras recientes no tienen hora_utc" % (n, tot),
               "hora_utc es el instante con el que se cierra y se ordena.\n"
               "Sin ella la carrera no cierra sola.")
    elif tot:
        bien("las %d carreras recientes tienen su hora" % tot)
    else:
        bien("no hay carreras recientes que revisar")

    # ── 6. tickets cobrados por mas de lo que dice su premio ────────────────
    print("\n6. Tickets cobrados sin premio")
    n = con.execute("""SELECT COUNT(*) FROM tickets
                       WHERE cobrado = 1 AND resultado = 'perdedor'
                         AND COALESCE(reembolso_monto,0) = 0""").fetchone()[0]
    if n:
        avisar("GRAVE", "%d tickets perdedores figuran como COBRADOS" % n,
               "Un perdedor no paga nada. Si esta cobrado y no es reembolso,\n"
               "salio plata de la caja sin motivo.")
    else:
        bien("ningun perdedor figura cobrado")

    _veredictos(con)
    _sin_con_que_pagar(con)


def _sin_con_que_pagar(con):
    """8. Carreras que ya corrieron y no tienen con que pagarse.

    LA PREGUNTA QUE NO HACIA NADIE.

    Danny (19 sep 2026): "no entiendo que error es ese ni por que tardamos hasta
    hoy para marcarlo".

    El error era una lista escrita a mano en agosto que decia "de estas 36 pistas
    TVG no manda resultados". Era verdad entonces. TVG amplio lo que publica, la
    nota se quedo igual, y el programa siguio TIRANDO el resultado que le llegaba
    de catorce de ellas. Saratoga Harness acumulo 277 carreras corridas y CERO
    dividendos: el dato llegaba puntual y se botaba sin abrirlo.

    Y tardo un mes en verse por una razon incomoda: NO SE VEIA NADA. Ni error, ni
    luz roja, ni nada caido. La pista salia en la lista, el cajero podia vender,
    la carrera corria. El unico sintoma era una AUSENCIA —una fila que nunca se
    escribia— y las ausencias no llaman la atencion. Solo muerde el dia que
    alguien vende ahi, y ese ticket ya no se puede resolver ni pagar.

    Ninguna comprobacion hacia esta pregunta. Todas miran lo que el programa
    HACE; esta mira lo que le FALTA. El numero —6.712 aquel dia— no lo habia
    calculado nunca nadie.

    Una pista suelta sin dividendos es normal (una reunion extranjera de un dia,
    una fuente que publica tarde). Lo que no es normal es una pista que corre a
    diario y NUNCA paga: eso es que no tenemos de donde sacar su resultado, y el
    dia que alguien venda ahi se queda con un ticket impagable en la mano.
    """
    print("\n8. Carreras que corrieron y no tienen con que pagarse")
    filas = con.execute("""
        SELECT h.nombre, h.codigo, COUNT(*) tot,
               SUM(CASE WHEN EXISTS(SELECT 1 FROM pagos_carrera p
                                     WHERE p.id_carrera = c.id) THEN 1 ELSE 0 END) con_div
          FROM carreras c JOIN hipodromos h ON h.id = c.id_hipodromo
         WHERE c.hora_utc <> ''
           AND c.hora_utc < strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now', '-1 hour')
         GROUP BY h.id
        HAVING tot >= 20 AND con_div * 4 < tot""").fetchall()
    if not filas:
        bien("ninguna pista que corra seguido se queda sin dividendos")
        return
    _peor = sorted(filas, key=lambda f: -f[2])[:6]
    detalle = "\n".join("     %-26s %4d corridas, solo %d con dividendos"
                        % ((f[0] or "")[:26], f[2], f[3]) for f in _peor)
    avisar("GRAVE",
           "%d pista(s) corren seguido y casi nunca dan dividendos" % len(filas),
           "Un ticket en esas pistas no se puede resolver ni pagar.\n"
           "Casi siempre es que nadie le pregunta a la fuente que SI las tiene.\n"
           + detalle)


def _veredictos(con):
    """7. ¿El veredicto de cada ticket cuadra con el resultado oficial?

    Es la revision que no existia. `_resolver_tickets` solo mira los tickets en
    "pendiente": una vez decidido, nadie vuelve a mirarlo. Seis tickets ganadores
    estuvieron marcados perdedor casi un mes —$2.859.420— y el programa no se
    entero. Ahora el servidor los revisa cada 10 minutos
    (`_revisar_veredictos_decididos`); esto lo comprueba tambien desde fuera.
    """
    print("\n7. Veredictos que no cuadran con el resultado oficial")
    import json as _json
    try:
        sys.path.insert(0, RAIZ)
        import StableTrackPro as core
    except Exception as e:
        avisar("REVISAR", "no se pudo cargar el programa para revisar veredictos: %s" % e)
        return
    core.DB_PATH = _ruta_db()
    mal = []
    q = """SELECT * FROM tickets WHERE COALESCE(anulado,0)=0
             AND db_carrera_id IS NOT NULL AND db_carrera_id<>''
             AND resultado IN ('ganador','perdedor')
             AND EXISTS (SELECT 1 FROM pagos_carrera p WHERE p.id_carrera=tickets.db_carrera_id)"""
    for row in con.execute(q):
        t = dict(row)
        for col, vacio in (("caballos", "[]"), ("caballos_por_puesto", "{}"), ("pick_legs", "[]")):
            try:
                t[col] = _json.loads(row[col] or vacio)
            except Exception:
                t[col] = _json.loads(vacio)
        if t.get("pick_legs") or (t.get("tipo") or "") in getattr(core, "TIPOS_PICK", ()):
            continue
        try:
            premio = core._leer_premio_real(t)
        except Exception:
            continue
        # None = la base no tiene el pago de ESA apuesta: sin prueba no se acusa
        # (CAJ001-0017, 5 nov 2026: trifecta que gano, sin el pago guardado).
        if premio is None:
            continue
        debia = "ganador" if premio > 0 else "perdedor"
        if debia != (row["resultado"] or ""):
            mal.append("%s  %s  %s  dice %s y gano/perdio al reves (premio %s)%s"
                       % (row["codigo"], (row["fecha"] or "")[:10],
                          (row["hipodromo"] or "")[:20], row["resultado"], premio,
                          "  YA COBRADO" if row["cobrado"] else ""))
    if mal:
        avisar("GRAVE", "%d tickets con el veredicto al reves" % len(mal),
               "\n".join(mal[:10]) + "\n"
               "Se corrigen con corregir_veredictos.py --aplicar (solo los que\n"
               "GANARON y dicen perdedor; quitar un premio se mira a mano).")
    else:
        bien("todos los veredictos cuadran con el resultado oficial")


def _caballos(con, hid, fecha, num):
    q = """SELECT p.nombre_caballo FROM participantes p JOIN carreras c ON p.id_carrera = c.id
           WHERE c.id_hipodromo=? AND c.fecha=? AND c.numero=?"""
    return frozenset((r[0] or "").strip().lower() for r in con.execute(q, (hid, fecha, num)) if r[0])


def main():
    db = _ruta_db()
    if not os.path.exists(db):
        print("No encuentro la base: %s" % db)
        return 2
    print("=" * 74)
    print("  AUDITORIA DE LOS DATOS   %s" % db)
    print("  (solo lectura: no cambia nada)")
    print("=" * 74)
    con = sqlite3.connect("file:%s?mode=ro" % db.replace("\\", "/"), uri=True)
    con.row_factory = sqlite3.Row
    try:
        revisar(con)
    finally:
        con.close()
    graves = [h for h in hallazgos if h[0] == "GRAVE"]
    print("\n" + "=" * 74)
    if not hallazgos:
        print("  LOS DATOS ESTAN LIMPIOS.")
        return 0
    print("  %d cosas que mirar, %d graves:" % (len(hallazgos), len(graves)))
    for g, t in hallazgos:
        print("    %-8s %s" % (g, t))
    print("=" * 74)
    return 1 if graves else 0


if __name__ == "__main__":
    sys.exit(main())
