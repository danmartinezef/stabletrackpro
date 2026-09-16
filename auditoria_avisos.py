# -*- coding: utf-8 -*-
"""AUDITORIA: los avisos suenan cuando deben y se callan cuando deben.

Un aviso tiene dos formas de no servir, y las dos son igual de malas:

  · NO SONAR. El orquestador fallo cada 20 minutos desde el 15 sep 2026 a las
    22:18 hasta el 16 a las 13:01 —un dia entero— y lo unico que quedo fue una
    linea de `warning` en un archivo que nadie abre. Sin orquestador no llega la
    cartelera nueva y los tickets nacen sin enlace a su carrera.

  · SONAR SIEMPRE. Un aviso que salta con cada fallo suelto —y las fuentes se
    caen un rato todos los dias— se aprende a ignorar en una semana. A partir de
    ahi da igual que exista.

Por eso la regla es: a la TERCERA seguida (una hora), UNA sola vez por racha, y
un aviso mas cuando se recupera. Esto comprueba justo eso.

La decision vive en `_anotar_orquestador` (mobile/server.py), aparte del bucle,
para poder probarla sin esperar los 20 minutos que el bucle duerme. Una regla
sobre cuando avisar que no se puede probar es una regla que nadie comprueba.

    python auditoria_avisos.py      # 0 si esta bien, 1 si algo falla
"""
import os, sys
RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ); sys.path.insert(0, os.path.join(RAIZ, "mobile"))
os.chdir(RAIZ)
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass
import server as srv

avisos = []
srv.core.notificar_evento = lambda t, m="", *a, **k: avisos.append(t)
fallos = []
def ok(c, q):
    print(("  OK   " if c else "  FALLA") + "  " + q)
    if not c: fallos.append(q)

srv._orq_fallos = 0
r1 = srv._anotar_orquestador(False, "codigo 3221225786")
r2 = srv._anotar_orquestador(False, "codigo 3221225786")
ok(not r1 and not r2 and not avisos, "un fallo suelto NO avisa (ni el segundo)")
r3 = srv._anotar_orquestador(False, "codigo 3221225786")
ok(r3 and len(avisos) == 1, "a la tercera seguida SI avisa")
ok("no se esta actualizando" in avisos[0], "y dice que la cartelera no se actualiza")
r4 = srv._anotar_orquestador(False, "codigo 3221225786")
r5 = srv._anotar_orquestador(False, "codigo 3221225786")
ok(not r4 and not r5 and len(avisos) == 1, "no repite el aviso cada 20 min (seria ruido)")
avisos.clear()
r6 = srv._anotar_orquestador(True, "")
ok(r6 and len(avisos) == 1 and "vuelve" in avisos[0], "avisa cuando se recupera")
ok(srv._orq_fallos == 0, "y la cuenta vuelve a cero")
avisos.clear()
srv._anotar_orquestador(False, "x"); srv._anotar_orquestador(True, "")
ok(not avisos, "un fallo aislado seguido de exito no avisa de nada")
avisos.clear()
srv._orq_fallos = 0
for _ in range(5): srv._anotar_orquestador(False, "no esta")
ok(not avisos and srv._orq_fallos == 0, "si el orquestador no esta instalado, no avisa")
# ── El cerrojo: que no corran dos cargas a la vez ───────────────────────────
print()
print("EL CERROJO DEL ORQUESTADOR")
sys.path.insert(0, os.path.join(RAIZ, "STScrap", "stabletrack_scraper"))
_antes = os.getcwd()
os.chdir(os.path.join(RAIZ, "STScrap", "stabletrack_scraper"))
try:
    import orquestador as orq
    c = orq._CERROJO
    try:
        os.remove(c)
    except Exception:
        pass
    ok(orq._tomar_cerrojo(), "una carga toma el cerrojo")
    ok(not orq._tomar_cerrojo(), "la segunda NO corre mientras la primera trabaja")
    ok(orq._proceso_vivo(os.getpid()), "sabe que un proceso vivo esta vivo")
    orq._soltar_cerrojo()
    ok(orq._tomar_cerrojo(), "al soltarlo, la siguiente ya puede")
    orq._soltar_cerrojo()

    # Un cerrojo cuyo dueño murio de golpe no puede bloquear 45 minutos.
    fd = os.open(c, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.write(fd, b"999998")
    os.close(fd)
    ok(not orq._proceso_vivo(999998), "sabe que un proceso muerto esta muerto")
    ok(orq._tomar_cerrojo(), "un cerrojo huerfano se toma ENSEGUIDA, sin esperar")
    orq._soltar_cerrojo()
    ok(not os.path.exists(c), "y al terminar no deja el cerrojo puesto")

    # carga_diaria completa: si no puede tomarlo, devuelve saltada y no trabaja.
    fd = os.open(c, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)
    r_ = orq.carga_diaria()
    ok(r_.get("saltada") is True and r_.get("carreras") == 0,
       "carga_diaria se salta de verdad cuando el cerrojo esta puesto")
    orq._soltar_cerrojo()
except Exception as e:
    ok(False, "el cerrojo reventó: %s" % e)
finally:
    os.chdir(_antes)

print("=" * 60)
print("FALLARON: %d" % len(fallos) if fallos else "TODO BIEN")
sys.exit(1 if fallos else 0)
