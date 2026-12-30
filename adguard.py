"""Lectura del registro DNS de AdGuard Home."""
import base64
import datetime as dt
import ipaddress
import json
import os
import re
import urllib.parse
import urllib.request

import configuracion


def hora(texto):
    """Convierte la hora de AdGuard, con cualquier cantidad de decimales, a datetime."""
    texto = texto.replace("Z", "+00:00")

    def rellenar(coincide):
        return "." + (coincide.group(1) + "000000")[:6]

    texto = re.sub(r"\.(\d+)", rellenar, texto, count=1)
    return dt.datetime.fromisoformat(texto)


def url_adguard():
    """La URL del panel de AdGuard Home. Falla con un mensaje claro si ADGUARD_URL no sirve."""
    partes = urllib.parse.urlparse(configuracion.ADGUARD)
    if partes.scheme not in ("http", "https") or not partes.hostname:
        raise ValueError(f"ADGUARD_URL no es válida: {configuracion.ADGUARD}. "
                         "Usa una URL como http://127.0.0.1:3001.")
    return partes


def adguard_en_esta_pc(partes=None):
    """True si el panel está en esta PC: localhost o una dirección de loopback."""
    host = (partes or url_adguard()).hostname
    if not host:
        return False
    if host.lower() in ("localhost", "127.0.0.1", "::1"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def avisar_adguard():
    """Comprueba ADGUARD_URL. HTTP hacia otro equipo avisa, pero no bloquea: en la LAN es un uso válido."""
    partes = url_adguard()
    if partes.scheme == "http" and not adguard_en_esta_pc(partes):
        print("OJO: ADGUARD_URL usa HTTP hacia otro equipo. El usuario y la contraseña "
              "de AdGuard Home viajan sin cifrar. En la red de casa se puede usar así.")
    return partes


def pedir_adguard(ruta):
    partes = url_adguard()
    clave = f"{os.environ['ADGUARD_USER']}:{os.environ['ADGUARD_PASS']}".encode()
    cabecera = {"Authorization": "Basic " + base64.b64encode(clave).decode()}
    pedido = urllib.request.Request(f"{configuracion.ADGUARD.rstrip('/')}/control/{ruta}", headers=cabecera)
    # En esta PC las credenciales no deben salir por un proxy del sistema.
    if adguard_en_esta_pc(partes):
        abrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
    else:
        abrir = urllib.request.urlopen
    with abrir(pedido, timeout=20) as respuesta:
        return json.load(respuesta)


def dominio_interno(nombre):
    """True si el nombre es de esta red o de uso interno, y no debe ir a la IA."""
    return nombre == "localhost" or nombre.endswith(configuracion.SUFIJOS_INTERNOS)


def leer_dominios(desde):
    """Devuelve ({dominio: veces}, hora del registro más reciente).

    Un registro vacío no borra `ultima`: se conserva la hora anterior. Un registro
    con hora muy adelantada se ignora, para no tapar las consultas siguientes.
    Los nombres internos no se guardan para la IA. Un nombre raro o con guion bajo
    sí se guarda: esa rareza es justo la señal que se busca.
    """
    dominios, reciente, anterior = {}, desde, ""
    tope = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1)
    for _ in range(configuracion.MAX_PAGINAS):
        consulta = urllib.parse.urlencode({"limit": 500, "older_than": anterior})
        pagina = pedir_adguard(f"querylog?{consulta}")
        registros = pagina.get("data") or []
        for registro in registros:
            cuando = hora(registro["time"])
            if cuando.tzinfo is None:
                cuando = cuando.replace(tzinfo=dt.timezone.utc)
            if cuando > tope:
                continue
            if desde and cuando <= hora(desde):
                return dominios, reciente
            if not reciente or cuando > hora(reciente):
                reciente = registro["time"]
            nombre = registro["question"]["name"].rstrip(".").lower()
            if "." in nombre and not dominio_interno(nombre):
                dominios[nombre] = dominios.get(nombre, 0) + 1
        anterior = pagina.get("oldest") or ""
        if not registros or not anterior:
            break
    return dominios, reciente
