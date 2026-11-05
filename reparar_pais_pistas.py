# -*- coding: utf-8 -*-
"""Le pone su pais de verdad a las pistas que quedaron guardadas como "USA".

QUE ESTABA MAL
  Medido el 26 oct 2026 en el servidor: de 297 pistas con pais "USA", vacio o
  "Sin país", unas 180 eran de afuera -Australia, Francia, Inglaterra, Irlanda,
  Japon, Corea, Hong Kong- y una docena de Canada. Hong Kong Sha Tin, Ascot,
  Chantilly, Punchestown, Woodbine Mohawk: todas "USA".

  La causa ya esta arreglada (b7c5142): Equibase y HRN le ponian "USA" a todo lo
  que listaban, y el primero que nombraba una pista le fijaba el pais para
  siempre. Pero eso solo endereza lo que entra de nuevo, y TVG muchas veces manda
  el nombre pelado, sin prefijo de pais. Lo ya guardado se quedaba mal. Para eso
  es este script.

POR QUE IMPORTA
  · El pais elige el huso horario cuando la fuente no manda la hora exacta
    (`zona_de_pista`). Con "USA" a una pista australiana le toca Nueva York.
  · Es el dato con el que se separa lo de USA y Canada de lo de afuera.

DE DONDE SALE CADA PAIS
  Del nombre de la pista y de como arma TVG sus codigos: A##, L## y S## son
  australianas; las que terminan en "D" son inglesas o irlandesas; Z?N, de Nueva
  Zelanda. Las que no se pueden asegurar NO se tocan (ver DUDOSAS): equivocarse
  es cambiarle la hora a una carrera.

QUE NO HACE
  · No pisa un pais ya concreto: solo cambia lo que hoy dice "USA", vacio o
    "Sin país". Correrlo dos veces no cambia nada la segunda.
  · No toca las carreras. Su `hora_utc` casi siempre viene hecha de la fuente.

Guarda lo que habia en un .json al lado de la base, para poder deshacerlo.

Se corre:   python reparar_pais_pistas.py [ruta/a/stabletrack.db]
"""

import json
import os
import sqlite3
import sys
from datetime import datetime

AU = """A02 A03 A04 A06 A11 A18 A22 A28 A31 A33 A37 A45 A46 A50 A52 A53 A58 A64
        A72 A75 A76 A78 A80 A83 A86 A89 A90 A91 A94 A99
        L04 L08 L09 L11 L16 L17 L20 L21 L28 L31 L32 L35 L36 L40 L47 L63 M23
        S12 S15 S21 S23 S24 S27 S29 S32 S34 S35 S36 S37 S38 S45 S49 S51 S54
        S60 S61 S63 S66 S68 S69 S72 S73 S74"""
NZ = """ASB ELR GOE HWR M6N MAM OTK R1N RCT TOH TRE TRN WD1 WGT WVY Z4N ZEN ZGN
        ZLN"""
GB = """AOD AXD BAD BOD BSD CQD CTD CZD E1D FXD GXD HED HJD HQD HXD KSD LJX MSD
        NAD NGD PDX RRD SID SSD UTD WTD WWD GQD"""
IE = "B9D F9D G9D H1D H3D I5X I8D I9D L9D N9D NSD Q0D S9D WXD"
FR = """AMI ANG AUT CAP CAV CHR CHY CRA DAX DPP FBL GAL HYE LBS LCH LCL LIG LMN LYP
        LYV MOU MPV MRS NAN NNC P7D RAM REI ROU SDP SNP STC STR TOU VIR VMD"""
SE = "AMA AXE BON BPG GGG JGR ORO RAT SOT"
NO = "FS0 JA0 KL1 OP0 SO0"
DK = "AL0 SE0"
CA = "AJX CND CON DPR EVG FLM FRT GRV HNH KP3 LBG TRV WBS WFR"
JP = "JP3 JP4"
KR = "KRY SK3 SKB SKS"
HK = "HKH HKS"
ZA = "XDD XED"
MY = "MS2"
AE = "ABU"
# Guardadas "Sin país" que si son de Estados Unidos.
US = "CHS DL3 DM3 ELS IJP SX5 VER"

# No se tocan: no hay como asegurar de donde son.
#   ASP "Ascot"            hay otras dos Ascot (AOD inglesa, A04 australiana)
#   PHH/TI1 "Phar Lap"     nombre de un caballo, no de una pista conocida
#   SAS, SRR, TKT          ni el nombre ni el codigo lo dicen
DUDOSAS = "ASP PHH TI1 SAS SRR TKT"

PAIS = {}
for _pais, _codigos in (("AU", AU), ("NZ", NZ), ("GB", GB), ("IE", IE),
                        ("FR", FR), ("SE", SE), ("NO", NO), ("DK", DK),
                        ("CA", CA), ("JP", JP), ("KR", KR), ("HK", HK),
                        ("ZA", ZA), ("MY", MY), ("AE", AE), ("USA", US)):
    for _c in _codigos.split():
        assert _c not in PAIS, "codigo repetido en dos paises: " + _c
        assert _c not in DUDOSAS.split(), "codigo dudoso con pais: " + _c
        PAIS[_c] = _pais


def reparar(ruta_db):
    con = sqlite3.connect(ruta_db, timeout=30)
    filas = con.execute(
        "SELECT id, codigo, nombre, pais FROM hipodromos "
        "WHERE pais IN ('USA', '', 'Sin país', 'Sin pais') OR pais IS NULL").fetchall()
    cambios = []
    for _id, cod, nom, pais in filas:
        nuevo = PAIS.get((cod or "").strip().upper())
        if nuevo and nuevo != (pais or ""):
            cambios.append({"id": _id, "codigo": cod, "nombre": nom,
                            "antes": pais, "despues": nuevo})
    if not cambios:
        print("Nada que cambiar: ya estaban bien.")
        return 0

    respaldo = os.path.join(os.path.dirname(os.path.abspath(ruta_db)),
                            "pais_pistas_antes_%s.json"
                            % datetime.now().strftime("%Y%m%d_%H%M%S"))
    with open(respaldo, "w", encoding="utf-8") as f:
        json.dump(cambios, f, ensure_ascii=False, indent=1)

    with con:
        for c in cambios:
            con.execute("UPDATE hipodromos SET pais = ? WHERE id = ? "
                        "AND (pais IN ('USA', '', 'Sin país', 'Sin pais') OR pais IS NULL)",
                        (c["despues"], c["id"]))
    por_pais = {}
    for c in cambios:
        por_pais[c["despues"]] = por_pais.get(c["despues"], 0) + 1
    print("%d pistas corregidas: %s" % (len(cambios), ", ".join(
        "%s %d" % kv for kv in sorted(por_pais.items(), key=lambda kv: -kv[1]))))
    print("Lo que habia quedo en", respaldo)
    con.close()
    return len(cambios)


if __name__ == "__main__":
    ruta = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "stabletrack.db")
    reparar(ruta)
