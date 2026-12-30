"""Estado, bloqueo e historial. Un solo sitio para estado.json y historial.db."""
import contextlib
import datetime as dt
import json
import os
import re
import sqlite3
from contextlib import closing

import rutas

_bloqueo = None          # archivo del bloqueo; queda abierto mientras dura la ejecución


def tomar_bloqueo():
    """Toma un bloqueo del sistema sobre estado.lock. Si el proceso muere, el sistema lo suelta."""
    global _bloqueo
    if _bloqueo is not None:
        return
    ruta = rutas.archivo_bloqueo()
    archivo = open(ruta, "a+b")
    archivo.seek(0, os.SEEK_END)
    if archivo.tell() == 0:
        archivo.write(b"0")
        archivo.flush()
    archivo.seek(0)
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(archivo.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(archivo.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        archivo.close()
        raise SystemExit("Ya hay otra ejecución del vigilante usando estado.json. Espera a que termine.")
    _bloqueo = archivo


def soltar_bloqueo():
    global _bloqueo
    if _bloqueo is None:
        return
    try:
        if os.name == "nt":
            import msvcrt
            _bloqueo.seek(0)
            msvcrt.locking(_bloqueo.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(_bloqueo.fileno(), fcntl.LOCK_UN)
    finally:
        _bloqueo.close()
        _bloqueo = None


@contextlib.contextmanager
def con_bloqueo():
    tomar_bloqueo()
    try:
        yield
    finally:
        soltar_bloqueo()


def cargar():
    if rutas.ESTADO.exists():
        try:
            estado = json.loads(rutas.ESTADO.read_text(encoding="utf-8"))
        except ValueError as error:
            raise ValueError("estado.json está dañado y no se puede leer") from error
        if not isinstance(estado, dict):
            raise ValueError("estado.json está dañado y no se puede leer")
        estado.setdefault("equipos", {})
        estado.setdefault("dominios", [])
        estado.setdefault("pendientes", [])
        estado.setdefault("ultima", "")
        estado.setdefault("aprendio_dominios", False)
        asegurar_siguiente_numero(estado)
        return estado
    return {"equipos": {}, "dominios": [], "pendientes": [], "ultima": "",
            "aprendio_dominios": False, "siguiente_numero": 1}


def asegurar_siguiente_numero(estado):
    """El próximo número no baja aunque se retire el último equipo. Los archivos viejos no traen este campo."""
    usados = [equipo.get("numero", 0) for equipo in estado.get("equipos", {}).values()]
    minimo = (max(usados) + 1) if usados else 1
    actual = estado.get("siguiente_numero")
    if not isinstance(actual, int) or actual < minimo:
        estado["siguiente_numero"] = minimo
    return estado["siguiente_numero"]


def guardar(estado):
    temporal = rutas.ESTADO.with_suffix(".tmp")
    temporal.write_text(json.dumps(estado, indent=1, ensure_ascii=False), encoding="utf-8")
    temporal.replace(rutas.ESTADO)


def anotar_historial(equipos, dominios, alertas, fallo, sin_evaluar=()):
    """Guarda la revisión, sus alertas y los dominios que la IA aún no evaluó.

    La primera vez trae las alertas que ya estaban en alertas.txt.
    """
    ahora = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    with closing(sqlite3.connect(rutas.HISTORIAL)) as base, base:
        base.execute("BEGIN")
        if not base.execute("SELECT 1 FROM sqlite_master WHERE name = 'alertas'").fetchone():
            base.execute("CREATE TABLE revisiones (fecha TEXT, equipos INTEGER, dominios_nuevos INTEGER, fallo TEXT)")
            base.execute("CREATE TABLE alertas (fecha TEXT, texto TEXT)")
            anteriores = rutas.ALERTAS.read_text(encoding="utf-8") if rutas.ALERTAS.exists() else ""
            base.executemany("INSERT INTO alertas VALUES (?, ?)", re.findall(
                r"^(\d{4}-\d\d-\d\d \d\d:\d\d)  ((?:Equipo nuevo|Dominio con riesgo) .+)$", anteriores, re.M))
        base.execute("INSERT INTO revisiones VALUES (?, ?, ?, ?)", (ahora, equipos, dominios, fallo))
        base.executemany("INSERT INTO alertas VALUES (?, ?)", [(ahora, alerta) for alerta in alertas])
        # Copia de la cola de la IA. Cada dominio conserva la fecha en que entró, y sale cuando ella lo evalúa.
        base.execute("CREATE TABLE IF NOT EXISTS sin_evaluar (dominio TEXT PRIMARY KEY, fecha TEXT)")
        fechas = dict(base.execute("SELECT dominio, fecha FROM sin_evaluar"))
        base.execute("DELETE FROM sin_evaluar")
        base.executemany("INSERT OR IGNORE INTO sin_evaluar VALUES (?, ?)",
                         [(dominio, fechas.get(dominio, ahora)) for dominio in sin_evaluar])


def lineas_historial(total, incompletas, desde, filas, texto, espera=0, primera=""):
    """El mismo texto que muestra --historial. El demo lo reutiliza con datos de ejemplo."""
    lineas = [f"Revisiones desde {desde}: {total}, incompletas: {incompletas}."]
    if espera:
        lineas.append(f"Dominios sin evaluar por la IA: {espera}, el primero desde {primera}.")
    extra = " Las 30 últimas:" if len(filas) > 30 else ""
    lineas.append(f"Alertas{f' con «{texto}»' if texto else ''}: {len(filas)}.{extra}")
    for fecha, alerta in filas[:30]:
        lineas.append(f"  {fecha}  {alerta}")
    return lineas


def ver_historial(texto):
    if not rutas.HISTORIAL.exists():
        return print("Todavía no hay historial: empieza con la próxima revisión.")
    with closing(sqlite3.connect(rutas.HISTORIAL)) as base:
        total, incompletas, desde = base.execute(
            "SELECT COUNT(*), COALESCE(SUM(fallo <> ''), 0), MIN(fecha) FROM revisiones").fetchone()
        filas = base.execute("SELECT fecha, texto FROM alertas WHERE instr(lower(texto), lower(?)) "
                             "ORDER BY fecha DESC, rowid DESC", (texto,)).fetchall()
        # Un historial de la versión anterior no tiene esta tabla hasta la próxima revisión.
        hay_cola = base.execute("SELECT 1 FROM sqlite_master WHERE name = 'sin_evaluar'").fetchone()
        espera, primera = base.execute(
            "SELECT COUNT(*), MIN(fecha) FROM sin_evaluar").fetchone() if hay_cola else (0, "")
    for linea in lineas_historial(total, incompletas, desde, filas, texto, espera, primera or ""):
        print(linea)
