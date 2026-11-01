# -*- coding: utf-8 -*-
"""El informe de la jornada: HTML para mirar, PDF para mandar."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse, HTMLResponse
from sqlalchemy.orm import Session

# EL PDF ES DEL ADMINISTRADOR. Los jugadores no lo bajan: lo ven si el se
# lo manda (por el canal o por WhatsApp).
from app.acceso import admin_actual
from app.db import dame_db
from app.informe_pdf import NoSePudoImprimir, html_de, pdf_de
from app.modelos import Jornada, Usuario

ruta = APIRouter(prefix="/api", tags=["informes"])


def _dame(db: Session, id_jornada: int) -> Jornada:
    jornada = db.get(Jornada, id_jornada)
    if jornada is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Esa jornada no existe")
    return jornada


@ruta.get("/jornadas/{id_jornada}/informe.html", response_class=HTMLResponse)
def informe_html(
    id_jornada: int,
    db: Session = Depends(dame_db),
    _: Usuario = Depends(admin_actual),
):
    """El mismo informe del PDF, en el navegador. Tambien en la hora oficial.

    Sirve para dos cosas: ver como va a salir el PDF sin generarlo, y tener algo
    que mandar si WeasyPrint todavia no esta instalado en la maquina.
    """
    return HTMLResponse(html_de(_dame(db, id_jornada)))


@ruta.get("/jornadas/{id_jornada}/informe.pdf")
def informe_pdf(
    id_jornada: int,
    db: Session = Depends(dame_db),
    _: Usuario = Depends(admin_actual),
):
    jornada = _dame(db, id_jornada)
    try:
        archivo = pdf_de(jornada)
    except NoSePudoImprimir as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e))
    return FileResponse(archivo, media_type="application/pdf", filename=archivo.name)
