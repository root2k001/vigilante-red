"""Búsqueda de equipos: pings, tabla ARP y la red vigilada."""
import ipaddress
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

import configuracion
import rutas


def leer_arp(texto, red):
    """Saca los pares (IP, MAC) de la salida de `arp -a`."""
    equipos = {}
    for ip, mac in re.findall(r"(\d+\.\d+\.\d+\.\d+)\W+(?:at )?((?:[0-9a-fA-F]{2}[-:]){5}[0-9a-fA-F]{2})", texto):
        mac = mac.lower().replace("-", ":")
        direccion = ipaddress.ip_address(ip)
        if direccion not in red or direccion == red.broadcast_address:
            continue
        if int(mac[:2], 16) & 1:  # multidifusión: no es un equipo
            continue
        equipos[mac] = ip
    return equipos


def red_vigilada():
    """La red a vigilar. Falla con un mensaje claro si VIGILANTE_RED no sirve, antes de hacer pings.

    Acepta la IP de un equipo con su máscara, como 192.168.1.10/24, y usa esa red.
    """
    try:
        red = ipaddress.ip_network(configuracion.RED, strict=False)
    except ValueError:
        raise ValueError(f"VIGILANTE_RED no es válida: {configuracion.RED}. Usa una red IPv4, por ejemplo "
                         "192.168.18.0/24, o la IP de un equipo con su máscara, como 192.168.1.10/24.")
    if red.version != 4:
        raise ValueError(f"VIGILANTE_RED debe ser una red IPv4, no {configuracion.RED}. IPv6 no se vigila.")
    if red.num_addresses > configuracion.MAX_EQUIPOS_RED:
        raise ValueError(f"VIGILANTE_RED es demasiado grande: {configuracion.RED}. Usa como máximo una /22 "
                         f"({configuracion.MAX_EQUIPOS_RED} direcciones).")
    return red


def buscar_equipos():
    """Hace ping a toda la red para que Windows llene su tabla ARP y la lee."""
    red = red_vigilada()
    opciones = ["-n", "1", "-w", "500"] if os.name == "nt" else ["-c", "1", "-W", "1"]

    def ping(ip):
        subprocess.run(["ping", *opciones, str(ip)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=rutas.SIN_VENTANA)

    with ThreadPoolExecutor(64) as grupo:
        list(grupo.map(ping, red.hosts()))
    try:
        lectura = subprocess.run(["arp", "-a"], capture_output=True, text=True, errors="replace",
                                 creationflags=rutas.SIN_VENTANA)
    except OSError as error:
        raise OSError(f"no pude ejecutar arp ({error})") from error
    if lectura.returncode:
        detalle = (lectura.stderr or lectura.stdout or "").strip() or f"código {lectura.returncode}"
        raise OSError(f"arp falló ({detalle})")
    return leer_arp(lectura.stdout, red)


def mac_aleatoria(mac):
    """Los celulares suelen inventar una MAC por cada wifi; se nota en este bit."""
    return bool(int(mac[:2], 16) & 2)
