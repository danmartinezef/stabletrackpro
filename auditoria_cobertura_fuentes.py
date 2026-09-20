# -*- coding: utf-8 -*-
"""Que las listas escritas a mano de fuentes NO se queden viejas en silencio.

Este programa tiene un fallo que se repite con caras distintas: una lista
escrita a mano que envejece y nadie se entera. Ya paso con las pistas de Stake,
con las que se saltaba la auditoria, y con `TVG_SIN_COBERTURA`. El 20 sep 2026
volvio a pasar con dos listas mas, y el sintoma fue Danny preguntando por que se
resuelven menos carreras de las que son.

Lo que se encontro ese dia, y que esta prueba vigila:

  · `TVG_SIN_COBERTURA` tenia "ALB" (el codigo al que TVG traduce Albuquerque)
    cuando en NUESTRA base el hipodromo esta guardado como "ABQ". El conjunto se
    compara contra el codigo de la base, asi que esa linea no coincidia con nada:
    llevaba meses sin hacer absolutamente nada. 89 carreras sin dividendos.

  · 13 de las 36 pistas marcadas "TVG no la cubre, que la tome OTB" NO tienen id
    de OTB. O sea que el codigo promete un respaldo que no existe. Ahi caen
    Plainridge Park, Pocono Downs, Emerald Downs, Fairmount Park, Camarero.

Ninguna de las dos cosas rompe nada visible: simplemente no se resuelve una
carrera, y eso solo duele el dia que alguien tiene un ticket encima.

Esto no toca la red ni la base: solo compara las listas con lo que hay guardado.

    python auditoria_cobertura_fuentes.py
"""
import os
import sqlite3
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_AQUI, "STScrap", "stabletrack_scraper"))

# La base buena es la de mas afuera (dentro de un worktree suele quedar una de
# pruebas, vacia y de hace dias).
RAIZ, _busca = None, _AQUI
for _ in range(6):
    if os.path.exists(os.path.join(_busca, "stabletrack.db")):
        RAIZ = _busca
    _padre = os.path.dirname(_busca)
    if _padre == _busca:
        break
    _busca = _padre
if RAIZ is None:
    print("No encuentro stabletrack.db.")
    sys.exit(2)

from scraper_otb import OTB_IDS
import daemon_resultados as dr

con = sqlite3.connect(os.path.join(RAIZ, "stabletrack.db"))
con.row_factory = sqlite3.Row
en_base = {r["codigo"]: (r["nombre"] or "") for r in
           con.execute("SELECT codigo, nombre FROM hipodromos")}
# Cuantas carreras corridas tiene cada una, para saber si importa.
corridas = {r["codigo"]: r["n"] for r in con.execute("""
    SELECT h.codigo, COUNT(*) n FROM carreras c
      JOIN hipodromos h ON h.id = c.id_hipodromo
     WHERE c.fecha >= date('now', '-30 day') GROUP BY h.codigo""")}

fallos = []


def prueba(nombre, cond, detalle=""):
    print("  %-5s %s%s" % ("OK" if cond else "FALLA", nombre,
                           ("\n        " + detalle) if detalle and not cond else ""))
    if not cond:
        fallos.append(nombre)


print("=" * 70)
print("  LAS LISTAS DE FUENTES, CONTRA LA REALIDAD")
print("  base: %s" % os.path.join(RAIZ, "stabletrack.db"))
print("=" * 70)
print()

print("1. LA LISTA ESTA ESCRITA EN EL IDIOMA DE LA BASE, NO EN EL DE TVG")
# `TVG_SIN_COBERTURA` se compara contra el codigo de NUESTRA base. Si alguien
# escribe ahi el codigo al que TVG traduce la pista, la linea no coincide con
# nada y no hace absolutamente nada — callada. Es lo que pasaba con "ALB": TVG
# llama ALB a lo que nosotros guardamos como ABQ, y esa linea llevaba meses sin
# servir para nada mientras Albuquerque acumulaba 128 carreras sin dividendos.
#
# Esto NO se adivina por parecido de nombres (probarlo asi daba falsos: "SUN"
# contra "Sunshine Coast"). Se mira contra el mapa de traduccion, que es un dato
# exacto: si el codigo esta ahi como DESTINO y el ORIGEN si existe en la base,
# la lista esta escrita al reves.
al_reves = []
for tvg_cod, nuestro in getattr(dr, "TVG_A_NUESTRO", {}).items():
    if nuestro in dr.TVG_SIN_COBERTURA and nuestro not in en_base and tvg_cod in en_base:
        al_reves.append((nuestro, tvg_cod, en_base[tvg_cod]))
prueba("ningun codigo de la lista es el nombre que le da TVG",
       not al_reves,
       "\n        ".join("dice '%s' (como lo llama TVG) pero en la base es '%s' (%s)"
                         % f for f in al_reves))

print()
print("2. LO QUE SE MANDA A OTB, OTB LO PUEDE ATENDER")
sin_red = [(c, en_base.get(c, ""), corridas.get(c, 0))
           for c in sorted(dr.TVG_SIN_COBERTURA)
           if c not in OTB_IDS and c in en_base]
activas = [x for x in sin_red if x[2] > 0]
print("     de %d pistas marcadas 'que la tome OTB', %d no tienen id de OTB"
      % (len(dr.TVG_SIN_COBERTURA), len(sin_red)))
if sin_red:
    print("     (sin id de OTB, el respaldo no existe: la carrera no se resuelve)")
    for c, nom, n in sorted(sin_red, key=lambda x: -x[2]):
        print("       %-5s %-28s %3d carreras en los ultimos 30 dias" % (c, nom[:28], n))
prueba("ninguna pista ACTIVA se manda a un respaldo que no existe",
       not activas,
       "%d pistas con carreras recientes y sin respaldo: %s"
       % (len(activas), ", ".join(x[0] for x in activas)))

print()
print("3. LAS PISTAS QUE NUNCA RESUELVEN, SEÑALADAS")
filas = con.execute("""
    SELECT h.codigo, h.nombre, COUNT(*) n,
           SUM(CASE WHEN p.id_carrera IS NULL THEN 1 ELSE 0 END) sin
      FROM carreras c
      JOIN hipodromos h ON h.id = c.id_hipodromo
      LEFT JOIN pagos_carrera p ON p.id_carrera = c.id AND p.ganador_num != ''
     WHERE c.fecha >= date('now', '-30 day')
     GROUP BY h.codigo HAVING n >= 10 AND sin = n
     ORDER BY n DESC""").fetchall()
print("     pistas con >=10 carreras y CERO dividendos en 30 dias: %d" % len(filas))
for r in filas[:15]:
    marca = []
    if r["codigo"] in dr.TVG_SIN_COBERTURA:
        marca.append("marcada sin-TVG")
    if r["codigo"] in OTB_IDS:
        marca.append("tiene OTB")
    print("       %-5s %-28s %3d carreras   %s"
          % (r["codigo"], (r["nombre"] or "")[:28], r["n"],
             " · ".join(marca) or "sin respaldo de ningun tipo"))
# Una pista que tiene OTB y aun asi no resuelve NINGUNA es un error de verdad,
# no una falta de cobertura.
con_otb_y_cero = [r["codigo"] for r in filas if r["codigo"] in OTB_IDS]
prueba("ninguna pista CON id de OTB se queda en cero", not con_otb_y_cero,
       "tienen OTB y no resuelven ni una: %s" % ", ".join(con_otb_y_cero))

con.close()
print()
print("=" * 70)
print("FALLAN: %d" % len(fallos))
for f in fallos:
    print("   ·", f)
print()
print("Recordatorio: 'sin respaldo de ningun tipo' no siempre es un error — hay")
print("pistas que ninguna de nuestras dos fuentes publica. Pero tiene que estar")
print("A LA VISTA, no escondido en una lista que nadie vuelve a leer.")
sys.exit(1 if fallos else 0)
