# -*- coding: utf-8 -*-
"""QUÉ SE CORRE HOY, MAÑANA Y PASADO. Lo lee del calendario adelantado.

EL PROBLEMA QUE RESUELVE
------------------------
Danny: *"las carreras no pueden cargarse el mismo día, no da tiempo de armar la
polla, pagar y confirmar y todo"*. Y tiene razón: los scrapers de
StableTrackPro traen el programa de un día ESE MISMO día, de madrugada. Para
abrir la polla del sábado el jueves hace falta otra fuente.

Stake publica su calendario con días de antelación, y con direcciones que se
pueden pedir una por una:

    .../calendar/today          lo de hoy
    .../calendar/tomorrow       lo de mañana
    .../calendar/2026-10-24     de pasado mañana en adelante, por fecha

De ahí sale LO QUE HACE FALTA PARA ARMAR LA JORNADA CON DÍAS DE ANTELACIÓN:
qué hipódromos corren ese día y cuántas carreras tiene cada uno. Los caballos
no: esos aparecen después, y se traen de StableTrackPro cuando estén.

POR QUÉ ESTO CORRE CON EL PYTHON DEL SISTEMA Y NO CON EL DE EL BURRO
--------------------------------------------------------------------
Stake está detrás de Cloudflare: una petición normal se come un 403 «Just a
moment» (comprobado). Hace falta un Chrome de verdad con la sesión ya pasada,
que es justo lo que StableTrackPro tiene montado desde hace meses
(`undetected-chromedriver` + un perfil propio donde viven las cookies, que
duran semanas).

Así que esto se ejecuta con el MISMO Python de StableTrackPro, que ya tiene esa
librería, y usa una COPIA de su perfil de Chrome —una copia, porque dos Chrome
no pueden abrir la misma carpeta de perfil a la vez y el daemon de Stake está
corriendo—. El Burro no abre navegadores: solo lee el archivo que esto deja.

    py herramientas/traer_calendario.py mañana
    py herramientas/traer_calendario.py 2026-10-24
    py herramientas/traer_calendario.py hoy mañana 2026-10-24     (varios de una)
    py herramientas/traer_calendario.py --visible mañana          (para ver qué pasa)

Deja un archivo por día en `datos/stake/<fecha>.json`.

LA PRIMERA VEZ HAY QUE MARCAR UNA CASILLA, Y LA TIENES QUE MARCAR TÚ
--------------------------------------------------------------------
Cloudflare enseña una pantalla de «Verifique que es un ser humano» con una
casilla. Eso es, literalmente, una comprobación de que al otro lado hay una
persona: no es algo que deba saltarse un programa, y yo no lo hago.

Probé a heredar la sesión ya pasada de StableTrackPro copiando su cookie
`cf_clearance` (que existe y se puede leer aunque Chrome tenga el archivo
abierto, usando SQLite en modo `immutable`). No sirve: esa prueba va atada al
navegador donde se hizo, así que en otro Chrome Cloudflare vuelve a preguntar.
El intento se quedó en el código porque no cuesta nada y, si algún día deja de
estar atada, funcionará solo.

Así que es igual que cuando montaste el daemon de Stake:

    py herramientas/traer_calendario.py --visible

Se abre una ventana, marcas la casilla una vez, y ya. La sesión dura semanas
—lo comprobaste tú con el daemon—, y a partir de ahí esto corre solo, sin
ventana, todas las veces que haga falta.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
STABLETRACK = Path(
    os.getenv("STABLETRACK_DIR", r"C:\Users\valen05\Desktop\stabletrack")
)
PERFIL_ORIGINAL = STABLETRACK / "stabletrack_stake_chrome"
PERFIL_COPIA = RAIZ / "datos" / "chrome_stake"
DESTINO = RAIZ / "datos" / "stake"

# Galope y harness, las dos pestañas, como hace el daemon de Stake.
CALENDARIOS = [
    "https://stake.com/sports/racing/horse-racing/americas/calendar/{dia}",
    "https://stake.com/sports/racing/horse-racing/all/calendar/{dia}",
]

# Baja la página hasta el fondo recogiendo las pistas. Es el mismo problema que
# resolvió StableTrackPro en su día: el calendario carga a medida que uno baja,
# y lo que está debajo del borde NO EXISTE en el documento hasta que se llega.
BARRIDO = r"""
const cb = arguments[arguments.length - 1];
const encontrados = new Map();

const recoger = () => {
  document.querySelectorAll('a[href*="/meeting/"]').forEach((a) => {
    if (a.closest('nav, [class*="sidebar"]')) return;
    const href = a.getAttribute('href') || a.href || '';
    // El enlace lleva DOS marcas de tiempo en milisegundos: la del día de la
    // reunión y la de LA CARRERA. La segunda es su hora exacta de salida, y
    // vale más que cualquier texto: no depende del idioma de la página ni del
    // reloj de quien la mire.
    const m = href.match(/\/meeting\/(\d+)-[^/]+\/(\d+)-([a-z0-9-]+?)-r(\d+)-/i);
    if (!m) return;
    const texto = (a.textContent || '').replace(/\s+/g, ' ').trim();
    const hora = (texto.match(/\b([0-2]?\d:[0-5]\d)\b/) || [])[1] || '';
    encontrados.set(m[3] + '|' + m[4], {
      pista: m[3],
      carrera: parseInt(m[4], 10),
      hora: hora,
      cuando: parseInt(m[2], 10),
      enlace: href
    });
  });
};

const buscarCaja = () => {
  const a = document.querySelector('a[href*="/meeting/"]');
  for (let e = a; e; e = e.parentElement) {
    if (e.scrollHeight > e.clientHeight + 50) {
      const ov = getComputedStyle(e).overflowY;
      if (ov === 'auto' || ov === 'scroll' || e === document.scrollingElement) return e;
    }
  }
  return document.scrollingElement || document.documentElement;
};

let quietas = 0, altoAntes = 0;
const vuelta = () => {
  recoger();
  const caja = buscarCaja();
  const alto = caja.scrollHeight;
  caja.scrollTop = caja.scrollHeight;
  if (alto === altoAntes) quietas += 1; else quietas = 0;
  altoAntes = alto;
  if (quietas >= 3) { recoger(); cb(JSON.stringify([...encontrados.values()])); return; }
  setTimeout(vuelta, 700);
};
setTimeout(vuelta, 1200);
"""


def _que_dia(palabra: str) -> tuple[str, str]:
    """De «mañana» o «2026-10-24» saca (trozo de la URL, fecha real)."""
    p = palabra.strip().lower()
    if p in ("hoy", "today"):
        return "today", date.today().isoformat()
    if p in ("mañana", "manana", "tomorrow"):
        return "tomorrow", (date.today() + timedelta(days=1)).isoformat()
    try:
        d = date.fromisoformat(p)
    except ValueError:
        raise SystemExit(f"No entiendo «{palabra}». Usa hoy, mañana o 2026-10-24.")
    if d == date.today():
        return "today", d.isoformat()
    if d == date.today() + timedelta(days=1):
        return "tomorrow", d.isoformat()
    return d.isoformat(), d.isoformat()


def _copiar_cookies() -> bool:
    """Trae la sesión de Stake YA PASADA de StableTrackPro, sin pararle nada.

    El reto de Cloudflare se pasa una vez y la prueba queda en una cookie
    (`cf_clearance`) que dura semanas. StableTrackPro ya la tiene: su daemon de
    Stake lleva meses con esa sesión.

    El problema es que esa cookie vive en un archivo que Chrome tiene ABIERTO,
    y Windows no deja copiarlo así (`WinError 32`). Pero el archivo es una base
    SQLite, y SQLite sí deja leerla en modo `immutable`: se abre de solo
    lectura, se copia con su propia función de respaldo y listo. Ni se para el
    daemon ni se le toca un archivo.
    """
    origen = PERFIL_ORIGINAL / "Default" / "Network" / "Cookies"
    if not origen.exists():
        return False

    destino = PERFIL_COPIA / "Default" / "Network" / "Cookies"
    destino.parent.mkdir(parents=True, exist_ok=True)
    try:
        import sqlite3

        de = sqlite3.connect(f"file:{origen.as_posix()}?mode=ro&immutable=1", uri=True)
        cuantas = de.execute(
            "SELECT COUNT(*) FROM cookies WHERE host_key LIKE '%stake.com'"
        ).fetchone()[0]
        a = sqlite3.connect(str(destino))
        de.backup(a)
        a.close()
        de.close()
        print(f"  sesión de Stake heredada de StableTrackPro ({cuantas} cookies)")
        return True
    except Exception as e:
        print(f"  no pude heredar la sesión ({type(e).__name__}): paso el reto a mano")
        return False


def _preparar_perfil() -> Path:
    """El perfil de Chrome de El Burro, con la sesión de Stake ya pasada.

    Se copia una vez del perfil de StableTrackPro —lo de arriba— y se refresca
    la cookie en cada vuelta, por si allá la renovaron. El resto del perfil se
    copia como se pueda: los archivos que Chrome tenga tomados se saltan, que
    no hacen falta.
    """
    primera_vez = not PERFIL_COPIA.exists()
    PERFIL_COPIA.mkdir(parents=True, exist_ok=True)

    if primera_vez and PERFIL_ORIGINAL.exists():
        print("  copiando el perfil de Chrome de StableTrackPro…")
        try:
            shutil.copytree(
                PERFIL_ORIGINAL,
                PERFIL_COPIA,
                ignore=shutil.ignore_patterns(
                    "Singleton*", "*.lock", "Crashpad", "Cache", "Code Cache",
                    "GPUCache", "Service Worker",
                ),
                dirs_exist_ok=True,
            )
        except shutil.Error:
            # Los que Chrome tiene abiertos se quedan sin copiar, y da igual:
            # el que importa es el de cookies, y ese va aparte.
            pass

    _copiar_cookies()
    return PERFIL_COPIA


def _version_de_chrome() -> int | None:
    """La versión mayor del Chrome instalado.

    `undetected-chromedriver` se baja un driver, y si no coincide con el Chrome
    de la máquina el arranque falla con «cannot connect to chrome». Es el mismo
    cuidado que tiene el daemon de Stake de StableTrackPro.
    """
    import re
    import subprocess

    rutas = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ]
    for exe in rutas:
        if exe and os.path.isfile(exe):
            try:
                salida = subprocess.check_output(
                    ["powershell", "-NoProfile", "-Command",
                     f"(Get-Item '{exe}').VersionInfo.ProductVersion"],
                    stderr=subprocess.DEVNULL, timeout=10,
                    encoding="utf-8", errors="ignore",
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                m = re.match(r"\s*(\d+)", salida or "")
                if m:
                    return int(m.group(1))
            except Exception:
                pass
    return None


def _abrir_chrome(visible: bool):
    """Abre el Chrome, igualito a como lo hace el daemon de Stake.

    DOS COSAS QUE PARECEN TONTERÍAS Y NO LO SON:

    1. LA POSICIÓN DE LA VENTANA, DICHA A GRITOS. El perfil se heredó del
       daemon, que trabaja con la ventana fuera de la pantalla (-3200,-3200)
       para no molestar. Chrome GUARDA esa posición en el perfil y la restaura,
       así que al pedir una ventana visible... seguía abriendo fuera de la
       pantalla. Danny: *"no abrió"*. Abría: no se veía. Por eso se le dice la
       posición al arrancar y además se le mueve y se maximiza ya creada.

    2. LA VERSIÓN DEL DRIVER. Sin `version_main`, undetected-chromedriver se
       baja el que le parece y falla con «cannot connect to chrome».
    """
    import undetected_chromedriver as uc

    perfil = _preparar_perfil()
    opciones = uc.ChromeOptions()
    opciones.add_argument("--no-first-run")
    opciones.add_argument("--no-default-browser-check")
    opciones.add_argument("--no-sandbox")
    opciones.add_argument("--disable-gpu")
    opciones.add_argument("--mute-audio")
    opciones.add_argument("--window-size=1200,860")
    opciones.add_argument(f"--user-data-dir={perfil}")
    # Sin esto, una ventana escondida se cree en segundo plano y Chrome le
    # frena el JavaScript: el barrido del calendario se quedaría a medias.
    opciones.add_argument("--disable-renderer-backgrounding")
    opciones.add_argument("--disable-backgrounding-occluded-windows")
    opciones.add_argument("--disable-background-timer-throttling")
    opciones.add_argument("--disable-features=Translate,CalculateNativeWinOcclusion")
    opciones.add_argument("--disk-cache-size=33554432")
    opciones.add_argument("--window-position=" + ("80,60" if visible else "-3200,-3200"))

    kw = {"options": opciones, "headless": False, "user_data_dir": str(perfil)}
    mayor = _version_de_chrome()
    if mayor:
        kw["version_main"] = mayor

    conductor = uc.Chrome(**kw)
    conductor.set_script_timeout(180)
    if visible:
        # Cinturón y tirantes: el argumento no siempre gana contra lo que el
        # perfil tiene guardado, y esta ventana existe para que la use una
        # persona. Tiene que quedar a la vista y poder agarrarse.
        try:
            conductor.set_window_position(80, 60)
            conductor.maximize_window()
        except Exception:
            pass
    return conductor


def _hay_reto(conductor) -> bool:
    pagina = conductor.page_source.lower()
    return (
        "just a moment" in pagina
        or "un momento" in pagina
        or "verificación de seguridad" in pagina
        or "verificacion de seguridad" in pagina
    )


def _esperar_a_la_persona(conductor, minutos: int = 6) -> bool:
    """Espera a que marques la casilla. Sin pulsar Enter ni nada.

    Antes esto pedía un Enter por la consola, y era peor de dos maneras: hay
    que mirar a dos sitios a la vez, y si la consola no tiene teclado detrás
    —cuando lo lanza una tarea programada, por ejemplo— el programa se cae con
    un error feo en vez de esperar.

    Ahora mira la página sola, cada dos segundos. En cuanto Cloudflare se
    quita, sigue. Marcas la casilla y te olvidas.
    """
    print("  Cloudflare pide la casilla «no soy un bot».")
    print("  Márcala en la ventana de Chrome que acabas de ver abrirse.")
    print(f"  Te espero hasta {minutos} minutos; en cuanto la marques, sigo solo.")
    fin = time.time() + minutos * 60
    avisado = 0
    while time.time() < fin:
        time.sleep(2)
        try:
            if not _hay_reto(conductor):
                print("  ¡Listo! Pasaste la verificación. Sigo yo.")
                time.sleep(2)
                return True
        except Exception:
            pass
        quedan = int(fin - time.time())
        if quedan // 60 != avisado // 60 and quedan > 0:
            print(f"  … esperando ({quedan // 60 + 1} min)")
        avisado = quedan
    return False


def mirar(dia: str, visible: bool = False, conductor=None) -> dict:
    trozo, fecha = _que_dia(dia)
    propio = conductor is None
    if propio:
        conductor = _abrir_chrome(visible)
    conductor.set_script_timeout(180)
    pistas: dict[str, dict] = {}

    try:
        for plantilla in CALENDARIOS:
            url = plantilla.format(dia=trozo)
            print(f"  mirando {url}")
            conductor.get(url)
            time.sleep(4)

            pagina = conductor.page_source.lower()
            if "just a moment" in pagina or "un momento" in pagina or "cloudflare" in pagina:
                if not visible:
                    raise SystemExit(
                        "\nCloudflare está pidiendo la casilla de «no soy un bot»,\n"
                        "y ésa la tienes que marcar tú. Corre esto una vez:\n\n"
                        "    py herramientas/traer_calendario.py --visible\n\n"
                        "Se abre una ventana, marcas la casilla y listo: la\n"
                        "sesión dura semanas y después esto corre solo."
                    )
                if not _esperar_a_la_persona(conductor):
                    raise SystemExit(
                        "Se acabó la espera sin que la casilla quedara marcada. "
                        "Vuelve a correrlo cuando puedas."
                    )

            crudo = conductor.execute_async_script(BARRIDO)
            for fila in json.loads(crudo):
                pista = pistas.setdefault(
                    fila["pista"],
                    {
                        "codigo": fila["pista"],
                        "carreras": [],
                        "horas": [],
                        "detalle": {},
                    },
                )
                if fila["carrera"] not in pista["carreras"]:
                    pista["carreras"].append(fila["carrera"])
                if fila["hora"]:
                    pista["horas"].append(fila["hora"])
                # El enlace y la hora exacta de cada carrera: con eso se puede
                # entrar después a buscar los caballos sin volver a barrer.
                pista["detalle"][str(fila["carrera"])] = {
                    "cuando": fila.get("cuando"),
                    "enlace": fila.get("enlace", ""),
                }
    finally:
        if propio:
            try:
                conductor.quit()
            except Exception:
                pass

    salida = {
        "fecha": fecha,
        "mirado": datetime.now().isoformat(timespec="seconds"),
        "pistas": [
            {
                "codigo": p["codigo"],
                "nombre": p["codigo"].replace("-", " ").title(),
                "carreras": sorted(p["carreras"]),
                "cuantas": len(p["carreras"]),
                "primera_hora": min(p["horas"]) if p["horas"] else "",
                "ultima_hora": max(p["horas"]) if p["horas"] else "",
                "detalle": p.get("detalle", {}),
            }
            for p in sorted(pistas.values(), key=lambda x: x["codigo"])
        ],
    }

    DESTINO.mkdir(parents=True, exist_ok=True)
    archivo = DESTINO / f"{fecha}.json"
    archivo.write_text(
        json.dumps(salida, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"  {len(salida['pistas'])} pistas · guardado en {archivo}")
    return salida


def main() -> int:
    argumentos = [a for a in sys.argv[1:] if not a.startswith("--")]
    visible = "--visible" in sys.argv

    # Por defecto, HOY Y LOS TRES DIAS SIGUIENTES, de una sola vez y en el
    # mismo Chrome.
    #
    # Hoy tambien, aunque el programa del dia lo traiga el otro sistema: sirve
    # para empezar a probar sin esperar a mañana, y para ver en el panel que
    # todo está funcionando. Con los tres siguientes es con lo que de verdad
    # da tiempo a armar la polla, avisar, cobrar y confirmar.
    #
    # Abrir Chrome una vez para cuatro paginas cuesta lo mismo que para una.
    if not argumentos:
        argumentos = [
            (date.today() + timedelta(days=n)).isoformat() for n in (0, 1, 2, 3)
        ]

    conductor = _abrir_chrome(visible)
    try:
        for dia in argumentos:
            print(f"Calendario de Stake — {dia}")
            salida = mirar(dia, visible, conductor)
            con_seis = [p for p in salida["pistas"] if p["cuantas"] >= 6]
            print(f"  con 6 carreras o más: {len(con_seis)}")
            for p in con_seis[:10]:
                print(f"    {p['nombre']}: {p['cuantas']} carreras")
    finally:
        try:
            conductor.quit()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
