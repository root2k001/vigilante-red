"""Rutas de los datos y del programa.

Los archivos viven junto a vigilante.py, no en la carpeta de trabajo ni en la de
los módulos. Así la tarea programada y una ejecución desde otro directorio
siguen leyendo el mismo estado.json, historial.db y secretos.dat.
"""
import subprocess
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
SCRIPT = CARPETA / "vigilante.py"
ESTADO = CARPETA / "estado.json"
ALERTAS = CARPETA / "alertas.txt"
HISTORIAL = CARPETA / "historial.db"
SECRETOS = CARPETA / "secretos.dat"
SALIDA = CARPETA / "ultima-revision.txt"   # lo que se vería en pantalla, al ejecutarse solo
TAREA = "Vigilante de red"
SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def archivo_bloqueo():
    return ESTADO.with_name("estado.lock")


def archivo_fallo_inesperado():
    return ESTADO.with_name("fallo-inesperado.txt")
