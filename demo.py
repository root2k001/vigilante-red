"""Modo demo: una revisión con datos de ejemplo.

No hace ping, no lee AdGuard Home, no usa claves, no escribe estado.json ni el
historial real, y no envía WhatsApp, Telegram ni avisos de Windows. Sirve para
ver el programa en Linux o sin instalar nada más. Las direcciones, las MAC y los
dominios son de documentación o terminan en .example.
"""
import cli
import avisos
import estado
import ia

# TEST-NET-1 (RFC 5737) y MAC de documentación (RFC 7042). El celular usa el bit
# de MAC aleatoria, igual que en una revisión real.
ROUTER = "00:00:5e:00:53:01"
PC = "00:00:5e:00:53:10"
IMPRESORA = "00:00:5e:00:53:20"
CELULAR = "02:00:5e:00:53:30"

CONOCIDOS = {
    ROUTER: "192.0.2.1",
    PC: "192.0.2.10",
    IMPRESORA: "192.0.2.20",
}
NOMBRES = {
    ROUTER: "Router",
    PC: "PC",
    IMPRESORA: "Impresora",
}
TODOS = {**CONOCIDOS, CELULAR: "192.0.2.30"}

DOMINIOS_PRIMERA = {"cdn.example": 4, "correo.example": 2}
DOMINIOS_NUEVOS = {
    "noticias.example": 2,
    "banco-falso.example": 3,
    "actualizaciones.example": 1,
}

AVISO = (
    "MODO DEMO: estos son datos de ejemplo.",
    "No se hace ping, no se lee AdGuard Home, no se usan claves y no se guarda nada.",
    "Las IP, las MAC y los dominios son ficticios. Una revisión de verdad usa tu red.",
)


def preguntar_ejemplo(dominios):
    """Respuesta inventada, con el mismo formato que espera la revisión real."""
    if "banco-falso.example" in dominios:
        return [{"dominio": "banco-falso.example", "riesgo": "alto",
                 "motivo": "Imita a un banco."}]
    return []


def _estado_vacio():
    return {"equipos": {}, "dominios": [], "pendientes": [], "ultima": "",
            "aprendio_dominios": False, "siguiente_numero": 1}


def _nombrar(datos):
    for mac, nombre in NOMBRES.items():
        if mac in datos["equipos"]:
            datos["equipos"][mac]["nombre"] = nombre


def _revision(datos, conectados, vistos, preguntar=None):
    """Una revisión en memoria: misma presentación que la real, sin disco ni red."""
    alertas = []
    cli.incorporar_equipos(datos, conectados, alertas)
    cli.mostrar_equipos(conectados, datos)
    nuevos = cli.incorporar_dominios(datos, vistos)
    if preguntar and datos["pendientes"]:
        ia.evaluar_con_ia(datos, vistos, alertas, [], preguntar=preguntar)
    avisos.mostrar_alertas(alertas)
    cli.mostrar_cierre("", datos, alertas)
    return nuevos, alertas


def ejecutar():
    """Muestra dos revisiones de ejemplo y el historial que dejarían."""
    for linea in AVISO:
        print(linea)
    print()
    print("Red de ejemplo: 192.0.2.0/24")
    print()
    print("--- Primera revisión de ejemplo ---")
    datos = _estado_vacio()
    _revision(datos, CONOCIDOS, DOMINIOS_PRIMERA)
    _nombrar(datos)
    for mac, nombre in NOMBRES.items():
        print(f"Equipo {datos['equipos'][mac]['numero']}: {nombre}")
    print()
    print("--- Revisión siguiente de ejemplo ---")
    print("La revisión de dominios usa una respuesta de ejemplo, no la API.")
    _, alertas = _revision(datos, TODOS, {**DOMINIOS_PRIMERA, **DOMINIOS_NUEVOS},
                           preguntar=preguntar_ejemplo)
    print()
    print("--- Historial de ejemplo ---")
    filas = [("2026-01-02 11:00", alerta) for alerta in reversed(alertas)]
    for linea in estado.lineas_historial(2, 0, "2026-01-02 10:00", filas, ""):
        print(linea)
    print()
    print("Fin del demo. Estos datos son de ejemplo; no son de tu red.")
