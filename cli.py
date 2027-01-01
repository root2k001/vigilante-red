"""Línea de comandos, revisión y tarea programada."""
import argparse
import datetime as dt
import getpass
import ipaddress
import os
import sqlite3
import subprocess
import sys
import urllib.error
from pathlib import Path
from xml.sax.saxutils import escape

import adguard
import avisos
import configuracion
import estado
import ia
import red
import rutas
import telegram

SOLO = "--solo" in sys.argv   # así lo llama la tarea programada, sin ventana


def hace_horas(marca, horas):
    """True si `marca` es una fecha ISO y ya pasaron al menos esas horas."""
    if not marca:
        return False
    try:
        cuando = dt.datetime.fromisoformat(marca)
    except ValueError:
        return False
    if cuando.tzinfo is None:
        cuando = cuando.replace(tzinfo=dt.datetime.now().astimezone().tzinfo)
    return dt.datetime.now(cuando.tzinfo) - cuando >= dt.timedelta(hours=horas)


def revisar(usar_ia, repasar=False):
    with estado.con_bloqueo():
        return _revisar(usar_ia, repasar)


def incorporar_equipos(datos, conectados, alertas):
    """Añade al inventario los equipos que aún no estaban. En la primera vez no alerta."""
    # Si se retiraron todos, el inventario ya empezó: un equipo que vuelve avisa como nuevo.
    primera_vez = not datos["equipos"] and datos.get("siguiente_numero", 1) == 1
    for mac, ip in conectados.items():
        if mac not in datos["equipos"]:
            numero = estado.asegurar_siguiente_numero(datos)
            datos["equipos"][mac] = {"numero": numero, "nombre": ""}
            datos["siguiente_numero"] = numero + 1
            if not primera_vez:
                pista = ", MAC aleatoria, quizá un celular" if red.mac_aleatoria(mac) else ""
                alertas.append(f"Equipo nuevo {numero} en {ip}{pista}")
    return primera_vez


def mostrar_equipos(conectados, datos):
    """Lista en pantalla los equipos que respondieron. El demo usa el mismo formato."""
    print(f"Equipos que respondieron: {len(conectados)}")
    # En pantalla sale solo el inicio de la MAC (el fabricante); completa queda en estado.json.
    for mac, ip in sorted(conectados.items(), key=lambda par: ipaddress.ip_address(par[1])):
        equipo = datos["equipos"][mac]
        print(f"  {equipo['numero']:>3}  {ip:<15}  {mac[:8]}:…  {equipo['nombre'] or '(sin nombre)'}")


def incorporar_dominios(datos, vistos):
    """Separa los dominios nuevos y, si ya hubo una primera lectura, los deja pendientes de la IA."""
    conocidos = set(datos["dominios"])
    nuevos = [d for d in vistos if d not in conocidos]
    datos["dominios"] += nuevos
    print(f"Dominios nuevos: {len(nuevos)}")
    if datos["aprendio_dominios"]:
        datos["pendientes"] += nuevos
    elif vistos:
        datos["aprendio_dominios"] = True
        print("Primera lectura: se guardan como conocidos, sin revisarlos.")
    return nuevos


def mostrar_cierre(fallo, datos, alertas):
    """Cierra la revisión en pantalla: incompleta, pendiente, repaso o sin alertas."""
    if fallo:
        print(f"REVISIÓN INCOMPLETA: {fallo}.")
    if datos["pendientes"]:
        print(f"PENDIENTE: {len(datos['pendientes'])} dominios sin evaluar por la IA.")
    if datos.get("repaso"):
        print(f"REPASO: {len(datos['repaso'])} dominios conocidos aún por revisar.")
    if not fallo and not datos["pendientes"] and not datos.get("repaso") and not alertas:
        print("Revisión completa, sin alertas.")


def _revisar(usar_ia, repasar=False):
    datos, fallos = estado.cargar(), []
    # Si la revisión anterior se cortó después de guardar, esas alertas siguen pendientes de aviso.
    alertas = list(datos.get("avisos") or [])
    vistos, nuevos = {}, []

    try:
        red.red_vigilada()
        adguard.avisar_adguard()
    except ValueError as error:
        print(error)
        if SOLO:
            avisos.avisar_inesperado(error)
        raise SystemExit(str(error))

    try:
        conectados = red.buscar_equipos()
    except OSError as error:
        fallos.append(str(error))
        conectados = {}
    incorporar_equipos(datos, conectados, alertas)
    mostrar_equipos(conectados, datos)

    if not conectados:
        datos["sin_equipos"] = datos.get("sin_equipos", 0) + 1
        if datos["sin_equipos"] >= 2:
            fallos.append("ningún equipo respondió")
    else:
        datos["sin_equipos"] = 0

    ahora = dt.datetime.now().isoformat()
    if os.environ.get("ADGUARD_USER") and os.environ.get("ADGUARD_PASS"):
        try:
            anterior = datos["ultima"]
            vistos, datos["ultima"] = adguard.leer_dominios(datos["ultima"])
            if datos["ultima"] and datos["ultima"] != anterior:
                datos["ultima_avance"] = ahora
            elif not datos.get("ultima_avance"):
                datos["ultima_avance"] = ahora
            elif hace_horas(datos["ultima_avance"], configuracion.HORAS_SIN_AVANCE):
                fallos.append("AdGuard Home lleva horas sin registrar consultas nuevas")
            nuevos = incorporar_dominios(datos, vistos)
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                fallos.append("AdGuard Home no aceptó el usuario o la contraseña")
            else:
                fallos.append(f"no pude leer AdGuard Home ({error})")
        except (OSError, ValueError, KeyError) as error:
            fallos.append(f"no pude leer AdGuard Home ({error})")
    else:
        fallos.append("faltan las credenciales de AdGuard Home, solo revisé equipos")

    if repasar and usar_ia:
        ia.iniciar_repaso(datos)
    if usar_ia and not os.environ.get("OPENAI_API_KEY"):
        fallos.append("falta la clave de la API, Luna no revisó nada")
    if usar_ia and (datos["pendientes"] or datos.get("repaso")) and os.environ.get("OPENAI_API_KEY"):
        ia.evaluar_con_ia(datos, vistos, alertas, fallos)
    try:
        # El historial y MCP solo ven los dominios nuevos que la IA aún no evaluó, no el repaso.
        estado.anotar_historial(len(conectados), len(nuevos), alertas, "; ".join(fallos), datos["pendientes"])
    except (OSError, sqlite3.Error) as error:
        fallos.append(f"no pude guardar el historial ({error})")
    # Al ejecutarse solo, un fallo avisa la primera vez, para que no pase inadvertido.
    fallo = "; ".join(fallos)
    if fallo and SOLO and fallo != datos.get("fallo"):
        aviso = f"Revisión incompleta: {fallo}."
        if aviso not in alertas:
            alertas.append(aviso)
    datos["fallo"] = fallo
    datos["fallo_inesperado"] = ""
    whatsapp_activo = all(os.environ.get(nombre) for nombre in configuracion.WHATSAPP)
    telegram_activo = telegram.activo()
    if whatsapp_activo:
        avisos.encolar_whatsapp(datos, alertas, len(nuevos))
    if telegram_activo:
        telegram.encolar(datos, alertas, len(nuevos))
    # Primero se guarda la cola: si el proceso se corta, las alertas no se pierden.
    datos["avisos"] = alertas
    estado.guardar(datos)
    # Cada canal envía por su cuenta: un fallo o una cola pendiente en uno no salta al otro.
    if whatsapp_activo:
        try:
            problema = avisos.enviar_cola_whatsapp(datos, len(conectados))
        except Exception as error:
            problema = avisos.sin_secretos(f"no pude enviar por WhatsApp ({error})")
            print(f"No salió el aviso por WhatsApp: {problema}.")
        if problema and SOLO:
            extra = f"No salió el aviso por WhatsApp: {problema}."
            if extra not in alertas:
                alertas.append(extra)
                datos["avisos"] = alertas
    if telegram_activo:
        try:
            problema = telegram.enviar_cola(datos, len(conectados))
        except Exception as error:
            problema = telegram.ocultar_token(f"no pude enviar por Telegram ({error})")
            print(f"No salió el aviso por Telegram: {problema}.")
        if problema and SOLO:
            extra = f"No salió el aviso por Telegram: {telegram.ocultar_token(problema)}."
            if extra not in alertas:
                alertas.append(extra)
                datos["avisos"] = alertas
    avisos.avisar(alertas)
    datos["avisos"] = []
    estado.guardar(datos)
    try:
        rutas.archivo_fallo_inesperado().unlink()
    except OSError:
        pass
    mostrar_cierre(fallo, datos, alertas)
    return bool(fallo)


def nombrar(numero, nombre):
    with estado.con_bloqueo():
        datos = estado.cargar()
        for equipo in datos["equipos"].values():
            if equipo["numero"] == numero:
                equipo["nombre"] = nombre
                estado.guardar(datos)
                return print(f"Equipo {numero}: {nombre}")
        sys.exit(f"No existe el equipo {numero}.")


def retirar(numero):
    """Saca el equipo del inventario. Su número no se reutiliza."""
    with estado.con_bloqueo():
        datos = estado.cargar()
        for mac, equipo in list(datos["equipos"].items()):
            if equipo["numero"] == numero:
                del datos["equipos"][mac]
                estado.asegurar_siguiente_numero(datos)
                estado.guardar(datos)
                return print(f"Retiré el equipo {numero}. Si vuelve a conectarse, avisaré como nuevo.")
        sys.exit(f"No existe el equipo {numero}.")


def uso_incorrecto(mensaje):
    print(mensaje)
    raise SystemExit(2)


def comprobar_opciones(datos):
    """Rechaza combinaciones que se contradicen. --sin-ia con --entrar sigue valiendo."""
    acciones = []
    if datos.nombrar:
        acciones.append("--nombrar")
    if datos.retirar is not None:
        acciones.append("--retirar")
    if datos.historial is not None:
        acciones.append("--historial")
    if datos.configurar:
        acciones.append("--configurar")
    if datos.configurar_whatsapp:
        acciones.append("--configurar-whatsapp")
    if datos.quitar_whatsapp:
        acciones.append("--quitar-whatsapp")
    if datos.probar_whatsapp:
        acciones.append("--probar-whatsapp")
    if datos.configurar_telegram:
        acciones.append("--configurar-telegram")
    if datos.quitar_telegram:
        acciones.append("--quitar-telegram")
    if datos.probar_telegram:
        acciones.append("--probar-telegram")
    if datos.programar:
        acciones.append("--programar")
    if datos.desprogramar:
        acciones.append("--desprogramar")
    if datos.demo:
        acciones.append("--demo")
    de_revision = []
    if datos.sin_ia:
        de_revision.append("--sin-ia")
    if datos.entrar:
        de_revision.append("--entrar")
    if datos.repasar:
        de_revision.append("--repasar")
    if datos.solo:
        de_revision.append("--solo")
    if len(acciones) > 1:
        uso_incorrecto("Usa una sola acción a la vez. Recibí: " + ", ".join(acciones) + ".")
    if acciones and de_revision:
        uso_incorrecto(f"{de_revision[0]} solo vale en una revisión, no junto con {acciones[0]}.")
    if datos.repasar and datos.sin_ia:
        uso_incorrecto("--repasar necesita la IA: no lo combines con --sin-ia.")


def programar():
    """Crea una tarea de Windows cada hora, sin ventana y sin permisos de administrador."""
    if os.name != "nt":
        sys.exit("--programar solo funciona en Windows.")
    python = Path(sys.executable).with_name("pythonw.exe")
    if not python.exists():
        sys.exit(f"No encuentro {python}")
    inicio = (dt.datetime.now() + dt.timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%S")
    usuario = f"{os.environ['USERDOMAIN']}\\{os.environ['USERNAME']}"
    xml = f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <Triggers><TimeTrigger>
    <Repetition><Interval>PT1H</Interval></Repetition>
    <StartBoundary>{inicio}</StartBoundary>
  </TimeTrigger></Triggers>
  <Principals><Principal id="Author">
    <UserId>{escape(usuario)}</UserId>
    <LogonType>InteractiveToken</LogonType>
    <RunLevel>LeastPrivilege</RunLevel>
  </Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT15M</ExecutionTimeLimit>
  </Settings>
  <Actions Context="Author"><Exec>
    <Command>{escape(str(python))}</Command>
    <Arguments>{escape(f'"{rutas.SCRIPT}" --solo')}</Arguments>
    <WorkingDirectory>{escape(str(rutas.CARPETA))}</WorkingDirectory>
  </Exec></Actions>
</Task>"""
    archivo = rutas.CARPETA / "tarea.xml"
    archivo.write_text(xml, encoding="utf-16")
    fallo = subprocess.run(["schtasks", "/Create", "/TN", rutas.TAREA, "/XML", str(archivo), "/F"]).returncode
    archivo.unlink()
    if fallo:
        sys.exit("Windows no aceptó la tarea.")
    print("Listo: se ejecuta en 2 minutos y luego cada hora. El resultado queda en ultima-revision.txt")


def principal():
    opciones = argparse.ArgumentParser(
        description="Vigila los equipos y dominios de la red",
        epilog=("vigilante.py es la entrada. El resto está en módulos de esta carpeta: "
                "configuración, red, AdGuard, IA, avisos, Telegram, estado e historial, el modo demo y esta línea de comandos. "
                "Los datos siguen junto a vigilante.py. "
                "Códigos de salida: 0 si terminó bien; 1 si la revisión quedó incompleta o hubo un error; "
                "2 si las opciones no se pueden usar juntas. "
                "--sin-ia se puede combinar con --entrar. --repasar no se combina con --sin-ia. "
                "--demo muestra datos de ejemplo y no toca la red ni los archivos reales."),
        formatter_class=argparse.RawDescriptionHelpFormatter)
    opciones.add_argument("--demo", action="store_true",
                          help="mostrar una revisión con datos de ejemplo, sin red ni archivos reales")
    opciones.add_argument("--sin-ia", action="store_true", help="no usar la API de OpenAI")
    opciones.add_argument("--entrar", action="store_true", help="pedir usuario y contraseña de AdGuard Home")
    opciones.add_argument("--configurar", action="store_true", help="guardar las credenciales cifradas")
    opciones.add_argument("--repasar", action="store_true", help="revisar con IA también los dominios conocidos")
    opciones.add_argument("--historial", nargs="?", const="", metavar="TEXTO", help="ver las alertas pasadas")
    opciones.add_argument("--programar", action="store_true", help="ejecutarlo cada hora")
    opciones.add_argument("--desprogramar", action="store_true", help="quitar la tarea programada")
    opciones.add_argument("--configurar-whatsapp", action="store_true", help="guardar los datos de WhatsApp cifrados")
    opciones.add_argument("--probar-whatsapp", action="store_true", help="enviar un aviso de prueba")
    opciones.add_argument("--quitar-whatsapp", action="store_true", help="apagar los avisos por WhatsApp")
    opciones.add_argument("--configurar-telegram", action="store_true", help="guardar los datos de Telegram cifrados")
    opciones.add_argument("--probar-telegram", action="store_true", help="enviar un aviso de prueba por Telegram")
    opciones.add_argument("--quitar-telegram", action="store_true", help="apagar los avisos por Telegram")
    opciones.add_argument("--solo", action="store_true", help=argparse.SUPPRESS)
    opciones.add_argument("--nombrar", nargs=2, metavar=("NUMERO", "NOMBRE"), help="poner nombre a un equipo")
    opciones.add_argument("--retirar", type=int, metavar="NUMERO", help="sacar un equipo del inventario")
    datos = opciones.parse_args()
    comprobar_opciones(datos)
    if datos.demo:
        import demo
        demo.ejecutar()
    elif datos.nombrar:
        nombrar(int(datos.nombrar[0]), datos.nombrar[1])
    elif datos.retirar is not None:
        retirar(datos.retirar)
    elif datos.historial is not None:
        estado.ver_historial(datos.historial)
    elif datos.configurar:
        configuracion.configurar()
    elif datos.configurar_whatsapp:
        configuracion.configurar_whatsapp()
    elif datos.quitar_whatsapp:
        avisos.quitar_whatsapp()
    elif datos.probar_whatsapp:
        configuracion.aplicar_credenciales()
        if not all(os.environ.get(nombre) for nombre in configuracion.WHATSAPP):
            sys.exit("Primero ejecuta: python vigilante.py --configurar-whatsapp")
        problema, _ = avisos.enviar_whatsapp(0, 0, [avisos.para_whatsapp(
            "ESTO ES UNA PRUEBA. Dominio con riesgo alto: banco-falso.example (consultas: 3). Imita a un banco.")])
        print(f"No salió: {problema}." if problema else
              "Meta aceptó el aviso. Eso no confirma que haya llegado: compruébalo en tu WhatsApp.")
    elif datos.configurar_telegram:
        configuracion.configurar_telegram()
    elif datos.quitar_telegram:
        telegram.quitar()
    elif datos.probar_telegram:
        configuracion.aplicar_credenciales()
        if not telegram.activo():
            sys.exit("Primero ejecuta: python vigilante.py --configurar-telegram")
        partes = telegram.partir(telegram.para_telegram(
            "ESTO ES UNA PRUEBA. Dominio con riesgo alto: banco-falso.example (consultas: 3). Imita a un banco."))
        problema = ""
        for parte in partes:
            ok, problema, _, _ = telegram.enviar_parte(parte)
            if not ok:
                break
        print(f"No salió: {telegram.ocultar_token(problema)}." if problema else
              "Telegram aceptó el aviso. Compruébalo en el chat del bot.")
    elif datos.programar:
        programar()
    elif datos.desprogramar:
        subprocess.run(["schtasks", "/Delete", "/TN", rutas.TAREA, "/F"])
    else:
        configuracion.aplicar_credenciales()
        if datos.entrar:
            os.environ["ADGUARD_USER"] = input("Usuario de AdGuard Home: ").strip()
            os.environ["ADGUARD_PASS"] = getpass.getpass("Contraseña (no se ve al escribir): ")
        if revisar(not datos.sin_ia, datos.repasar):
            sys.exit(1)


def arrancar():
    if SOLO:
        sys.stdout = sys.stderr = rutas.SALIDA.open("w", encoding="utf-8", buffering=1)
        print(dt.datetime.now().strftime("%Y-%m-%d %H:%M"))
    # En Windows, si no se fija UTF-8, la consola y las tuberías usan otra página
    # de códigos y los acentos de la ayuda y de los errores salen rotos.
    for flujo in (sys.stdout, sys.stderr):
        if hasattr(flujo, "reconfigure"):
            flujo.reconfigure(encoding="utf-8", errors="replace")
    try:
        principal()
    except SystemExit:
        raise
    except Exception as error:
        avisos.avisar_inesperado(error)
        sys.exit(1)
