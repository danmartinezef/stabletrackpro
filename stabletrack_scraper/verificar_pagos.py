"""
Verificador de pagos: compara lo que hay en la DB contra OTB en vivo.
Detecta discrepancias en dividendos, tipos de apuesta y formula de calculo.
"""
import sys, os, sqlite3, json, requests
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(__file__))
from config import DB_NAME
from scraper_otb import OTB_IDS, _fetch_otb, _BET_MAP, _num

HOY = date.today().isoformat()
AYER = (date.today() - timedelta(days=1)).isoformat()

conn = sqlite3.connect(DB_NAME)
conn.row_factory = sqlite3.Row

print("=" * 70)
print(f"  VERIFICADOR DE PAGOS — {HOY}")
print("=" * 70)

# ── 1. COMPARAR PAGOS DB vs OTB EN VIVO ──────────────────────────────────────
print("\n[1] COMPARANDO PAGOS DB vs OTB EN VIVO\n")
print(f"  {'TRACK':<6} {'C#':<4} {'TIPO':<12} {'DB $':>8} {'OTB $':>8} {'DIFF':>8}  {'OK?'}")
print(f"  {'-'*65}")

errores = []
ok_count = 0

for codigo, otb_id in list(OTB_IDS.items())[:20]:   # primeros 20 tracks
    events = _fetch_otb(otb_id, HOY)
    if not events:
        continue

    # Buscar en DB las carreras de este track hoy
    carreras_db = conn.execute("""
        SELECT c.id, c.numero, p.pago_win, p.pago_place, p.pago_show,
               p.pago_exacta, p.exacta_nums, p.pago_trifecta, p.trifecta_nums,
               p.pago_superfecta, p.superfecta_nums, p.ganador_num
        FROM carreras c
        JOIN hipodromos h ON h.id = c.id_hipodromo
        LEFT JOIN pagos_carrera p ON p.id_carrera = c.id
        WHERE h.codigo = ? AND c.fecha = ? AND p.id IS NOT NULL
    """, (codigo, HOY)).fetchall()

    if not carreras_db:
        continue

    for c_db in carreras_db:
        num_car = c_db['numero']
        ev = next((e for e in events
                   if int(_num(e.get("eventNo") or 0)) == num_car), None)
        if not ev:
            continue

        results  = ev.get("results") or {}
        finishers = results.get("finisher") or []
        divs      = results.get("dividends") or []

        if not finishers:
            continue

        finishers_sorted = sorted(finishers,
            key=lambda x: int(_num(x.get("finishPosition") or 99)))

        def fin(pos):
            return next((f for f in finishers_sorted
                         if int(_num(f.get("finishPosition") or 99)) == pos), None)

        g1 = fin(1)
        if not g1:
            continue

        def pago_fin(f, campo):
            v = f.get(campo) or "0"
            try:
                return round(float(str(v).replace("$","")) / 2, 4)
            except:
                return 0.0

        # Win desde finisher (metodo actual)
        otb_win_fin   = pago_fin(g1, "winAmount")
        otb_place_fin = pago_fin(g1, "placeAmount")
        otb_show_fin  = pago_fin(g1, "showAmount")

        # Dividendos desde dividends array (exacta, tri, sup)
        def div_raw(code):
            for d in divs:
                if d.get("betType","").upper() == code.upper():
                    amt  = _num(d.get("amount") or 0)
                    base = _num(d.get("baseAmount") or 200)
                    # formula ACTUAL (posiblemente con bug)
                    actual = round(amt / (base / 100) / 2, 4)
                    # formula CORRECTA (per-$1 return)
                    correcto = round(amt / (base / 100), 4)
                    nums = d.get("finishers") or ""
                    return nums, actual, correcto
            return "", 0.0, 0.0

        ex_nums, ex_actual, ex_correcto   = div_raw("EX")
        tri_nums, tri_actual, tri_correcto = div_raw("TR")
        sup_nums, sup_actual, sup_correcto = div_raw("SU")

        # Comparar WIN
        db_win = round(c_db['pago_win'] or 0, 4)
        if abs(db_win - otb_win_fin) > 0.05:
            errores.append(f"WIN   {codigo} C{num_car}: DB={db_win} OTB={otb_win_fin}")
            ok = "❌"
        else:
            ok = "✓"
            ok_count += 1
        print(f"  {codigo:<6} {num_car:<4} {'WIN':<12} {db_win:>8.2f} {otb_win_fin:>8.2f} "
              f"{db_win-otb_win_fin:>+8.2f}  {ok}")

        # Comparar EXACTA si hay datos
        db_ex = round(c_db['pago_exacta'] or 0, 4)
        if ex_correcto > 0:
            if abs(db_ex - ex_correcto) > 0.1:
                bug_label = f"(bug: actual={ex_actual:.2f} correcto={ex_correcto:.2f})"
                errores.append(f"EX    {codigo} C{num_car}: DB={db_ex} {bug_label}")
                ok = "❌BUG"
            else:
                ok = "✓"
                ok_count += 1
            print(f"  {codigo:<6} {num_car:<4} {'EXACTA':<12} {db_ex:>8.2f} "
                  f"{ex_correcto:>8.2f} {db_ex-ex_correcto:>+8.2f}  {ok}")

print()
print(f"  Verificaciones OK: {ok_count}  |  Errores: {len(errores)}")
if errores:
    print(f"\n  ERRORES DETECTADOS:")
    for e in errores[:20]:
        print(f"    ⚠ {e}")

# ── 2. TIPOS DE APUESTA: DB vs OTB ───────────────────────────────────────────
print("\n\n[2] TIPOS DE APUESTA — DB vs OTB\n")
print(f"  {'TRACK':<6} {'C#':<4} {'OTB TIPOS REALES':<40} {'EN DB?'}")
print(f"  {'-'*65}")

for codigo, otb_id in list(OTB_IDS.items())[:20]:
    events = _fetch_otb(otb_id, HOY) or _fetch_otb(otb_id, AYER)
    if not events:
        continue

    carreras_db_m = conn.execute("""
        SELECT c.numero, m.win, m.place, m.show, m.exacta, m.trifecta,
               m.superfecta, m.daily_double, m.pick3, m.pick4, m.pick5, m.pick6
        FROM carreras c
        JOIN hipodromos h ON h.id = c.id_hipodromo
        JOIN mercados m ON m.id_carrera = c.id
        WHERE h.codigo = ? AND c.fecha = ?
        ORDER BY c.numero
    """, (codigo, HOY)).fetchall()

    if not carreras_db_m:
        continue

    _DBCOLS = ["win","place","show","exacta","trifecta","superfecta",
               "daily_double","pick3","pick4","pick5","pick6"]
    _COL_A_TIPO = {v: k for k, v in {
        "Ganador":"win","Place":"place","Show":"show","Exacta":"exacta",
        "Trifecta":"trifecta","Superfecta":"superfecta",
        "Daily Double":"daily_double","Pick 3":"pick3",
        "Pick 4":"pick4","Pick 5":"pick5","Pick 6":"pick6"
    }.items()}

    for ev in events[:3]:  # muestra primeras 3 carreras por track
        num = int(_num(ev.get("eventNo") or 0))
        divs = (ev.get("results") or {}).get("dividends") or []
        otb_tipos_raw = {_BET_MAP.get(d.get("betType","").upper())
                         for d in divs if d.get("betType")}
        otb_tipos_raw.discard(None)
        # Añadir siempre WIN/PLC/SHW si hay finishers
        if (ev.get("results") or {}).get("finisher"):
            otb_tipos_raw.update(["Ganador","Place","Show"])

        db_row = next((r for r in carreras_db_m if r['numero'] == num), None)
        if not db_row:
            continue

        db_activos = {_COL_A_TIPO[col] for col in _DBCOLS
                      if db_row[col] and col in _COL_A_TIPO}

        faltantes = otb_tipos_raw - db_activos
        extra     = db_activos - otb_tipos_raw
        if faltantes or extra:
            status = f"❌ FALTA:{faltantes} EXTRA:{extra}"
        else:
            status = "✓"

        if faltantes or extra:
            print(f"  {codigo:<6} {num:<4} {str(sorted(otb_tipos_raw)):<40} {status}")

# ── 3. FORMULA DE PAGO — IMPACTO REAL ────────────────────────────────────────
print("\n\n[3] FORMULA DE PAGO — ¿Es correcta?\n")

# Tomar un ticket ganador real y recalcular
tickets_ganadores = conn.execute("""
    SELECT t.codigo, t.tipo, t.monto, t.premio, t.caballos, t.carrera_id,
           p.pago_win, p.pago_exacta, p.ganador_num, p.exacta_nums
    FROM tickets t
    JOIN pagos_carrera p ON p.id_carrera = t.carrera_id
    WHERE t.resultado = 'ganador' AND t.cobrado = 0 AND t.anulado = 0
    ORDER BY t.id DESC LIMIT 10
""").fetchall()

print(f"  {'CODIGO':<16} {'TIPO':<12} {'MONTO':>9} {'PREMIO DB':>12} {'RECALC.':>12} {'OK?'}")
print(f"  {'-'*65}")

for t in tickets_ganadores:
    nums = [str(c.get("num","")) for c in json.loads(t['caballos'] or '[]')]
    tipo = (t['tipo'] or '').upper()
    monto = t['monto']

    if tipo in ("WIN","GANADOR"):
        pago = t['pago_win'] or 0
        recalc = int(monto * pago)
    elif tipo == "EXACTA":
        pago = t['pago_exacta'] or 0
        recalc = int(monto * pago)
    else:
        recalc = t['premio']

    diff = t['premio'] - recalc
    ok = "✓" if abs(diff) < 10 else f"❌ diff={diff:+,}"
    print(f"  {t['codigo']:<16} {t['tipo']:<12} {monto:>9,} {t['premio']:>12,} {recalc:>12,}  {ok}")

conn.close()
print(f"\n{'='*70}")
print("  FIN VERIFICACIÓN")
print(f"{'='*70}")
