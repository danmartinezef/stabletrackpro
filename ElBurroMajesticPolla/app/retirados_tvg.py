# -*- coding: utf-8 -*-
"""LOS RETIRADOS, DE QUIEN DE VERDAD LOS SABE.

POR QUE HIZO FALTA OTRA FUENTE
------------------------------
La pagina del programa -de donde salen las carreras, los caballos y las
horas- no dice quien se retiro. Lo parecia: tiene una columna al lado de cada
caballo donde a veces hay algo escrito. Pero eso es otra cosa:

    (vacio)             corre
    (Also-eligible)     lista de espera
    (Main Track only)   corre si la carrera se sale de la grama

Ninguna de las tres es un retiro, y la que si lo seria -(Scratched)- esa
pagina casi nunca la pone. El dia de Lone Star lo enseño sin lugar a dudas:
la pagina no marcaba ni uno, y de las ocho carreras seis tenian retirados.

Esto no es un detalle de pantalla. Un caballo retirado al que nadie marca se
queda eligible en la pizarra y alguien lo juega creyendo que corre.

QUIEN SI LOS SABE
-----------------
La casa de apuestas. Un retiro le cambia los pagos y le devuelve el dinero a
quien lo habia jugado, asi que lo sabe en el minuto y no se puede permitir
equivocarse. De ahi se leen aqui, y de ahi salen los de StableTrackPro desde
hace tiempo.

QUE DEVUELVE, Y QUE NO
----------------------
Solo los de HOY. La lista que publica es la del dia corriendo; para el
programa de pasado mañana no sirve, y ahi no hay retirados que valgan todavia
de todas formas.

Si no contesta, devuelve vacio y nadie se entera: el sistema sigue con lo que
tenia. Un retiro que no llega es malo; inventarse que no hay ninguno porque
se cayo una pagina seria peor.
"""
from __future__ import annotations

from datetime import date, timedelta

import httpx

DONDE = "https://api.tvg.com/cosmo/v1/graphql"

CABECERAS = {
    "Content-Type": "application/json",
    "Accept": "application/json",
    "Origin": "https://www.tvg.com",
    "Referer": "https://www.tvg.com/",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
    ),
}

# Se pide lo justo: que pista, que carrera, y de cada numero si se retiro.
CONSULTA = """
{
  races(profile: "PORT-Generic", filter: {allRaceClasses: true}) {
    number
    track { code }
    bettingInterests { biNumber runners { scratched } }
  }
}
"""

# Las pistas donde ellos y nosotros le decimos distinto a la misma. Salvo
# estas, el codigo es el mismo en los dos lados. La lista viene de
# StableTrackPro, que lleva años tropezando con ellas.
COMO_LE_DICEN_ELLOS: dict[str, str] = {
    "PHI": "PRX",   # Parx Racing
    "FP": "FMT",    # Fairmount Park
    "ASN": "ASD",   # Assiniboia Downs
    "IJN": "IND",   # Horseshoe Indianapolis
    "MR": "MNT",    # Monticello Raceway
    "OGM": "OGR",   # Oak Grove Racing
    "PRC": "PGR",   # Plainridge Park
    "RUN": "RNA",   # Running Aces
    "SCD": "SCI",   # Scioto Downs
    "STG": "SGH",   # Saratoga Harness
    "M": "MEA",     # Meadowlands
    "NFL2": "NFL",  # Northfield Park
    "CHT": "CT",    # Charles Town
    "RD": "BTP",    # Belterra Park
    "ABQ": "ALB",   # Albuquerque Downs
}

ESPERA_SEGUNDOS = 20


def _nuestro_codigo(suyo: str) -> str:
    return COMO_LE_DICEN_ELLOS.get(suyo.strip().upper(), suyo.strip().upper())


def retirados_de(codigo_pista: str, fecha: str) -> dict[int, set[str]]:
    """{numero de carrera: {numeros retirados}} para esa pista, de su tarjeta.

    SIRVE PARA HOY Y PARA AYER, y lo segundo no es un descuido. El dia del
    servidor cambia a medianoche en Londres, que son las siete de la tarde en
    Nueva York y las seis en Texas: justo cuando empiezan las carreras de la
    noche. Una pista americana sigue corriendo su tarjeta de ayer durante
    horas despues de que aqui ya sea manana, y mirando solo hoy los retiros
    de las ultimas carreras no se leerian nunca.

    Mas atras no: lo que se publica es la tarjeta que esta corriendo, y darla
    por buena para la semana pasada seria marcar retiros que no son.
    """
    hoy = date.today()
    if fecha not in (hoy.isoformat(), (hoy - timedelta(days=1)).isoformat()):
        return {}

    nuestro = codigo_pista.strip().upper()
    try:
        respuesta = httpx.post(
            DONDE, headers=CABECERAS, json={"query": CONSULTA}, timeout=ESPERA_SEGUNDOS
        )
        respuesta.raise_for_status()
        carreras = (respuesta.json().get("data") or {}).get("races") or []
    except Exception:
        # Ni un retiro inventado ni un error a media jornada: se devuelve
        # vacio y el sistema se queda con lo que ya tenia.
        return {}

    fuera: dict[int, set[str]] = {}
    for carrera in carreras:
        pista = ((carrera.get("track") or {}).get("code") or "").strip()
        if not pista or _nuestro_codigo(pista) != nuestro:
            continue
        try:
            numero = int(carrera.get("number"))
        except (TypeError, ValueError):
            continue

        retirados = set()
        for apuesta in carrera.get("bettingInterests") or []:
            corredores = apuesta.get("runners") or []
            if not any(c.get("scratched") for c in corredores):
                continue
            suyo = apuesta.get("biNumber")
            if suyo is None:
                continue
            retirados.add(str(suyo).strip().upper())
        if retirados:
            fuera[numero] = retirados
    return fuera
