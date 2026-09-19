"""Corre el orquestador para hoy (carga entries que no estaban publicadas a medianoche)."""
import orquestador
r = orquestador.carga_diaria()
print(r)
