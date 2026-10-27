# -*- coding: utf-8 -*-
"""La copia del programa que va DENTRO del .exe, sin el nombre de las fuentes.

Danny (26 oct 2026), sobre que alguien con conocimientos tecnicos podia sacar
el codigo del .exe y ver de donde salen los datos: "¿Puedes corregir eso?".

Un .exe de PyInstaller lleva el programa compilado a bytecode, y con las
herramientas publicas se saca y se lee: los comentarios no viajan, pero los
textos, los nombres de las funciones y las explicaciones (docstrings) si. Ahi
aparecian TVG, Stake, TwinSpires... unas 300 veces.

Esto NO toca el codigo de trabajo ni el del servidor. Al empaquetar se escribe
una copia de cada modulo que va al .exe, y en esa copia:

  1. Se quitan las explicaciones de las funciones (docstrings).
  2. Cada nombre que nombra una fuente (`_tvg_esta_caido`, `_iniciar_daemon_
     stake`...) pasa a uno neutro (`_n17`), el mismo en todos los modulos.
  3. Cada texto que nombra una fuente se guarda cifrado y se descifra al usarse.
     El programa hace EXACTAMENTE lo mismo: el texto vale lo mismo en el
     momento en que se usa; solo deja de estar escrito a la vista.

Al final se comprueba (`quedan_fuentes`) que en el bytecode no quede ninguna,
y si queda una, no se empaqueta.

LO QUE ESTO NO ES: un candado. Quien tenga mucho tiempo puede seguir el
programa paso a paso mientras corre. Lo que protege de verdad es que la caja ya
no habla con ninguna fuente: todo le llega del servidor.
"""
import ast
import base64
import marshal
import re
import sys

# Lo que delata una fuente. Si se agrega una fuente nueva, va aqui.
FUENTE = re.compile(
    r"tvg|stake|twin ?spires|equibase|\botb\b|offtrackbetting|racing ?post|betfair|"
    r"horse ?racing ?nation|\bhrn\b|oddschecker|\busta\b|fanduel|\bdrf\b|brisnet|"
    r"timeform|sportinglife|attheraces|xpressbet|amwager",
    re.I)

# Los modulos nuestros que van dentro del .exe.
MODULOS = ["StableTrackPro.py", "empates.py", "identidad.py", "textos_cliente.py",
           "vocabulario_fuentes.py"]

_CLAVE = 0x5A
_DESCIFRAR = "_q"


def _cifrar(texto):
    return base64.b85encode(bytes(b ^ _CLAVE for b in texto.encode("utf-8"))).decode("ascii")


# Lo que se pone arriba de cada modulo. Se guarda lo ya descifrado: hay textos
# que se usan en cada vuelta de la pantalla.
_CABEZA = '''
def %(f)s(s, _c={}):
    try:
        return _c[s]
    except KeyError:
        import base64 as _b
        v = _c[s] = bytes(x ^ %(k)d for x in _b.b85decode(s)).decode("utf-8")
        return v
''' % {"f": _DESCIFRAR, "k": _CLAVE}


def _nombres(arbol):
    """Todos los identificadores que aparecen en el modulo."""
    for n in ast.walk(arbol):
        for campo in ("name", "id", "attr", "arg", "asname"):
            v = getattr(n, campo, None)
            if isinstance(v, str):
                yield v
        if isinstance(n, (ast.Global, ast.Nonlocal)):
            yield from n.names


def tabla_de_nombres(fuentes):
    """El mismo nombre neutro para el mismo nombre, en todos los modulos: un
    modulo llama a funciones del otro (`_empates.de_tvg`)."""
    vistos = sorted({v for a in fuentes for v in _nombres(a) if FUENTE.search(v)})
    return {v: "_n%d" % i for i, v in enumerate(vistos)}


class _Limpiar(ast.NodeTransformer):
    def __init__(self, tabla):
        self.tabla = tabla

    def _sin_docstring(self, nodo):
        b = nodo.body
        if (b and isinstance(b[0], ast.Expr) and isinstance(b[0].value, ast.Constant)
                and isinstance(b[0].value.value, str)):
            nodo.body = b[1:] or [ast.Pass()]

    def _texto(self, valor):
        """Un texto: el nombre neutro si es el nombre de algo (getattr,
        globals()[...]), cifrado si nombra una fuente, o tal cual."""
        if valor in self.tabla:
            return ast.Constant(self.tabla[valor])
        if FUENTE.search(valor):
            return ast.Call(func=ast.Name(_DESCIFRAR, ast.Load()),
                            args=[ast.Constant(_cifrar(valor))], keywords=[])
        return None

    def generic_visit(self, nodo):
        if isinstance(nodo, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            self._sin_docstring(nodo)
        for campo in ("name", "id", "attr", "arg", "asname"):
            v = getattr(nodo, campo, None)
            if isinstance(v, str) and v in self.tabla:
                setattr(nodo, campo, self.tabla[v])
        if isinstance(nodo, (ast.Global, ast.Nonlocal)):
            nodo.names = [self.tabla.get(x, x) for x in nodo.names]
        return super().generic_visit(nodo)

    def visit_JoinedStr(self, nodo):
        # Dentro de un f"..." las partes fijas tienen que seguir siendo texto:
        # la que nombra una fuente pasa a ser un {valor} descifrado.
        partes = []
        for p in nodo.values:
            if isinstance(p, ast.Constant) and isinstance(p.value, str) and FUENTE.search(p.value):
                partes.append(ast.FormattedValue(
                    value=ast.Call(func=ast.Name(_DESCIFRAR, ast.Load()),
                                   args=[ast.Constant(_cifrar(p.value))], keywords=[]),
                    conversion=-1, format_spec=None))
            else:
                partes.append(self.visit(p))
        nodo.values = partes
        return nodo

    def visit_Constant(self, nodo):
        if isinstance(nodo.value, str):
            nuevo = self._texto(nodo.value)
            if nuevo is not None:
                return ast.copy_location(nuevo, nodo)
        elif isinstance(nodo.value, bytes) and FUENTE.search(nodo.value.decode("latin-1")):
            # b"...": el mismo texto, cifrado, y de vuelta a bytes al usarse.
            llamada = ast.Call(func=ast.Name(_DESCIFRAR, ast.Load()),
                               args=[ast.Constant(_cifrar(nodo.value.decode("latin-1")))],
                               keywords=[])
            return ast.copy_location(ast.Call(
                func=ast.Attribute(value=llamada, attr="encode", ctx=ast.Load()),
                args=[ast.Constant("latin-1")], keywords=[]), nodo)
        return nodo


def limpiar(fuentes_texto):
    """{nombre: codigo} -> {nombre: codigo limpio}."""
    arboles = {n: ast.parse(t) for n, t in fuentes_texto.items()}
    tabla = tabla_de_nombres(arboles.values())
    salida = {}
    for nombre, arbol in arboles.items():
        arbol = _Limpiar(tabla).visit(arbol)
        # La funcion que descifra, arriba de todo (despues de los __future__).
        cabeza = ast.parse(_CABEZA).body
        i = 0
        while (i < len(arbol.body) and isinstance(arbol.body[i], ast.ImportFrom)
               and arbol.body[i].module == "__future__"):
            i += 1
        arbol.body[i:i] = cabeza
        ast.fix_missing_locations(arbol)
        salida[nombre] = ast.unparse(arbol)
    return salida, tabla


def _textos_del_bytecode(codigo):
    """Todos los textos y nombres que quedan en el bytecode compilado."""
    pila = [codigo]
    while pila:
        c = pila.pop()
        yield c.co_name
        yield from c.co_names
        yield from c.co_varnames
        for k in c.co_consts:
            if isinstance(k, str):
                yield k
            elif isinstance(k, bytes):
                yield k.decode("latin-1")
            elif hasattr(k, "co_code"):
                pila.append(k)
            elif isinstance(k, (tuple, frozenset)):
                for x in k:
                    if isinstance(x, str):
                        yield x


def quedan_fuentes(nombre, codigo_fuente):
    """Lo que nombra una fuente en el bytecode de ese modulo, compilado como va
    al .exe. Vacio = limpio."""
    co = compile(codigo_fuente, nombre, "exec", optimize=2)
    # Se compila y se vuelve a leer como lo leeria quien lo saque del .exe.
    co = marshal.loads(marshal.dumps(co))
    return sorted({t for t in _textos_del_bytecode(co) if FUENTE.search(t)})


def main():
    """python ocultar_fuentes.py <origen> <destino>: escribe la copia limpia."""
    import os
    origen, destino = sys.argv[1], sys.argv[2]
    textos = {n: open(os.path.join(origen, n), encoding="utf-8").read() for n in MODULOS}
    limpios, tabla = limpiar(textos)
    os.makedirs(destino, exist_ok=True)
    sucio = False
    for n, t in limpios.items():
        with open(os.path.join(destino, n), "w", encoding="utf-8") as f:
            f.write(t)
        resto = quedan_fuentes(n, t)
        if resto:
            sucio = True
            print("QUEDA en %s: %s" % (n, resto[:10]))
    print("%d nombres cambiados, %d modulos" % (len(tabla), len(limpios)))
    return 1 if sucio else 0


if __name__ == "__main__":
    sys.exit(main())
