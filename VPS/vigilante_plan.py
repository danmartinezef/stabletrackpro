#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Avisa ANTES de que se acabe el plan del servidor, no cuando ya se apago.

Danny (29 oct 2026): "agregues un vigilante al servidor que me avise por lo
menos 5 dias antes de que se me consuma todo el plan o se venza para yo poder
hacer la migracion o pagar".

POR QUE NO LO PREGUNTA A AZURE. En esta maquina no hay CLI de Azure ni
credenciales, y ponerlas seria darle al servidor permiso para leer la cuenta de
Danny -mas de lo que hace falta para avisar de una fecha-. Lo que la maquina
sabe de si misma (tamaño, region, suscripcion) no incluye el credito.

Asi que el plan se escribe UNA vez en `plan_vps.json` y esto cuenta los dias.
Se vigilan los tres finales posibles:

    1. LA FECHA     — el credito de prueba se vence el dia que se vence.
    2. EL CREDITO   — con el gasto por dia, se proyecta cuando se agota.
    3. EL DISCO     — si se llena, el servidor deja de funcionar igual que si
                      se hubiera acabado el plan, y eso si se puede medir.

Avisa a los 30, 15, 10, 7, 5, 3, 2, 1 y 0 dias, UNA vez por umbral: el de 5
dias que pidio Danny queda cubierto, y los de antes dan tiempo a decidir sin
prisa. Si se cambia la fecha o se recarga el credito, los avisos se rearman.

Se corre a diario con `vigilante-plan.timer`. A mano:  python vigilante_plan.py
Con `--probar` dice que haria, sin mandar nada.
"""

import datetime as dt
import json
import os
import shutil
import sys

_AQUI = os.path.dirname(os.path.abspath(__file__))
_APP = os.path.normpath(os.path.join(_AQUI, ".."))
PLAN_PATH = os.path.join(_APP, "plan_vps.json")
ESTADO_PATH = os.path.join(_APP, "plan_vps_avisado.json")

# Los umbrales, de mas lejano a mas cercano. El 5 es el que pidio Danny; los
# otros existen porque migrar un servidor no se hace en una tarde.
UMBRALES = (30, 15, 10, 7, 5, 3, 2, 1, 0)
DISCO_AVISA = 85          # % de uso a partir del cual el disco preocupa


def _nucleo():
    """El programa, para poder mandar el aviso por donde van todos los demas."""
    import importlib.util as iu
    ruta = os.path.join(_APP, "StableTrackPro.py")
    spec = iu.spec_from_file_location("STP", ruta)
    mod = iu.module_from_spec(spec)
    if _APP not in sys.path:
        sys.path.insert(0, _APP)
    spec.loader.exec_module(mod)
    return mod


def _leer(ruta, por_defecto):
    try:
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return por_defecto


def _guardar(ruta, datos):
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(datos, f, indent=2, ensure_ascii=False)


def dias_por_fecha(plan):
    """Dias hasta que se vence, o None si no hay fecha puesta."""
    f = (plan.get("vence") or "").strip()
    if not f:
        return None
    try:
        vence = dt.date.fromisoformat(f)
    except Exception:
        return None
    return (vence - dt.date.today()).days


def dias_por_credito(plan):
    """Dias hasta que se agota el credito, o None si no se puede proyectar.

    Hace falta el credito que queda y lo que se gasta por dia. Los dos los pone
    Danny mirando el portal de Azure: desde aqui no se pueden leer, y una cifra
    inventada seria peor que ninguna.
    """
    try:
        queda = float(plan.get("credito_restante"))
        por_dia = float(plan.get("gasto_por_dia"))
    except (TypeError, ValueError):
        return None
    if por_dia <= 0:
        return None
    return int(queda / por_dia)


def uso_del_disco():
    """Porcentaje usado de la unidad donde vive el programa."""
    try:
        t, u, _l = shutil.disk_usage(_APP)
        return int(round(u * 100.0 / t)), int(t / 2**30), int((t - u) / 2**30)
    except Exception:
        return None, None, None


def _umbral_de(dias):
    """El umbral MAS CERCANO que esos dias ya cruzaron, o None si falta mucho.

    Se recorre de menor a mayor a proposito. Al reves -de 30 para abajo- a seis
    dias del final habria contestado 30, o sea el aviso mas flojo justo cuando
    la cosa ya es urgente, y los avisos de 7, 5 y 3 no habrian salido nunca.
    """
    for u in sorted(UMBRALES):
        if dias <= u:
            return u
    return None


def revisar(probar=False):
    plan = _leer(PLAN_PATH, {})
    if not plan:
        print("No hay plan_vps.json: no hay nada que vigilar todavia.")
        print("Se crea con: {\"vence\": \"2026-11-21\"}")
        return 0
    # La firma del plan: si cambia la fecha o se recarga el credito, los avisos
    # se rearman solos. Sin esto, recargar y volver a quedarse corto pasaria en
    # silencio porque los umbrales ya estaban marcados.
    firma = "%s|%s|%s" % (plan.get("vence"), plan.get("credito_restante"),
                          plan.get("gasto_por_dia"))
    estado = _leer(ESTADO_PATH, {})
    if estado.get("firma") != firma:
        estado = {"firma": firma, "avisados": []}

    por_fecha = dias_por_fecha(plan)
    por_credito = dias_por_credito(plan)
    candidatos = [(d, m) for d, m in ((por_fecha, "se vence"),
                                      (por_credito, "se agota el credito"))
                  if d is not None]
    pendientes = []

    if candidatos:
        dias, motivo = min(candidatos)
        umbral = _umbral_de(dias)
        print("Dias que faltan: %s (%s)" % (dias, motivo))
        if umbral is not None and ("plan:%d" % umbral) not in estado["avisados"]:
            cuerpo = ["El plan del servidor %s en %d dia(s)." % (motivo, dias)]
            if plan.get("vence"):
                cuerpo.append("Fecha de vencimiento: %s." % plan["vence"])
            if por_credito is not None:
                cuerpo.append("Por gasto: queda para %d dia(s) mas." % por_credito)
            cuerpo.append("")
            cuerpo.append("Hay que pagar o mudar el servidor ANTES de esa fecha. "
                          "Si se apaga, las cajas se quedan sin servidor central: "
                          "siguen vendiendo con su base, pero el telefono y los "
                          "paneles dejan de ver lo que pasa.")
            pendientes.append(("plan:%d" % umbral,
                               "El plan del servidor %s" % motivo,
                               "\n".join(cuerpo)))
    else:
        print("El plan no tiene fecha ni credito puestos: solo se vigila el disco.")

    pct, total_gb, libre_gb = uso_del_disco()
    if pct is not None:
        print("Disco: %d%% usado (%s GB libres de %s GB)" % (pct, libre_gb, total_gb))
        if pct >= DISCO_AVISA and ("disco:%d" % DISCO_AVISA) not in estado["avisados"]:
            pendientes.append((
                "disco:%d" % DISCO_AVISA,
                "El disco del servidor se esta llenando",
                "El disco va al %d%% (quedan %s GB de %s GB).\n\n"
                "Si se llena, el servidor deja de guardar tickets y cierres. "
                "Los respaldos viejos se podan solos (podar-respaldos), asi que "
                "si sigue subiendo es otra cosa." % (pct, libre_gb, total_gb)))
        # Si bajo del umbral, se rearma: que la proxima vez vuelva a avisar.
        if pct < DISCO_AVISA - 5:
            estado["avisados"] = [a for a in estado["avisados"]
                                  if not a.startswith("disco:")]

    if not pendientes:
        print("Nada que avisar hoy.")
        _guardar(ESTADO_PATH, estado)
        return 0

    for clave, titulo, cuerpo in pendientes:
        print("")
        print("AVISO (%s): %s" % (clave, titulo))
        print(cuerpo)
        if probar:
            continue
        try:
            core = _nucleo()
            core.notificar_evento(titulo, cuerpo)
            estado["avisados"].append(clave)
        except Exception as e:
            print("!! no se pudo mandar: %r" % (e,))
            return 1
    if not probar:
        _guardar(ESTADO_PATH, estado)
    return 0


if __name__ == "__main__":
    sys.exit(revisar(probar="--probar" in sys.argv))
