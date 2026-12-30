"""Avisos en Windows, en alertas.txt y por WhatsApp. Telegram está en telegram.py."""
import datetime as dt
import json
import os
import re
import subprocess
import urllib.error
import urllib.request

import configuracion
import estado
import rutas


def mostrar_alertas(mensajes):
    """Escribe las alertas en pantalla. El demo y la revisión real usan el mismo texto."""
    for mensaje in mensajes:
        print("ALERTA:", mensaje)


def avisar(mensajes):
    ahora = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    with rutas.ALERTAS.open("a", encoding="utf-8") as archivo:
        mostrar_alertas(mensajes)
        for mensaje in mensajes:
            archivo.write(f"{ahora}  {mensaje}\n")
    if os.name != "nt" or not mensajes:
        return
    # El texto viaja en una variable de entorno para que nunca se ejecute como código.
    globo = ("Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
             "$n=New-Object System.Windows.Forms.NotifyIcon;$n.Icon=[System.Drawing.SystemIcons]::Warning;"
             "$n.Visible=$true;$n.ShowBalloonTip(10000,'Vigilante de red',$env:VIGILANTE_AVISO,'Warning');"
             "Start-Sleep 10;$n.Dispose()")
    texto = mensajes[0] if len(mensajes) == 1 else f"{len(mensajes)} alertas nuevas. Mira alertas.txt"
    subprocess.run(["powershell", "-NoProfile", "-Command", globo], env={**os.environ, "VIGILANTE_AVISO": texto[:200]},
                   creationflags=rutas.SIN_VENTANA)


def para_whatsapp(alerta):
    """Una sola línea, como exige Meta. Escribe malo[.]com para que un dominio peligroso no se pueda tocar."""
    alerta = re.sub(r"(?<=\w)\.(?=[^\W\d])", "[.]", " ".join(alerta.split()))
    return alerta if len(alerta) <= 340 else alerta[:339] + "…"


def repartir(alertas):
    """Agrupa las alertas en mensajes que no pasen de MAX_DETALLE. Devuelve listas de alertas."""
    grupos = []
    for alerta in alertas:
        if grupos and len(" | ".join([*grupos[-1], alerta])) <= configuracion.MAX_DETALLE:
            grupos[-1].append(alerta)
        else:
            grupos.append([alerta])
    return grupos


def toca_resumen(ultimo, ahora):
    """Si la PC estaba apagada a esa hora, el resumen sale en la primera revisión posterior."""
    corte = ahora.replace(hour=configuracion.HORA_RESUMEN, minute=0, second=0, microsecond=0)
    if ahora < corte:
        corte -= dt.timedelta(days=1)
    return dt.datetime.fromisoformat(ultimo) < corte


def resultado(alertas, sin_evaluar, fallo=""):
    """Texto de la última variable de la plantilla.

    Si hay dominios en espera o un fallo vigente, no deja un «sin alertas» a secas.
    """
    texto = " | ".join(alertas).rstrip(".") or "sin alertas nuevas"
    if sin_evaluar:
        siguen = "dominio sigue" if sin_evaluar == 1 else "dominios siguen"
        texto += f"{' |' if alertas else ', pero'} {sin_evaluar} {siguen} sin evaluar por la IA"
    if fallo:
        extra = f"revisión incompleta: {fallo}"
        texto = extra if texto == "sin alertas nuevas" else f"{texto} | {extra}"
    return texto if len(texto) <= configuracion.MAX_DETALLE else texto[:configuracion.MAX_DETALLE - 1] + "…"


def enviar_whatsapp(equipos, dominios, alertas, sin_evaluar=0, fallo=""):
    """Manda las cantidades y el detalle de las alertas, nunca una MAC.

    Devuelve (fallo, permanente). fallo es "" si Meta aceptó el envío: eso no
    confirma que el mensaje haya llegado al teléfono.
    """
    valores = (dt.datetime.now().strftime("%d/%m %H:%M"), equipos, dominios,
               resultado(alertas, sin_evaluar, fallo))
    cuerpo = {
        "messaging_product": "whatsapp", "to": os.environ["WHATSAPP_NUMERO"], "type": "template",
        "template": {"name": configuracion.PLANTILLA, "language": {"code": configuracion.IDIOMA}, "components": [
            {"type": "body", "parameters": [{"type": "text", "text": str(valor)} for valor in valores]}]},
    }
    pedido = urllib.request.Request(
        f"{configuracion.META}/{os.environ['WHATSAPP_ID']}/messages", json.dumps(cuerpo).encode(), {
            "Content-Type": "application/json", "Authorization": f"Bearer {os.environ['WHATSAPP_TOKEN']}"})
    try:
        with urllib.request.urlopen(pedido, timeout=30):
            return "", False
    except urllib.error.HTTPError as error:
        try:
            detalle = json.load(error)["error"]
            codigo = detalle["code"]
            original = f"{detalle.get('message', '')} [{codigo}/{detalle.get('error_subcode', '-')}]"
        except (ValueError, KeyError, TypeError):
            codigo, original = f"HTTP {error.code}", "sin detalle"
        permiso = "falta un permiso: revisa el token y el acceso a la cuenta de WhatsApp y a la de mensajería"
        motivos = {10: permiso, 200: permiso, 190: "el token venció o no es válido",
                   131030: "tu número no está en la lista de destinatarios",
                   132001: f"la plantilla {configuracion.PLANTILLA} no existe en idioma "
                           f"{configuracion.IDIOMA} o aún no está aprobada",
                   132000: f"la plantilla {configuracion.PLANTILLA} no tiene las 4 variables que envía el script",
                   131042: "Meta pide un método de pago"}
        permanente = codigo in configuracion.WHATSAPP_PERMANENTE
        return f"{motivos.get(codigo, 'Meta rechazó el envío')}. Respuesta de Meta: {original}", permanente
    except OSError as error:
        return f"no pude conectar con Meta ({error})", False


def vaciar_cola_whatsapp():
    """Borra las alertas que esperaban salir por WhatsApp. Devuelve cuántas había."""
    if not rutas.ESTADO.exists():
        return 0
    with estado.con_bloqueo():
        datos = estado.cargar()
        cola = datos.get("whatsapp")
        if not isinstance(cola, dict):
            return 0
        pendientes = list(cola.get("alertas") or [])
        cola["alertas"] = []
        cola["dominios"] = 0
        cola["fallo"] = ""
        datos["whatsapp"] = cola
        estado.guardar(datos)
        return len(pendientes)


def quitar_whatsapp():
    import configuracion as credenciales
    credenciales.guardar_secretos({nombre: valor for nombre, valor in credenciales.secretos_para_guardar().items()
                                   if nombre not in configuracion.WHATSAPP})
    try:
        pendientes = vaciar_cola_whatsapp()
    except (OSError, ValueError, SystemExit) as error:
        print(f"Quité las credenciales, pero no pude vaciar la cola de WhatsApp ({error}).")
        pendientes = None
    print("Avisos por WhatsApp apagados y datos borrados de esta PC.")
    if pendientes:
        print(f"También borré {pendientes} alerta(s) que esperaban salir por WhatsApp.")


def sin_secretos(texto):
    """Quita secretos y MAC completas de un aviso. El texto puede acabar en alertas.txt o en WhatsApp."""
    texto = str(texto)
    for nombre in configuracion.SECRETOS_ENTORNO:
        valor = os.environ.get(nombre)
        if valor:
            texto = texto.replace(valor, "***")
    return re.sub(r"(?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}",
                  lambda m: m.group(0)[:8] + ":…", texto)


def avisar_inesperado(error):
    """Avisa de un error no previsto. El mismo aviso no se repite en la siguiente hora."""
    mensaje = sin_secretos(f"Error inesperado: {error}")
    previo = ""
    try:
        if rutas.ESTADO.exists():
            previo = json.loads(rutas.ESTADO.read_text(encoding="utf-8")).get("fallo_inesperado", "")
    except (OSError, ValueError, AttributeError):
        previo = ""
    if not previo and rutas.archivo_fallo_inesperado().exists():
        previo = rutas.archivo_fallo_inesperado().read_text(encoding="utf-8")
    print(mensaje)
    if mensaje != previo:
        try:
            avisar([mensaje])
        except OSError:
            pass
        try:
            with estado.con_bloqueo():
                if rutas.ESTADO.exists():
                    datos = json.loads(rutas.ESTADO.read_text(encoding="utf-8"))
                    if isinstance(datos, dict):
                        datos["fallo_inesperado"] = mensaje
                        estado.guardar(datos)
        except (OSError, ValueError, TypeError, SystemExit):
            pass
        try:
            rutas.archivo_fallo_inesperado().write_text(mensaje, encoding="utf-8")
        except OSError:
            pass
    return mensaje


def encolar_whatsapp(datos, alertas, dominios):
    """Deja las alertas en la cola de WhatsApp, sin enviar todavía."""
    ahora = dt.datetime.now()
    previo = datos.get("whatsapp") or {"dominios": 0, "resumen": ahora.isoformat(), "fallo": ""}
    datos["whatsapp"] = {
        "dominios": previo.get("dominios", 0) + dominios,
        "alertas": previo.get("alertas", []) + [para_whatsapp(alerta) for alerta in alertas],
        "resumen": previo.get("resumen", ahora.isoformat()),
        "fallo": previo.get("fallo", ""),
    }


def enviar_cola_whatsapp(datos, equipos):
    """Envía la cola. Un rechazo temporal se reintenta. Uno permanente no bloquea los siguientes."""
    ahora = dt.datetime.now()
    previo = datos.get("whatsapp") or {"dominios": 0, "alertas": [], "resumen": ahora.isoformat(), "fallo": ""}
    dominios, pendientes = previo.get("dominios", 0), list(previo.get("alertas", []))
    resumen, problema = previo.get("resumen", ahora.isoformat()), ""
    grupos = repartir(pendientes) or ([[]] if toca_resumen(resumen, ahora) else [])
    fallo = datos.get("fallo", "")
    enviados, saltados = 0, []
    for grupo in grupos:
        if enviados >= configuracion.MAX_MENSAJES:
            break
        # El mensaje que vale como resumen del día dice también cuántos dominios esperan a la IA
        # y, si sigue vigente, el fallo de la revisión. Así un silencio no parece una buena noticia.
        diario = toca_resumen(resumen, ahora)
        espera = len(datos.get("pendientes", [])) if diario else 0
        problema, permanente = enviar_whatsapp(equipos, dominios, grupo, espera, fallo if diario or not grupo else "")
        enviados += 1
        if problema and not permanente:
            print(f"No salió el aviso por WhatsApp: {problema}.")
            break
        if problema and permanente:
            print(f"Meta rechazó este aviso de forma permanente: {problema}. "
                  "No lo reintento y sigo con los siguientes.")
            saltados.append(problema)
            pendientes, dominios = pendientes[len(grupo):], 0
            if diario:
                resumen = ahora.isoformat()
            problema = ""
            continue
        pendientes, dominios = pendientes[len(grupo):], 0
        if diario:
            resumen = ahora.isoformat()
        problema = ""
    if saltados and not problema:
        problema = f"Meta rechazó de forma permanente {len(saltados)} aviso(s)"
        print(problema + ". El detalle quedó arriba; no se descartó en silencio.")
    datos["whatsapp"] = {"dominios": dominios, "alertas": pendientes, "resumen": resumen, "fallo": problema}
    return problema if problema != previo.get("fallo", "") else ""


def avisar_por_whatsapp(datos, equipos, dominios, alertas):
    """Escribe si hay alertas o toca el resumen diario. Lo que no salga queda para la próxima revisión."""
    encolar_whatsapp(datos, alertas, dominios)
    return enviar_cola_whatsapp(datos, equipos)
