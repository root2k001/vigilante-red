"""Configuración, credenciales y secretos cifrados."""
import ctypes
import getpass
import json
import os
import re
import sys

import rutas

RED = os.environ.get("VIGILANTE_RED", "192.168.18.0/24")
ADGUARD = os.environ.get("ADGUARD_URL", "http://127.0.0.1:3001")
MODELO = os.environ.get("VIGILANTE_MODELO", "gpt-5.6-luna")
OPENAI = "https://api.openai.com/v1/responses"
META = "https://graph.facebook.com/v26.0"
TELEGRAM_API = "https://api.telegram.org"
PLANTILLA, IDIOMA = "aviso_vigilante_red", "es"   # la plantilla que Meta aprueba antes de poder enviar
HORA_RESUMEN = 20   # hora del resumen diario por WhatsApp y por Telegram
MAX_DETALLE = 700   # letras de detalle por mensaje: con el texto de la plantilla queda bajo las 1024 de Meta
MAX_MENSAJES = 5    # mensajes por revisión; lo que no quepa sale en la siguiente
WHATSAPP = ("WHATSAPP_TOKEN", "WHATSAPP_ID", "WHATSAPP_NUMERO")
TELEGRAM = ("TELEGRAM_TOKEN", "TELEGRAM_CHAT_ID")
MAX_DOMINIOS = 150   # dominios que se mandan a la IA por revisión
MAX_PAGINAS = 40     # páginas de 500 registros que se leen de AdGuard
MAX_EQUIPOS_RED = 1024   # tope de direcciones: una /22. Más grande tardaría demasiado en los pings
HORAS_SIN_AVANCE = 3     # horas sin un registro nuevo de AdGuard antes de avisar
MAX_LLAMADAS_IA = 6      # tope de llamadas a la IA por revisión, también al partir un lote
MAX_CORTES_IA = 3        # veces seguidas que un lote cortado puede bloquear la cola
SECRETOS_ENTORNO = ("OPENAI_API_KEY", "ADGUARD_USER", "ADGUARD_PASS", *WHATSAPP, "TELEGRAM_TOKEN")
# Nombres de esta red o de uso interno: no salen de la PC hacia la IA.
# .home.arpa ya entra por .arpa. .localhost, .localdomain e .intranet son el mismo caso.
SUFIJOS_INTERNOS = (".arpa", ".local", ".lan", ".internal", ".home", ".corp",
                    ".home.arpa", ".localhost", ".localdomain", ".intranet")
# Meta no va a aceptar el mismo aviso si se reintenta igual: el contenido o la plantilla no sirven.
# El token, el pago o un corte de red sí se reintentan, porque se pueden corregir.
WHATSAPP_PERMANENTE = {100, 131008, 131009, 131021, 131051, 132005, 132007, 132012}


class Bloque(ctypes.Structure):
    _fields_ = [("tamano", ctypes.c_uint32), ("datos", ctypes.c_void_p)]


def cifrado_windows(funcion, datos):
    """Llama a CryptProtectData o CryptUnprotectData, el cifrado de Windows ligado a tu usuario."""
    memoria = ctypes.create_string_buffer(datos, len(datos))
    entrada, salida = Bloque(len(datos), ctypes.addressof(memoria)), Bloque()
    llamada = getattr(ctypes.WinDLL("crypt32", use_last_error=True), funcion)
    llamada.argtypes = [ctypes.POINTER(Bloque), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                        ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(Bloque)]
    if not llamada(ctypes.byref(entrada), None, None, None, None, 1, ctypes.byref(salida)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(salida.datos, salida.tamano)
    finally:
        liberar = ctypes.WinDLL("kernel32").LocalFree
        liberar.argtypes = [ctypes.c_void_p]
        liberar(salida.datos)


def leer_secretos():
    """Devuelve los secretos, {} si no hay archivo, o None si existe y no se pudo descifrar."""
    if os.name != "nt" or not rutas.SECRETOS.exists():
        return {}
    try:
        return json.loads(cifrado_windows("CryptUnprotectData", rutas.SECRETOS.read_bytes()))
    except (OSError, ValueError):
        print("No pude abrir secretos.dat. No lo voy a sobrescribir. "
              "Si hace falta, bórralo y ejecuta: python vigilante.py --configurar")
        return None


def secretos_o_vacio():
    return leer_secretos() or {}


def secretos_para_guardar():
    """Los secretos actuales. Si el archivo existe y no se abre, aborta para no pisarlo."""
    if os.name != "nt":
        sys.exit("Esto solo funciona en Windows. Usa variables de entorno.")
    datos = leer_secretos()
    if datos is None:
        sys.exit("No pude abrir secretos.dat. No guardé nada, para no pisarlo.")
    return datos


def guardar_secretos(secretos):
    temporal = rutas.SECRETOS.with_name("secretos.tmp")
    temporal.write_bytes(cifrado_windows("CryptProtectData", json.dumps(secretos).encode()))
    temporal.replace(rutas.SECRETOS)


def aplicar_credenciales():
    """Carga secretos.dat sin pisar lo que ya venga en el entorno: gana la variable de entorno."""
    for nombre, valor in secretos_o_vacio().items():
        os.environ.setdefault(nombre, valor)


def pedir_digitos(pregunta, minimo, maximo):
    """Repite la pregunta hasta recibir solo dígitos. Acepta espacios, guiones y el signo + del número."""
    while True:
        valor = re.sub(r"[\s+()-]", "", input(pregunta))
        if valor.isdecimal() and minimo <= len(valor) <= maximo:
            return valor
        print(f"  Eso no es válido: deben ser entre {minimo} y {maximo} dígitos. Inténtalo otra vez.")


def configurar_whatsapp():
    if os.name != "nt":
        sys.exit("--configurar-whatsapp solo funciona en Windows.")
    print("El token no se ve al pegarlo: usa un solo clic derecho y Enter. Los otros dos datos sí se ven.")
    token = getpass.getpass("Token de acceso de Meta: ").strip()
    if len(token) < 50 or re.search(r"\s", token):
        sys.exit("Eso no parece un token de Meta: es un texto largo y sin espacios. No guardé nada.")
    identificador = pedir_digitos("Identificador del número de teléfono (Phone number ID): ", 10, 20)
    numero = pedir_digitos("Tu número de WhatsApp, con código de país: ", 8, 15)
    guardar_secretos(secretos_para_guardar() | dict(zip(WHATSAPP, (token, identificador, numero))))
    print("Guardado y cifrado. Todavía no envié nada. Pruébalo con: python vigilante.py --probar-whatsapp")


def configurar_telegram():
    """Pide el token a ciegas, lo valida, vincula el chat con un código y guarda cifrado."""
    if os.name != "nt":
        sys.exit("--configurar-telegram solo funciona en Windows. Usa variables de entorno.")
    import telegram
    print("El token no se ve al pegarlo: usa un solo clic derecho y Enter.")
    print("Telegram es solo un canal de salida: el bot no acepta órdenes.")
    token = getpass.getpass("Token del bot de Telegram: ").strip()
    ok, usuario, problema = telegram.validar_token(token)
    if not ok:
        sys.exit(f"{problema} No guardé nada.")
    print(f"El token es válido. El bot se llama @{usuario}.")
    listo, offset, problema = telegram.preparar_lectura(token)
    if not listo:
        sys.exit(f"{problema} No guardé nada.")
    codigo = telegram.codigo_vinculo()
    print("Abre Telegram, busca ese bot y envíale exactamente este código:")
    print(codigo)
    print("No se lo reenvíes a nadie. Así no se vincula un chat ajeno que haya escrito al bot.")
    input("Cuando lo hayas enviado, pulsa Enter.")
    chat_id, nombre, problema = telegram.buscar_chat(codigo, token=token, offset=offset)
    if not chat_id:
        sys.exit(f"{problema} No guardé nada.")
    print(f"El código llegó desde: {nombre} (chat {chat_id}).")
    respuesta = input("¿Vincular este chat para los avisos? (s/n): ").strip().lower()
    if respuesta not in ("s", "si", "sí"):
        sys.exit("No vinculé ningún chat. No guardé nada.")
    guardar_secretos(secretos_para_guardar() | {"TELEGRAM_TOKEN": token, "TELEGRAM_CHAT_ID": str(chat_id)})
    print("Guardado y cifrado. Todavía no envié un aviso. Pruébalo con: python vigilante.py --probar-telegram")


def configurar():
    if os.name != "nt":
        sys.exit("--configurar solo funciona en Windows. Usa variables de entorno.")
    secretos = secretos_para_guardar()
    print("Deja en blanco lo que no quieras cambiar. Lo secreto no se ve al escribirlo o pegarlo.")
    respuestas = {
        "ADGUARD_USER": input("Usuario de AdGuard Home: "),
        "ADGUARD_PASS": getpass.getpass("Contraseña de AdGuard Home: "),
        "OPENAI_API_KEY": getpass.getpass("Clave de la API de OpenAI: "),
    }
    secretos.update({nombre: valor.strip() for nombre, valor in respuestas.items() if valor.strip()})
    guardar_secretos(secretos)
    nombres = {"ADGUARD_USER": "usuario", "ADGUARD_PASS": "contraseña", "OPENAI_API_KEY": "clave de la API"}
    print("Guardado y cifrado:", ", ".join(texto for nombre, texto in nombres.items() if nombre in secretos))
    aplicar_credenciales()
    if os.environ.get("ADGUARD_USER") and os.environ.get("ADGUARD_PASS"):
        # Importación tardía: AdGuard lee ADGUARD de este módulo.
        import adguard
        try:
            adguard.avisar_adguard()
            adguard.pedir_adguard("status")
            print("AdGuard Home aceptó el usuario y la contraseña.")
        except ValueError as error:
            print(f"OJO: {error}")
        except OSError as error:
            rechazo = getattr(error, "code", None) in (401, 403)
            print("OJO: AdGuard Home no aceptó el usuario o la contraseña. Ejecuta esto otra vez." if rechazo
                  else f"OJO: no pude comprobar AdGuard Home ({error}).")
