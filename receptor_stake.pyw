"""Receptor de Stake como SERVICIO APARTE.

Por qué existe: el receptor que recibe los avisos del userscript de Tampermonkey
vivía DENTRO de la app de escritorio. Si la app se cerraba o se reiniciaba, el
receptor moría con ella y el navegador empezaba a decir "receptor no responde" —
o sea que Stake, que es la señal más rápida para cerrar apuestas, se caía por algo
que no tiene nada que ver con Stake. Pasó de verdad el 13 ago 2026.

Esto lo saca de ahí: corre solo, sin ventana, y no depende de que nadie tenga la
app abierta.

NO duplica nada. Llama exactamente a la misma función del programa
(`_iniciar_receptor_stake`), así que escribe los mismos archivos, con el mismo
formato, y cualquier arreglo futuro vale para los dos caminos a la vez. Si fueran
dos implementaciones distintas terminarían separándose con el tiempo.

Convivencia: el receptor de la app ya sabe que, si el puerto está tomado, avisa y
sigue. O sea que da igual quién arranque primero — manda el que tomó el puerto y
el otro no estorba.

Para que arranque solo con Windows: crear un acceso directo a este archivo en
    shell:startup
(pegar esa dirección en la barra del explorador y soltar ahí el acceso directo).
"""
import os
import sys
import time

_DIR = os.path.dirname(os.path.abspath(__file__))
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

LOG = os.path.join(_DIR, "receptor_stake.log")


def _anotar(texto):
    """Deja rastro en un archivo: corre sin consola, así que si algo falla no hay
    dónde verlo si no se escribe."""
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {texto}\n")
    except Exception:
        pass


def main():
    # UNA SOLA COPIA. El 15 ago 2026 había dos de estas corriendo, arrancadas con
    # un segundo de diferencia. La segunda no rompía nada —al encontrar el puerto
    # tomado se quedaba "de reserva"— pero cargaba el programa entero en memoria
    # para no hacer nada. Se comprueba ANTES de importar, que es lo que pesa.
    try:
        from instancia_unica import solo_una_copia
        if not solo_una_copia("receptor_stake"):
            _anotar("ya hay otro receptor corriendo; este no arranca")
            return 0
    except Exception:
        pass      # sin candado se sigue igual: un duplicado es mejor que no arrancar

    try:
        import StableTrackPro as core
    except Exception as e:
        _anotar(f"no se pudo cargar el programa: {e}")
        return 1

    try:
        core._iniciar_receptor_stake()
    except Exception as e:
        _anotar(f"no se pudo abrir el receptor: {e}")
        return 1

    # Comprobar que de verdad quedó escuchando antes de cantar victoria.
    time.sleep(1.5)
    if core._stake_receptor_vivo():
        _anotar("receptor escuchando en el puerto 8080")
    else:
        _anotar("el puerto 8080 ya estaba tomado (probablemente por la app): "
                "este proceso queda de reserva")

    # El receptor corre en hilos daemon: hay que mantener vivo el proceso.
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    sys.exit(main() or 0)
