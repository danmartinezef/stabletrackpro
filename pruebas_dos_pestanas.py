# -*- coding: utf-8 -*-
"""¿Distingue que el reto hay que pasarlo en LAS DOS pestañas?

POR QUE EXISTE. Danny (30 oct 2026): "ahora stake sale como bien conectado
porque no distingue que se debe pasar en las dos, eso es un error". Tenia razon,
y no basta con que yo diga que ya esta arreglado: esto lo comprueba.

Se prueba con un navegador de MENTIRA -dos pestañas, una con reto y otra con
carreras- porque lo que hay que verificar es la DECISION, no Chrome.

Se corre:   python pruebas_dos_pestanas.py
"""
import importlib.util as iu
import json
import os
import sys

_AQUI = os.path.dirname(os.path.abspath(__file__))
spec = iu.spec_from_file_location(
    "DS", os.path.join(_AQUI, "STScrap", "stabletrack_scraper", "..", "..",
                       "STScrap", "daemon_stake.py"))
ruta = os.path.join(_AQUI, "STScrap", "daemon_stake.py")
spec = iu.spec_from_file_location("DS", ruta)
ds = iu.module_from_spec(spec)
sys.path.insert(0, os.path.join(_AQUI, "STScrap"))
spec.loader.exec_module(ds)

mal = 0


def ver(que, ok, detalle=""):
    global mal
    linea = ("  BIEN  " if ok else "  MAL   ") + que + (("  -> " + detalle) if detalle else "")
    print(linea.encode("ascii", "replace").decode("ascii"), flush=True)
    if not ok:
        mal += 1


class PestanaFalsa:
    def __init__(self, nombre, reto, carreras):
        self.nombre, self.reto, self.carreras = nombre, reto, carreras


class NavegadorFalso:
    """Lo minimo que usan `_pestana_con_reto` y `_hay_carreras`."""

    def __init__(self, pestanas):
        self._p = {p.nombre: p for p in pestanas}
        self.actual = pestanas[0].nombre
        self.switch_to = self

    @property
    def window_handles(self):
        return list(self._p)

    def window(self, h):            # switch_to.window(h)
        self.actual = h

    def execute_script(self, js):
        p = self._p[self.actual]
        if "_RETO_JS" in js or "porTitulo" in js or "reto:" in js:
            return json.dumps({"reto": p.reto, "carreras": p.carreras})
        # el conteo simple de enlaces de carrera
        return p.carreras


def nav(*pes):
    return NavegadorFalso(list(pes))


print("")
print("1) EL CASO DE DANNY: una pasada y la otra no")
d = nav(PestanaFalsa("galope", reto=False, carreras=380),
        PestanaFalsa("trote", reto=True, carreras=0))
ver("NO se da por listo (antes decia que si)", ds._hay_carreras(d) is False,
    "era el error exacto que describio")
ver("y se para EN la pestaña que falta (%s)" % d.actual, d.actual == "trote",
    "en el servidor no hay con que cambiar de pestaña")

print("")
print("2) AL REVES: la del reto es la primera")
d = nav(PestanaFalsa("galope", reto=True, carreras=0),
        PestanaFalsa("trote", reto=False, carreras=170))
ver("tampoco se da por listo", ds._hay_carreras(d) is False)
ver("y se para en la que falta (%s)" % d.actual, d.actual == "galope")

print("")
print("3) LAS DOS PASADAS: ahora si")
d = nav(PestanaFalsa("galope", reto=False, carreras=380),
        PestanaFalsa("trote", reto=False, carreras=170))
ver("se da por listo", ds._hay_carreras(d) is True)
ver("y no hay ninguna pestaña con reto", ds._pestana_con_reto(d) is None)

print("")
print("4) UNA SIN CARRERAS PERO SIN RETO: hoy no corre eso")
# El trote no corre todos los dias. Eso NO es un problema que alguien deba
# resolver, asi que no puede dejar la fuente en rojo para siempre.
d = nav(PestanaFalsa("galope", reto=False, carreras=380),
        PestanaFalsa("trote", reto=False, carreras=0))
ver("se da por listo igual", ds._hay_carreras(d) is True,
    "y el CERO se ve en el semaforo, que es donde tiene que verse")

print("")
print("5) LAS DOS CON RETO: no se da por listo y se para en una")
d = nav(PestanaFalsa("galope", reto=True, carreras=0),
        PestanaFalsa("trote", reto=True, carreras=0))
ver("no se da por listo", ds._hay_carreras(d) is False)
ver("se para en la primera que falta (%s)" % d.actual, d.actual == "galope")

print("")
print("6) NINGUNA CON CARRERAS Y SIN RETO: tampoco es 'listo'")
# Si ninguna trae nada, no hay con que trabajar: no se puede esconder Chrome y
# decir que todo va bien.
d = nav(PestanaFalsa("galope", reto=False, carreras=0),
        PestanaFalsa("trote", reto=False, carreras=0))
ver("no se da por listo", ds._hay_carreras(d) is False)

print("")
print("%s" % ("TODO BIEN" if not mal else "%d FALLARON" % mal))
sys.exit(1 if mal else 0)
