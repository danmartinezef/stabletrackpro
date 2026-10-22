# -*- coding: utf-8 -*-
"""LOS CABALLOS, CON UN DÍA O DOS DE ANTELACIÓN.

    py herramientas/traer_caballos.py 2026-10-23 BEL
    py herramientas/traer_caballos.py 2026-10-23 BEL --visible

Yo creía que los caballos sólo se sabían el mismo día. **No es así**: Danny lo
comprobó y tiene razón — en el calendario, la página de cada carrera de mañana
ya trae sus corredores. Lo verifiqué con Belmont Park: la carrera 1 del 23 de
octubre ya lista a Trinitarian, Mcmoon, Mindful Leo y Private Banker.

Así que esto entra a las **últimas 6 carreras** de una pista y se trae, de cada
una, el número y el nombre de cada caballo, más su hora exacta de salida.

DE DÓNDE SALE CADA COSA
-----------------------
La hora NO se lee del texto de la página: sale del propio enlace de la carrera,
que lleva dentro la marca de tiempo en milisegundos. Es mejor fuente que
cualquier texto, porque no depende del idioma de la página ni del reloj de
quien la mire.

Los caballos se leen del mercado de ganador, que es donde están listados como
«3. Trinitarian». Se cogen de ahí y no de la tabla de apuestas porque esa lista
está en todas las carreras, tengan o no cuotas puestas todavía.

Hace falta que el calendario de ese día ya se haya leído
(`traer_calendario.py`), porque de ahí salen los enlaces de cada carrera.

Deja el resultado en `datos/stake/caballos_<fecha>_<PISTA>.json`.
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from herramientas.traer_calendario import _abrir_chrome, DESTINO  # noqa: E402

CARRERAS_POR_JORNADA = 6
BASE = "https://stake.com"

# De la página, los corredores. Están escritos «3. Trinitarian», uno por línea.
# Se para en cuanto aparece el comentario de los pronósticos (que repite los
# nombres en mayúsculas y estropearía la lista).
SACAR_CABALLOS = r"""
const texto = document.body.innerText || '';
const lineas = texto.split('\n').map(s => s.trim());
const vistos = new Map();
for (const l of lineas) {
  const m = l.match(/^(\d{1,2})\.\s+([A-Za-zÁÉÍÓÚÑáéíóúñ'`\-\. ]{2,40})$/);
  if (!m) continue;
  const numero = m[1];
  const nombre = m[2].trim();
  if (/^[A-ZÁÉÍÓÚÑ\s'`\-\.]+$/.test(nombre) && nombre.length > 12) continue;
  if (!vistos.has(numero)) vistos.set(numero, nombre);
}
return JSON.stringify([...vistos.entries()].map(([numero, nombre]) => ({numero, nombre})));
"""


def _calendario_de(fecha: str) -> dict:
    ruta = DESTINO / f"{fecha}.json"
    if not ruta.exists():
        raise SystemExit(
            f"No tengo el calendario del {fecha}.\n"
            f"Córrelo primero:  py herramientas/traer_calendario.py {fecha}"
        )
    return json.loads(ruta.read_text(encoding="utf-8"))


def _pista_de(calendario: dict, codigo: str) -> dict:
    """La pista que casa con ese código del sistema (BEL, KEE…)."""
    from app.pistas import codigo_por_nombre

    for p in calendario.get("pistas", []):
        if codigo_por_nombre(p.get("nombre", "")) == codigo.upper():
            return p
    raise SystemExit(
        f"En el calendario del {calendario['fecha']} no encuentro ninguna pista "
        f"que sea «{codigo}». Mira el archivo o prueba con otro código."
    )


def traer(fecha: str, codigo: str, visible: bool = False) -> dict:
    calendario = _calendario_de(fecha)
    pista = _pista_de(calendario, codigo)

    ultimas = sorted(pista["carreras"])[-CARRERAS_POR_JORNADA:]
    detalle = pista.get("detalle", {})
    if not detalle:
        raise SystemExit(
            "Ese calendario es de antes y no guardó los enlaces de cada carrera.\n"
            f"Vuelve a leerlo:  py herramientas/traer_calendario.py {fecha}"
        )

    print(f"{pista['nombre']} ({codigo}) — últimas 6: {ultimas}")
    conductor = _abrir_chrome(visible)
    salida = []
    try:
        for orden, numero in enumerate(ultimas, start=1):
            info = detalle.get(str(numero), {})
            enlace = info.get("enlace", "")
            if not enlace:
                print(f"  carrera {numero}: sin enlace, la salto")
                continue

            url = enlace if enlace.startswith("http") else BASE + enlace
            conductor.get(url)
            time.sleep(6)

            pagina = conductor.page_source.lower()
            if "just a moment" in pagina or "un momento" in pagina:
                raise SystemExit(
                    "\nEstá pidiendo la casilla de «no soy un bot». Córrelo una "
                    "vez con --visible y márcala."
                )

            caballos = json.loads(conductor.execute_script(SACAR_CABALLOS))
            cuando = info.get("cuando")
            hora_utc = (
                datetime.fromtimestamp(cuando / 1000, tz=timezone.utc)
                .replace(tzinfo=None)
                .isoformat(timespec="seconds")
                if cuando
                else ""
            )
            print(f"  {orden}ª (carrera {numero}): {len(caballos)} caballos · {hora_utc} UTC")
            salida.append(
                {
                    "numero": numero,
                    "orden": orden,
                    "hora_utc": hora_utc,
                    "caballos": caballos,
                }
            )
    finally:
        try:
            conductor.quit()
        except Exception:
            pass

    datos = {
        "fecha": fecha,
        "pista": codigo.upper(),
        "nombre": pista["nombre"],
        "mirado": datetime.now().isoformat(timespec="seconds"),
        "carreras": salida,
    }
    archivo = DESTINO / f"caballos_{fecha}_{codigo.upper()}.json"
    archivo.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Guardado en {archivo}")
    return datos


def main() -> int:
    argumentos = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(argumentos) < 2:
        print(__doc__)
        return 2
    traer(argumentos[0], argumentos[1], "--visible" in sys.argv)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
