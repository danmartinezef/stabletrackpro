"""VIGILANTE PERMANENTE de StableTrack (desde el 21 nov 2026, en el servidor).

Danny (21 nov 2026): "siempre debio existir vigilantes para todo". SOLO MIRA: no
escribe nada en la base ni toca las fuentes. Cada 20 s, contra TVG:
  1. CIERRES (EE.UU./Canada): ninguna carrera cerrada ANTES de su hora mientras TVG
     la tiene abierta; ninguna que ya salio (TVG: SK/RO) siga abierta.
  2. REGISTRO DE CIERRES: nada cerrado antes de su hora (salvo suspendida); un cierre
     A MANO de mas de 30 min antes de la hora tambien se avisa.
  3. RESULTADOS: lo guardado coincide con TVG (ganador, win, exacta, trifecta,
     superfecta).
  4. TICKETS REALES ya decididos (ayer y hoy): ganador/perdedor y premio = TVG.
  5. TICKETS QUE SE QUEDAN PENDIENTES 15 min despues de que TVG pago su carrera.
  6. TICKETS DE PRUEBA y VIRTUALES (de todos los tipos, sin guardarlos): la caja
     calcula igual que TVG.
Las carreras SUSPENDIDAS no dan alarmas de resultado ni de cierre. Cada dia empieza
limpio. Avisos por Telegram (grupo del equipo) en palabras claras, una vez por caso,
como mucho 10 por hora (lo demas, en un resumen).
Anota en /home/azureuser/vigilancia/AAAA-MM-DD.log.
"""
import sys, os, json, sqlite3, time, itertools, traceback
from datetime import datetime, timezone
sys.path.insert(0, "/home/azureuser/st")
import StableTrackPro as core

# Este proceso NO toca nada de las fuentes: solo mira.
core._stake_suspender = lambda *a, **k: None

DB = "/home/azureuser/st/stabletrack.db"
VER = "/home/azureuser/st/veredictos.json"
CARPETA = "/home/azureuser/vigilancia"
os.makedirs(CARPETA, exist_ok=True)


def _log():
    return os.path.join(CARPETA, core.ahora_colombia().strftime("%Y-%m-%d") + ".log")
REQ = {"EXACTA": 2, "TRIFECTA": 3, "SUPERFECTA": 4}
COD_EX = {"EXACTA": ("EX",), "TRIFECTA": ("TR",), "SUPERFECTA": ("SU",)}
COD_PICK = {"DAILY DOUBLE": ("DB",), "PICK 3": ("P3",), "PICK 4": ("P4",), "PICK 5": ("P5",)}

cuenta = {"anomalias": 0, "cierres_ok": 0, "resultados_ok": 0, "pruebas_ok": 0, "reales_ok": 0,
          "virtuales_ok": 0, "registro_ok": 0}
avisado = set()


def ahora_txt():
    return datetime.now(core.ZONA_COLOMBIA).strftime("%H:%M:%S")


def anota(tipo, texto):
    with open(_log(), "a", encoding="utf-8") as f:
        f.write("%s %-10s %s\n" % (ahora_txt(), tipo, texto))


def anomalia(clave, texto):
    if clave in avisado:
        return
    avisado.add(clave)
    cuenta["anomalias"] += 1
    anota("ANOMALIA", texto)
    ahora = time.time()
    _envios[:] = [x for x in _envios if ahora - x < 3600]
    if len(_envios) >= 10:
        _retenidos.append(texto)
        return
    _envios.append(ahora)
    try:
        core.notificar_evento("sistema", claro(texto))
    except Exception as e:
        anota("ERROR", "no se pudo avisar por Telegram: %r" % (e,))


_envios, _retenidos = [], []


def soltar_retenidos():
    """Si se pasaron de 10 avisos en la hora, UN resumen con lo que falto."""
    if not _retenidos:
        return
    ahora = time.time()
    _envios[:] = [x for x in _envios if ahora - x < 3600]
    if len(_envios) >= 10:
        return
    n = len(_retenidos)
    lista = "\n".join("· " + claro(t).split("\n", 1)[0].replace("⚠️", "").strip() + ": "
                      + claro(t).split("\n", 1)[-1][:120] for t in _retenidos[:8])
    del _retenidos[:]
    _envios.append(ahora)
    try:
        core.notificar_evento("sistema", "⚠️ VARIOS AVISOS JUNTOS (%d)\nEn la ultima hora hubo mas de 10 problemas; "
                              "estos no se mandaron uno por uno:\n%s" % (n, lista))
    except Exception:
        pass


_nombres = {}


def _pista(cod):
    if not _nombres:
        try:
            c = sqlite3.connect(DB)
            _nombres.update(dict(c.execute("SELECT codigo, nombre FROM hipodromos").fetchall()))
            c.close()
        except Exception:
            pass
    return _nombres.get(cod, cod)


def claro(t):
    """El texto tecnico del vigilante -> un mensaje que se entiende solo."""
    import re as _re
    m = _re.match(r"(\S+) carrera (\d+) ya salio en TVG \((\w+)\) y sigue ABIERTA hace (\d+) s", t)
    if m:
        return ("⚠️ CARRERA ABIERTA DESPUÉS DE ARRANCAR\n%s, carrera %s: según TVG ya arrancó, y en StableTrack "
                "sigue abierta desde hace %s segundos. Mientras siga abierta se pueden vender tickets de una carrera "
                "que ya está corriendo. La red de cierres debería cerrarla sola en segundos; si no, ciérrala a mano."
                % (_pista(m.group(1)), m.group(2), m.group(4)))
    m = _re.match(r"(\S+) carrera (\d+) CERRADA a las (\S+) y su hora es (\S+) \(TVG la tiene abierta\)", t)
    if m:
        return ("⚠️ CARRERA CERRADA ANTES DE TIEMPO\n%s, carrera %s: StableTrack la cerró a las %s, pero su hora "
                "es %s y TVG la sigue mostrando abierta. Se cerró antes de que arrancara: hay que reabrirla."
                % (_pista(m.group(1)), m.group(2), m.group(3)[:5], m.group(4)))
    m = _re.match(r"REGISTRO: (.+?) (\d+) cerro a las (\S+), (\d+) s ANTES de su hora (\S+) \(fuente (.+)\)", t)
    if m:
        return ("⚠️ CARRERA CERRADA ANTES DE TIEMPO\n%s, carrera %s: el servidor la cerró a las %s, %s minutos "
                "antes de su hora (%s). La señal vino de %s. Hay que revisar si de verdad arrancó."
                % (m.group(1), m.group(2), m.group(3)[:5], int(m.group(4)) // 60, m.group(5)[:5], m.group(6)))
    m = _re.match(r"(\S+) carrera (\d+): TVG la dio oficial hace (\d+) s y no hay resultado guardado", t)
    if m:
        return ("⚠️ RESULTADO QUE NO LLEGA\n%s, carrera %s: TVG ya la dio oficial hace %s segundos y StableTrack "
                "todavía no guardó el resultado. Los tickets de esa carrera siguen sin resolverse hasta que llegue."
                % (_pista(m.group(1)), m.group(2), m.group(3)))
    m = _re.match(r"(\S+) carrera (\d+): lo guardado no coincide con TVG: (.+)", t)
    if m:
        return ("⚠️ RESULTADO DISTINTO AL OFICIAL\n%s, carrera %s: el resultado guardado en StableTrack no es igual "
                "al de TVG (%s). Los tickets de esa carrera pueden quedar mal pagados: hay que revisarlo."
                % (_pista(m.group(1)), m.group(2), m.group(3)))
    m = _re.match(r"TICKET REAL (\S+) \(cliente (\S+)\) (.+?): dice (\w+) (\d+) y TVG da (\S+)", t)
    if m:
        return ("⚠️ TICKET CON ESTADO O PREMIO EQUIVOCADO\nEl ticket %s (%s) dice %s con premio $%s, pero con los "
                "pagos oficiales de TVG le corresponde $%s. Hay que revisarlo antes de que se cobre."
                % (m.group(1), m.group(3), m.group(4).lower(), m.group(5), m.group(6)))
    m = _re.match(r"(\S+) carrera (\d+): (.+?) a (\[.*?\]) la caja da (\w+) (\S+) y TVG da (\S+)", t)
    if m:
        return ("⚠️ ERROR AL CALCULAR PREMIOS (prueba interna)\nEn la prueba que el vigilante hace con tickets que no "
                "se guardan, en %s carrera %s un %s a %s la caja calcula %s $%s y con los pagos de TVG debería ser $%s. "
                "Ningún ticket real se tocó, pero el cálculo tiene un error."
                % (_pista(m.group(1)), m.group(2), m.group(3), m.group(4), m.group(5).lower(), m.group(6), m.group(7)))
    m = _re.match(r"(\S+) carrera (\d+): (.+?) a (\[.*?\]) GANA (\S+) en TVG y la caja no lo resuelve", t)
    if m:
        return ("⚠️ PREMIO QUE NO SE RESUELVE (prueba interna)\nEn %s carrera %s, un %s a %s gana $%s según TVG y la "
                "caja lo sigue dejando pendiente. Ningún ticket real se tocó, pero los de esa carrera podrían quedarse "
                "sin pagar." % (_pista(m.group(1)), m.group(2), m.group(3), m.group(4), m.group(5)))
    m = _re.match(r"TICKET SIN RESOLVER (\S+) \(cliente (\S+)\) (.+?): (\S+) carrera (\d+) es oficial en TVG hace (\d+) min", t)
    if m:
        return ("⚠️ TICKET SIN RESOLVER\nEl ticket %s (%s) de %s carrera %s sigue PENDIENTE, y esa carrera ya es oficial "
                "en TVG hace %s minutos. Debería estar resuelto como ganador o perdedor: hay que revisarlo."
                % (m.group(1), m.group(3), _pista(m.group(4)), m.group(5), m.group(6)))
    return "⚠️ AVISO DEL VIGILANTE\n" + t


sesion = [None]


def tvg():
    for _ in range(3):
        try:
            if sesion[0] is None:
                s, curl = core._tvg_crear_sesion(); core._tvg_warmup(s, curl); sesion[0] = s
            r = sesion[0].post(core._TVG_GQL, json={"query": core._TVG_STATUS_Q}, timeout=30)
            return (r.json().get("data") or {}).get("races") or []
        except Exception as e:
            anota("AVISO", "TVG no contesto (%r), reintento" % (e,))
            sesion[0] = None
            time.sleep(5)
    return None


def suspendida(cod, num):
    # La marca de Stake va por NOMBRE de pista: la pista tiene que estar en la
    # lista con su nombre, aunque las pruebas hayan armado otra lista mas corta.
    try:
        if not any(h.get("codigo") == cod for h in core.HIPODROMOS):
            c = sqlite3.connect(DB)
            r = c.execute("SELECT nombre, pais FROM hipodromos WHERE codigo=?", (cod,)).fetchone()
            c.close()
            if r:
                core.HIPODROMOS.append({"codigo": cod, "nombre": r[0], "pais": r[1], "carreras": []})
    except Exception:
        pass
    try:
        return bool(core._carrera_suspendida(cod, int(num)))
    except Exception:
        return False


def nuestro(rc):
    tr = (rc.get("track") or {}).get("code")
    return core._TVG_A_NUESTRO.get(tr, tr)


def pagos_tvg(rc):
    """{codigo: [(seleccion, por $1)]} de lo que TVG pago."""
    out = {}
    for p in ((rc.get("results") or {}).get("payoffs") or []):
        code = ((p.get("wagerType") or {}).get("code") or "").upper()
        base = float(p.get("wagerAmount") or 0) or 1.0
        for s in (p.get("selections") or []):
            out.setdefault(code, []).append((str(s.get("selection") or ""), float(s.get("payoutAmount") or 0) / base))
    return out


def esperado(t, carreras_tvg):
    """(premio, listo) del ticket segun la cuenta propia con los pagos de TVG.
    listo=False si TVG todavia no tiene lo necesario."""
    tipo = (t["tipo"] or "").upper()
    monto = float(t["monto"] or 0)
    legs = json.loads(t["pick_legs"] or "[]")
    if tipo in COD_PICK:
        ult = legs[-1]
        rc = carreras_tvg.get(ult["db_carrera_id"])
        if not rc or (rc.get("status") or {}).get("code") != "RO":
            return None, False
        sels = []
        for cd in COD_PICK[tipo]:
            sels += pagos_tvg(rc).get(cd, [])
        if not sels:
            return None, False
        premio = 0
        for sel, div in sels:
            partes = sel.split("-")
            if len(partes) == len(legs) and all(int(p) in leg["caballos_num"] for p, leg in zip(partes, legs)):
                premio += int(monto * div)
        return premio, True
    rc = carreras_tvg.get(t["db_carrera_id"])
    if not rc or (rc.get("status") or {}).get("code") != "RO":
        return None, False
    pg = pagos_tvg(rc)
    nums = [str(c["num"]) for c in json.loads(t["caballos"] or "[]")]
    if tipo in ("GANADOR", "WIN", "PLACE", "SHOW"):
        cd = {"GANADOR": "WN", "WIN": "WN", "PLACE": "PL", "SHOW": "SH"}[tipo]
        if not pg.get("WN"):
            return None, False
        premio = 0
        for sel, div in pg.get(cd, []):
            if sel in nums:
                premio = max(premio, int(monto * div))
        return premio, True
    if tipo in REQ:
        sels = []
        for cd in COD_EX[tipo]:
            sels += pg.get(cd, [])
        if not sels:
            return None, False
        cpp = json.loads(t["caballos_por_puesto"] or "{}")
        req = REQ[tipo]
        if cpp.get("box"):
            cubre = {"-".join(map(str, x)) for x in itertools.permutations(cpp["box"], req)}
        else:
            filas = [cpp.get(str(i + 1)) or [] for i in range(req)]
            cubre = {"-".join(map(str, x)) for x in itertools.product(*filas) if len(set(x)) == req}
        premio = sum(int(monto * div) for sel, div in sels if sel in cubre)
        return premio, True
    return None, False


def carreras_vivas(races, ids):
    """Las carreras de los tickets de prueba armadas como en una caja, con
    _resultado y _payoffs puestos por la MISMA funcion de la caja."""
    hips = {}
    c = sqlite3.connect(DB)
    for dbid in ids:
        row = c.execute("SELECT ca.numero, h.codigo, h.nombre, h.pais FROM carreras ca JOIN hipodromos h ON h.id = ca.id_hipodromo "
                        "WHERE ca.id=?", (dbid,)).fetchone()
        if not row:
            continue
        hips.setdefault(row[1], {"codigo": row[1], "nombre": row[2], "pais": row[3], "carreras": []})["carreras"].append(
            {"numero": row[0], "db_carrera_id": dbid, "id": dbid, "track_codigo": row[1], "caballos": []})
    c.close()
    core.HIPODROMOS = list(hips.values())
    core._aplicar_resultados_tvg(races)


def resolver_pruebas(races, carreras_tvg):
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row
    filas = c.execute("SELECT * FROM tickets WHERE codigo LIKE 'PRUEBA-%' AND cliente_id=3").fetchall()
    ids = set()
    for r in filas:
        ids.add(r["db_carrera_id"])
        for leg in json.loads(r["pick_legs"] or "[]"):
            ids.add(leg["db_carrera_id"])
    carreras_vivas(races, ids)
    for r in filas:
        if r["resultado"] not in (None, "", "pendiente") or r["codigo"] in resolver_pruebas.vistos:
            continue
        t = dict(r)
        for col, v in (("caballos", "[]"), ("caballos_por_puesto", "{}"), ("pick_legs", "[]")):
            t[col] = json.loads(r[col] or v)
        esp, listo = esperado(r, carreras_tvg)
        try:
            p_vivo, h_vivo = core._resultado_ticket(dict(t))
        except Exception as e:
            p_vivo, h_vivo = None, False
            anomalia("err-vivo-" + r["codigo"], "%s %s: la resolucion en vivo revento: %r" % (r["codigo"], r["tipo"], e))
        _cv = core._carrera_viva
        core._carrera_viva = lambda *a, **k: None
        try:
            p_resp, h_resp = core._resultado_ticket(dict(t))
        except Exception as e:
            p_resp, h_resp = None, False
        finally:
            core._carrera_viva = _cv
        if not listo:
            if h_vivo and p_vivo and p_vivo > 0:
                anomalia("antes-" + r["codigo"], "%s %s: la caja lo dio GANADOR (%s) antes de que TVG tenga el pago"
                         % (r["codigo"], r["tipo"], p_vivo))
            continue
        esp_t = core._tope_ticket(t, esp) if esp else esp
        if not h_vivo:
            if not hasattr(resolver_pruebas, "espera"):
                resolver_pruebas.espera = {}
            t0 = resolver_pruebas.espera.setdefault(r["codigo"], time.time())
            if time.time() - t0 > 120:
                anomalia("espera-" + r["codigo"], "%s %s: TVG ya tiene el pago y la caja lo sigue dejando abierto (%.0f s)"
                         % (r["codigo"], r["tipo"], time.time() - t0))
            continue
        ok = (p_vivo == esp_t) or (p_vivo == -1)
        resp_txt = ("respaldo=%s" % p_resp) if h_resp else "respaldo=espera"
        if p_vivo == -1:
            anota("PRUEBA", "%s %-12s REEMBOLSO (TVG: premio %s) %s — revisar a mano" % (r["codigo"], r["tipo"], esp_t, resp_txt))
        elif ok:
            cuenta["pruebas_ok"] += 1
            anota("PRUEBA", "%s %-12s %s premio=%s = TVG %s · %s"
                  % (r["codigo"], r["tipo"], "GANADOR" if p_vivo else "perdedor", p_vivo, esp_t, resp_txt))
        else:
            anomalia("mal-" + r["codigo"], "%s %s: la caja dice %s premio %s y TVG da %s"
                     % (r["codigo"], r["tipo"], "GANADOR" if p_vivo else "PERDEDOR", p_vivo, esp_t))
        if h_resp and p_resp is not None and p_resp != esp_t and p_resp != -1:
            anomalia("resp-" + r["codigo"], "%s %s: la via de respaldo daria %s y TVG da %s"
                     % (r["codigo"], r["tipo"], p_resp, esp_t))
        # SOLO MIRA: el resultado lo escribe la caja, no el vigilante.
        resolver_pruebas.vistos.add(r["codigo"])
    c.close()
resolver_pruebas.vistos = set()


def revisar_reales(carreras_tvg):
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row
    hoy = core.ahora_colombia().strftime("%Y-%m-%d")
    for r in c.execute("SELECT * FROM tickets WHERE fecha >= ? AND codigo NOT LIKE 'PRUEBA-%' "
                       "AND COALESCE(anulado,0)=0 AND resultado IN ('ganador','perdedor')",
                       ((core.ahora_colombia() - __import__("datetime").timedelta(days=1)).strftime("%Y-%m-%d"),)):
        clave = "real-%s-%s" % (r["cliente_id"], r["codigo"])
        if clave in avisado or clave in revisar_reales.vistos:
            continue
        esp, listo = esperado(r, carreras_tvg)
        if not listo:
            continue
        if suspendida(*(_cod_num(r["db_carrera_id"]) or ("", 0))):
            continue          # suspendida: no se juzga contra la llegada de TVG
        t = dict(r)
        for col, v in (("caballos", "[]"), ("caballos_por_puesto", "{}"), ("pick_legs", "[]")):
            t[col] = json.loads(r[col] or v)
        esp_t = core._tope_ticket(t, esp) if esp else esp
        dice = int(r["premio"] or 0) if r["resultado"] == "ganador" else 0
        # EL INCENTIVO AL JUGADOR (solo Ganador): la caja lo suma al cobrar, asi
        # que el premio guardado puede venir con el o sin el. Las dos cuentan.
        inc = core.incentivo_pago(float(r["monto"] or 0), cliente_id=r["cliente_id"],
                                  local_id=r["local_id"], tipo=r["tipo"]) if esp_t else 0
        revisar_reales.vistos.add(clave)
        if (r["resultado"] == "ganador") != bool(esp_t) or (esp_t and dice not in (esp_t, esp_t + inc)):
            anomalia(clave, "TICKET REAL %s (cliente %s) %s: dice %s %s y TVG da %s"
                     % (r["codigo"], r["cliente_id"], r["tipo"], r["resultado"].upper(), dice, esp_t))
        else:
            cuenta["reales_ok"] += 1
            anota("REAL", "%s (cliente %s) %s %s %s = TVG%s" % (r["codigo"], r["cliente_id"], r["tipo"], r["resultado"], dice,
                                                             (" + incentivo %s" % inc) if inc and dice == esp_t + inc else ""))
    c.close()
revisar_reales.vistos = set()


def _cod_num(dbid):
    try:
        c = sqlite3.connect(DB)
        r = c.execute("SELECT h.codigo, ca.numero FROM carreras ca JOIN hipodromos h ON h.id=ca.id_hipodromo "
                      "WHERE ca.id=?", (dbid,)).fetchone()
        c.close()
        return r
    except Exception:
        return None


def revisar_pendientes(carreras_tvg):
    """5. Un ticket que sigue PENDIENTE 15 min despues de que TVG pago su carrera."""
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row
    hoy = core.ahora_colombia().strftime("%Y-%m-%d")
    for r in c.execute("SELECT codigo, cliente_id, tipo, db_carrera_id, pick_legs FROM tickets "
                       "WHERE fecha LIKE ? AND codigo NOT LIKE 'PRUEBA-%' AND COALESCE(anulado,0)=0 "
                       "AND resultado='pendiente'", (hoy + "%",)):
        if (r["pick_legs"] or "[]") not in ("[]", ""):
            continue
        rc = carreras_tvg.get(r["db_carrera_id"])
        if not rc or (rc.get("status") or {}).get("code") != "RO" or not pagos_tvg(rc).get("WN"):
            continue
        cod, num = nuestro(rc), int(rc.get("number") or 0)
        if suspendida(cod, num):
            continue
        t0 = estado["ro_desde"].get(hoy + "|%s|%s" % (cod, num))
        if t0 and time.time() - t0 > 900:
            anomalia("pend-%s-%s" % (r["cliente_id"], r["codigo"]),
                     "TICKET SIN RESOLVER %s (cliente %s) %s: %s carrera %s es oficial en TVG hace %d min y el ticket sigue pendiente"
                     % (r["codigo"], r["cliente_id"], r["tipo"], cod, num, (time.time() - t0) // 60))
    c.close()

estado = {"cerrada": {}, "ro_desde": {}, "ok_res": set(), "abierta_tras_salir": {}}


def revisar_cierres_y_resultados(races):
    try:
        ver = json.load(open(VER)).get("carreras") or {}
    except Exception:
        ver = {}
    c = sqlite3.connect(DB)
    hoy = core.ahora_colombia().strftime("%Y-%m-%d")
    ahora = time.time()
    paises = dict(c.execute("SELECT codigo, pais FROM hipodromos").fetchall())
    for rc in races:
        cod = nuestro(rc); num = int(rc.get("number") or 0)
        if paises.get(cod) not in ("USA", "CA"):
            continue        # solo importan USA y Canada
        k0 = "%s|%s" % (cod, num)
        v = ver.get(k0)
        if v is None:
            continue
        k = hoy + "|" + k0
        st = (rc.get("status") or {}).get("code")
        try:
            post = datetime.fromisoformat(rc["postTime"].replace("Z", "+00:00")).timestamp()
        except Exception:
            post = None
        hora = datetime.fromtimestamp(post, core.ZONA_COLOMBIA).strftime("%H:%M") if post else "?"
        if v.get("e") == "c":
            if k not in estado["cerrada"]:
                estado["cerrada"][k] = ahora
                if post and ahora < post - 60 and st in ("O", "IC") and not suspendida(cod, num):
                    anomalia("cierre-" + k, "%s carrera %s CERRADA a las %s y su hora es %s (TVG la tiene abierta)"
                             % (cod, num, ahora_txt(), hora))
                else:
                    cuenta["cierres_ok"] += 1
                    anota("CIERRE", "%s %s cerrada a las %s (hora %s, TVG %s)" % (cod, num, ahora_txt(), hora, st))
        elif st in ("SK", "RO"):
            t0 = estado["abierta_tras_salir"].setdefault(k, ahora)
            if ahora - t0 > 45:
                anomalia("abierta-" + k, "%s carrera %s ya salio en TVG (%s) y sigue ABIERTA hace %.0f s"
                         % (cod, num, st, ahora - t0))
        if st == "RO" and k not in estado["ok_res"] and not suspendida(cod, num):
            t0 = estado["ro_desde"].setdefault(k, ahora)
            if ahora - t0 < 90:
                continue
            h = c.execute("SELECT id FROM hipodromos WHERE codigo=?", (cod,)).fetchone()
            car = h and c.execute("SELECT id FROM carreras WHERE id_hipodromo=? AND fecha=? AND numero=?",
                                  (h[0], hoy, num)).fetchone()
            if not car:
                continue
            g = c.execute("SELECT ganador_num, pago_win, exacta_nums, pago_exacta, trifecta_nums, pago_trifecta, "
                          "superfecta_nums, pago_superfecta FROM pagos_carrera WHERE id_carrera=?", (car[0],)).fetchone()
            pg = pagos_tvg(rc)
            if not pg.get("WN"):
                continue
            if not g:
                if ahora - t0 > 240:
                    anomalia("sinres-" + k, "%s carrera %s: TVG la dio oficial hace %.0f s y no hay resultado guardado"
                             % (cod, num, ahora - t0))
                continue
            fallas = []
            wn_sel, wn_div = pg["WN"][0]
            if str(g[0]) != wn_sel:
                fallas.append("ganador %s vs TVG %s" % (g[0], wn_sel))
            if abs(float(g[1] or 0) - wn_div) > 0.011:
                fallas.append("win %.2f vs TVG %.2f" % (g[1] or 0, wn_div))
            for etq, nums, pago, cd in (("exacta", g[2], g[3], "EX"), ("trifecta", g[4], g[5], "TR"),
                                        ("superfecta", g[6], g[7], "SU")):
                if pg.get(cd):
                    s0, d0 = pg[cd][0]
                    if str(nums or "") != s0 or abs(float(pago or 0) - d0) > 0.011:
                        fallas.append("%s %s %.2f vs TVG %s %.2f" % (etq, nums or "(vacia)", pago or 0, s0, d0))
            if fallas:
                if ahora - t0 > 180:
                    anomalia("res-" + k, "%s carrera %s: lo guardado no coincide con TVG: %s" % (cod, num, "; ".join(fallas)))
            else:
                estado["ok_res"].add(k)
                cuenta["resultados_ok"] += 1
                anota("RESULTADO", "%s %s guardado = TVG (ganador %s, win %.2f, ex %s, tri %s, sup %s)"
                      % (cod, num, wn_sel, wn_div, g[2] or "-", g[4] or "-", g[6] or "-"))
    c.close()


def revisar_registro():
    """El registro de cierres del servidor: nada de EE.UU./Canada antes de hora."""
    dia = core.ahora_colombia().strftime("%Y-%m-%d")
    ruta = "/home/azureuser/st/registro_cierres/%s.jsonl" % dia
    try:
        lineas = open(ruta, encoding="utf-8").read().splitlines()
    except Exception:
        return
    pos = revisar_registro.pos.get(dia, 0)
    if pos >= len(lineas):
        return
    c = sqlite3.connect(DB)
    paises = dict(c.execute("SELECT codigo, pais FROM hipodromos").fetchall())
    c.close()
    for ln in lineas[pos:]:
        try:
            f = json.loads(ln)
        except Exception:
            continue
        if paises.get(f.get("codigo")) not in ("USA", "CA"):
            continue
        sd = f.get("segundos_despues")
        if sd is not None and f.get("fuente") == "a mano" and sd < -1800:
            anomalia("regm-%s-%s-%s" % (dia, f.get("codigo"), f.get("carrera")),
                     "REGISTRO: %s %s cerro a las %s, %d s ANTES de su hora %s (fuente a mano: la red de respaldo o el dueno)"
                     % (f.get("pista"), f.get("carrera"), f.get("cerro"), -sd, f.get("hora_pautada")))
        elif sd is not None and sd < -30 and f.get("fuente") not in ("suspendida", "a mano"):
            anomalia("reg-%s-%s-%s" % (dia, f.get("codigo"), f.get("carrera")),
                     "REGISTRO: %s %s cerro a las %s, %d s ANTES de su hora %s (fuente %s)"
                     % (f.get("pista"), f.get("carrera"), f.get("cerro"), -sd, f.get("hora_pautada"),
                        f.get("fuente")))
        else:
            cuenta["registro_ok"] += 1
    revisar_registro.pos[dia] = len(lineas)
revisar_registro.pos = {}
# Lo de antes de arrancar ya se reviso (19 nov): se empieza desde lo nuevo.
try:
    _d0 = core.ahora_colombia().strftime("%Y-%m-%d")
    revisar_registro.pos[_d0] = len(open("/home/azureuser/st/registro_cierres/%s.jsonl" % _d0,
                                         encoding="utf-8").read().splitlines())
except Exception:
    pass

plantilla = [None]
virt_hechas = set()


def revisar_virtuales(races, carreras_tvg):
    """Un ticket de cada tipo a cada caballo, sin guardarlo, en cada carrera oficial."""
    if plantilla[0] is None:
        c = sqlite3.connect(DB); c.row_factory = sqlite3.Row
        r = (c.execute("SELECT * FROM tickets WHERE codigo='PRUEBA-001'").fetchone()
             or c.execute("SELECT * FROM tickets ORDER BY id DESC LIMIT 1").fetchone())
        c.close()
        if r is None:
            return
        plantilla[0] = dict(r)
    c = sqlite3.connect(DB)
    paises = dict(c.execute("SELECT codigo, pais FROM hipodromos").fetchall())
    c.close()
    hoy = core.ahora_colombia().strftime("%Y-%m-%d")
    listas = []
    for dbid, rc in carreras_tvg.items():
        if (dbid in virt_hechas or (rc.get("status") or {}).get("code") != "RO"
                or paises.get(nuestro(rc)) not in ("USA", "CA")
                or suspendida(nuestro(rc), int(rc.get("number") or 0))):
            continue
        pg = pagos_tvg(rc)
        if not pg.get("WN"):
            continue
        t0 = estado["ro_desde"].get(hoy + "|%s|%s" % (nuestro(rc), int(rc.get("number") or 0)))
        if not t0 or time.time() - t0 < 150:
            continue          # que la caja haya tenido tiempo de leer los pagos
        listas.append((dbid, rc, pg))
    if not listas:
        return
    carreras_vivas(races, [d for d, _, _ in listas])
    for dbid, rc, pg in listas:
        cod = nuestro(rc); num = int(rc.get("number") or 0)
        corren = []
        for b in (rc.get("bettingInterests") or []):
            rs = b.get("runners") or []
            if rs and all(rn.get("scratched") for rn in rs):
                continue
            corren.append(int(b.get("biNumber")))
        tickets = []
        for n in corren:
            for tipo in ("Ganador", "Place", "Show"):
                tickets.append((tipo, [n], {}))
        for tipo, cd, req in (("Exacta", "EX", 2), ("Trifecta", "TR", 3), ("Superfecta", "SU", 4)):
            if pg.get(cd) and len(corren) >= req + 2:
                gan = [int(x) for x in pg[cd][0][0].split("-") if x.isdigit()]
                if len(gan) == req:
                    tickets.append((tipo, gan, {str(i + 1): [g] for i, g in enumerate(gan)}))
                    perd = list(reversed(gan))
                    if perd != gan:
                        tickets.append((tipo, perd, {str(i + 1): [g] for i, g in enumerate(perd)}))
        malos = 0
        for tipo, nums, cpp in tickets:
            fila = dict(plantilla[0])
            fila.update({"id": -1, "codigo": "VIRTUAL", "tipo": tipo, "monto": 100, "total_apuesta": 100,
                         "db_carrera_id": dbid, "carrera_id": dbid, "resultado": "pendiente", "premio": 0,
                         "caballos": json.dumps([{"num": n, "nombre": "", "odds": 0, "odds_str": "", "pool": 100}
                                                 for n in nums]),
                         "caballos_por_puesto": json.dumps(cpp), "pick_legs": "[]", "jugada": None})
            esp, listo = esperado(fila, carreras_tvg)
            if not listo:
                continue
            t = dict(fila)
            for col, v in (("caballos", "[]"), ("caballos_por_puesto", "{}"), ("pick_legs", "[]")):
                t[col] = json.loads(fila[col] or v)
            esp_t = core._tope_ticket(t, esp) if esp else esp
            try:
                p, hecho = core._resultado_ticket(dict(t))
            except Exception as e:
                p, hecho = None, False
                anomalia("virt-err-%s-%s" % (dbid, tipo),
                         "%s %s %s %s: la caja revento al resolverlo: %r" % (cod, num, tipo, nums, e))
            if not hecho:
                if esp_t:
                    anomalia("virt-espera-%s-%s-%s" % (dbid, tipo, nums),
                             "%s carrera %s: %s a %s GANA %s en TVG y la caja no lo resuelve (sigue pendiente)"
                             % (cod, num, tipo, nums, esp_t))
                    malos += 1
                continue
            if p == -1 or p == esp_t:
                continue
            malos += 1
            anomalia("virt-%s-%s-%s" % (dbid, tipo, nums),
                     "%s carrera %s: %s a %s la caja da %s %s y TVG da %s"
                     % (cod, num, tipo, nums, "GANADOR" if p else "PERDEDOR", p, esp_t))
        virt_hechas.add(dbid)
        if not malos:
            cuenta["virtuales_ok"] += 1
            anota("VIRTUAL", "%s %s: %d tickets de todos los tipos resueltos = TVG" % (cod, num, len(tickets)))


anota("INICIO", "vigilante permanente (cierres, registro, resultados, tickets reales, pendientes, de prueba y virtuales)")
ult_latido = 0
dia_actual = core.ahora_colombia().strftime("%Y-%m-%d")
while True:
    try:
        hoy = core.ahora_colombia().strftime("%Y-%m-%d")
        if hoy != dia_actual:
            # CADA DIA EMPIEZA LIMPIO: sin esto la memoria crece para siempre.
            anota("FIN", "dia %s: %s" % (dia_actual, json.dumps(cuenta)))
            dia_actual = hoy
            for k in cuenta:
                cuenta[k] = 0
            avisado.clear(); virt_hechas.clear(); revisar_reales.vistos.clear()
            resolver_pruebas.vistos.clear()
            for v in estado.values():
                v.clear()
            revisar_registro.pos = {}
            anota("INICIO", "dia nuevo")
        races = tvg()
        if races is not None:
            carreras_tvg = {}
            c = sqlite3.connect(DB)
            for rc in races:
                cod = nuestro(rc)
                h = c.execute("SELECT id FROM hipodromos WHERE codigo=?", (cod,)).fetchone()
                car = h and c.execute("SELECT id FROM carreras WHERE id_hipodromo=? AND fecha=? AND numero=?",
                                      (h[0], hoy, int(rc.get("number") or 0))).fetchone()
                if car:
                    carreras_tvg[car[0]] = rc
            c.close()
            revisar_cierres_y_resultados(races)
            resolver_pruebas(races, carreras_tvg)
            revisar_reales(carreras_tvg)
            revisar_pendientes(carreras_tvg)
            revisar_virtuales(races, carreras_tvg)
        revisar_registro()
        soltar_retenidos()
        if time.time() - ult_latido > 600:
            ult_latido = time.time()
            anota("LATIDO", json.dumps(cuenta))
    except Exception:
        anota("ERROR", traceback.format_exc().replace("\n", " | ")[-600:])
    time.sleep(20)
