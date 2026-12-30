"""Avisos por Telegram. Solo envía: no lee órdenes del chat.

Usa la Bot API oficial por HTTPS. El token va en la URL, así que nunca se
imprime ni se guarda fuera de secretos.dat. El texto sale en plano, sin
parse_mode: los nombres de dispositivos y los dominios no son de fiar.
"""
import datetime as dt
import json
import os
import re
import secrets
import time
import unicodedata
import urllib.error
import urllib.request

import avisos
import configuracion
import estado
import rutas

# La documentación oficial pide 1-4096 caracteres tras interpretar entidades
# y no nombra la unidad. Los offset de las entidades sí van en UTF-16.
# Aquí el tope se cuenta en puntos de código Unicode, que es lo que mide
# len() en Python: un emoji cuenta como uno. No se parte un punto de código.
MAX_TEXTO = 4096
MAX_ENVIOS = 20          # partes por revisión; el resto queda en cola
ESPERA_429_MAX = 30      # segundos que se esperan en esta revisión si llega retry_after
INTENTOS_CHAT = 8        # lecturas de getUpdates al vincular
ESPERA_CHAT = 3          # segundos entre esas lecturas
TOKEN_TELEGRAM = re.compile(r"^\d{6,}:[A-Za-z0-9_-]{30,}$")


def activo():
    """True si hay token y chat. Sin los dos, Telegram sigue apagado."""
    return all(os.environ.get(nombre) for nombre in configuracion.TELEGRAM)


def largo(texto):
    """Puntos de código Unicode, la unidad del tope de 4096."""
    return len(texto)


def ocultar_token(texto, token=None):
    """Quita el token, otros secretos largos, la URL de la API y las MAC completas.

    No usa el redactor de avisos sobre textos cortos: un usuario de una letra
    no puede vaciar el mensaje. El texto puede acabar en pantalla o en alertas.txt.
    """
    texto = str(texto)
    candidatos = []
    token = token if token is not None else os.environ.get("TELEGRAM_TOKEN", "")
    if token:
        candidatos.append(token)
        citados = urllib.request.quote(token, safe="")
        if citados != token:
            candidatos.append(citados)
    for nombre in configuracion.SECRETOS_ENTORNO:
        valor = os.environ.get(nombre)
        if valor:
            candidatos.append(valor)
    for valor in sorted(set(candidatos), key=len, reverse=True):
        if len(valor) >= 8:
            texto = texto.replace(valor, "***")
    texto = re.sub(r"https://api\.telegram\.org/bot[^/\s]+", "https://api.telegram.org/bot***", texto)
    texto = re.sub(r"/bot\d{6,}:[A-Za-z0-9_-]+", "/bot***", texto)
    return re.sub(r"(?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}",
                  lambda m: m.group(0)[:8] + ":…", texto)


def para_telegram(alerta):
    """El detalle completo, sin recorte. Quita secretos y MAC; no reescribe el dominio."""
    return ocultar_token(alerta)


def _avance_seguro(texto, corte):
    """No deja el corte en medio de un emoji compuesto, un selector o una tilde combinada."""
    while corte > 1:
        anterior, siguiente = texto[corte - 1], texto[corte] if corte < len(texto) else ""
        if siguiente and (unicodedata.combining(siguiente) or siguiente == "\u200d"
                          or "\ufe00" <= siguiente <= "\ufe0f" or anterior == "\u200d"):
            corte -= 1
            continue
        break
    return max(corte, 1)


def partir(texto, tope=MAX_TEXTO):
    """Parte un texto largo en mensajes ordenados. No pierde contenido ni puntos de código."""
    texto = str(texto)
    if not texto:
        return []
    if largo(texto) <= tope:
        return [texto]
    # El prefijo "(12/12)\n" también cuenta para el tope. 99 partes cubre cualquier aviso real.
    reserva = largo("(99/99)\n")
    util = max(tope - reserva, 1)
    trozos, resto = [], texto
    while resto:
        if largo(resto) <= util:
            trozos.append(resto)
            break
        corte = util
        ventana = resto[:corte]
        salto, espacio = ventana.rfind("\n"), ventana.rfind(" ")
        if salto >= util // 2:
            corte = salto + 1
        elif espacio >= util // 2:
            corte = espacio + 1
        corte = _avance_seguro(resto, corte)
        trozos.append(resto[:corte])
        resto = resto[corte:]
    total = len(trozos)
    partes = [f"({n}/{total})\n{trozo}" for n, trozo in enumerate(trozos, 1)]
    if any(largo(parte) > tope or not parte.strip() for parte in partes):
        # Reserva insuficiente: se parte otra vez sin preferir espacios, siempre bajo el tope.
        return _partir_estricto(texto, tope)
    return partes


def _partir_estricto(texto, tope):
    reserva = largo("(99/99)\n")
    util = max(tope - reserva, 1)
    trozos, resto = [], texto
    while resto:
        if largo(resto) <= util:
            trozos.append(resto)
            break
        corte = _avance_seguro(resto, util)
        trozos.append(resto[:corte])
        resto = resto[corte:]
    total = len(trozos)
    return [f"({n}/{total})\n{trozo}" for n, trozo in enumerate(trozos, 1)]


def componer(equipos, dominios, alertas, sin_evaluar=0, fallo="", diario=False):
    """Arma el aviso con el detalle completo. El resumen diario nombra la espera y el fallo vigente."""
    ahora = dt.datetime.now().strftime("%d/%m %H:%M")
    lineas = [f"Vigilante de red, {ahora}.",
              f"Equipos conectados: {equipos}. Dominios nuevos: {dominios}."]
    if alertas:
        lineas.append("")
        lineas.extend(para_telegram(alerta) for alerta in alertas)
    elif diario:
        lineas.append("Sin alertas nuevas.")
    if diario and sin_evaluar:
        siguen = "dominio sigue" if sin_evaluar == 1 else "dominios siguen"
        lineas.append(f"{sin_evaluar} {siguen} sin evaluar por la IA.")
    if fallo and (diario or not alertas):
        lineas.append(f"Revisión incompleta: {fallo}.")
    return ocultar_token("\n".join(lineas))


def _cuerpo_error(error):
    try:
        datos = json.load(error)
    except (ValueError, OSError, TypeError):
        return {}, ""
    if not isinstance(datos, dict):
        return {}, ""
    return datos, str(datos.get("description") or "")


def _permanente(codigo, descripcion):
    texto = (descripcion or "").lower()
    if codigo in (401, 403):
        return True
    marcas = ("unauthorized", "chat not found", "bot was blocked", "bot was kicked",
              "peer_id_invalid", "user is deactivated", "bot can't initiate",
              "have no rights", "chat_id is empty", "group chat was deactivated")
    return any(marca in texto for marca in marcas)


def _motivo(codigo, descripcion):
    texto = (descripcion or "").lower()
    if codigo == 401 or "unauthorized" in texto:
        return "el token no es válido"
    if "blocked" in texto:
        return "el bot está bloqueado en ese chat"
    if "kicked" in texto:
        return "el bot fue expulsado del chat"
    if "chat not found" in texto or "peer_id_invalid" in texto:
        return "el chat no existe o el bot no puede verlo"
    if codigo == 403:
        return "Telegram rechazó el envío: el bot no puede escribir en ese chat"
    if codigo == 429:
        return "Telegram pidió esperar antes de reenviar"
    if descripcion:
        return f"Telegram rechazó el envío ({descripcion})"
    return f"Telegram rechazó el envío (HTTP {codigo})"


def pedir(metodo, datos=None, token=None, timeout=30):
    """Llama a la Bot API. Devuelve (ok, resultado, problema, permanente, retry_after).

    Nunca incluye el token ni la URL en `problema`.
    """
    token = token if token is not None else os.environ.get("TELEGRAM_TOKEN", "")
    if not token:
        return False, None, "falta el token de Telegram", True, 0
    url = f"{configuracion.TELEGRAM_API}/bot{token}/{metodo}"
    cuerpo = json.dumps(datos or {}).encode()
    pedido = urllib.request.Request(url, cuerpo, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(pedido, timeout=timeout) as respuesta:
            leido = json.load(respuesta)
    except urllib.error.HTTPError as error:
        detalle, descripcion = _cuerpo_error(error)
        codigo = detalle.get("error_code") or error.code
        parametros = detalle.get("parameters") if isinstance(detalle.get("parameters"), dict) else {}
        espera = parametros.get("retry_after") or 0
        try:
            espera = int(espera)
        except (TypeError, ValueError):
            espera = 0
        problema = ocultar_token(_motivo(codigo, descripcion), token)
        return False, None, problema, _permanente(codigo, descripcion), max(espera, 0)
    except OSError as error:
        return False, None, ocultar_token(f"no pude conectar con Telegram ({error})", token), False, 0
    except (ValueError, TypeError):
        return False, None, "Telegram devolvió una respuesta que no pude leer", False, 0
    if not isinstance(leido, dict) or not leido.get("ok"):
        descripcion = ""
        codigo = 0
        espera = 0
        if isinstance(leido, dict):
            descripcion = str(leido.get("description") or "")
            codigo = leido.get("error_code") or 0
            parametros = leido.get("parameters") if isinstance(leido.get("parameters"), dict) else {}
            try:
                espera = int(parametros.get("retry_after") or 0)
            except (TypeError, ValueError):
                espera = 0
        problema = ocultar_token(_motivo(codigo, descripcion), token)
        return False, None, problema, _permanente(codigo, descripcion), max(espera, 0)
    return True, leido.get("result"), "", False, 0


def enviar_parte(texto, token=None, chat_id=None):
    """Envía un mensaje ya partido. Texto plano, sin vista previa de enlaces."""
    chat_id = chat_id if chat_id is not None else os.environ.get("TELEGRAM_CHAT_ID", "")
    ok, _, problema, permanente, espera = pedir(
        "sendMessage",
        {"chat_id": chat_id, "text": texto, "link_preview_options": {"is_disabled": True}},
        token=token)
    return ok, problema, permanente, espera


def validar_token(token):
    """Comprueba el token con getMe. Devuelve (ok, usuario, problema)."""
    if not TOKEN_TELEGRAM.match(token or ""):
        return False, "", "Eso no parece un token de BotFather: números, dos puntos y un texto largo, sin espacios."
    ok, resultado, problema, _, _ = pedir("getMe", {}, token=token)
    if not ok:
        return False, "", problema
    usuario = ""
    if isinstance(resultado, dict):
        usuario = str(resultado.get("username") or "")
    if not usuario:
        return False, "", "Telegram aceptó el token, pero no devolvió el usuario del bot."
    return True, usuario, ""


def _texto_mensaje(actualizacion):
    mensaje = actualizacion.get("message") or actualizacion.get("edited_message") or {}
    if not isinstance(mensaje, dict):
        return "", {}
    return str(mensaje.get("text") or "").strip(), mensaje.get("chat") or {}


def _nombre_chat(chat):
    if not isinstance(chat, dict):
        return "chat sin nombre"
    partes = [chat.get("title"), chat.get("first_name"), chat.get("last_name"),
              f"@{chat['username']}" if chat.get("username") else ""]
    nombre = " ".join(str(p) for p in partes if p)
    return nombre or "chat sin nombre"


def preparar_lectura(token=None):
    """Comprueba que se pueda leer el chat y descarta mensajes anteriores al código.

    Devuelve (ok, offset, problema).
    """
    token = token if token is not None else os.environ.get("TELEGRAM_TOKEN", "")
    ok, info, problema, _, _ = pedir("getWebhookInfo", {}, token=token)
    if not ok:
        return False, None, problema
    if isinstance(info, dict) and info.get("url"):
        return False, None, ("este bot tiene un webhook activo y no puedo leer los mensajes. "
                             "Usa un bot nuevo o quita el webhook.")
    offset = None
    for _ in range(20):
        datos = {"timeout": 0, "allowed_updates": ["message"]}
        if offset is not None:
            datos["offset"] = offset
        ok, resultado, problema, _, _ = pedir("getUpdates", datos, token=token)
        if not ok:
            return False, None, problema
        if not isinstance(resultado, list) or not resultado:
            return True, offset, ""
        for actualizacion in resultado:
            uid = actualizacion.get("update_id") if isinstance(actualizacion, dict) else None
            if isinstance(uid, int):
                offset = uid + 1 if offset is None else max(offset, uid + 1)
    return True, offset, ""


def buscar_chat(codigo, token=None, intentos=INTENTOS_CHAT, pausa=ESPERA_CHAT, offset=None):
    """Busca el chat que envió exactamente `codigo`. Ignora cualquier otro mensaje.

    Devuelve (chat_id, nombre, problema). No vincula al primero que haya escrito.
    """
    token = token if token is not None else os.environ.get("TELEGRAM_TOKEN", "")
    if offset is None:
        listo, offset, problema = preparar_lectura(token)
        if not listo:
            return "", "", problema
    hallados = {}
    for intento in range(max(intentos, 1)):
        datos = {"timeout": 0, "allowed_updates": ["message"]}
        if offset is not None:
            datos["offset"] = offset
        ok, resultado, problema, _, espera = pedir("getUpdates", datos, token=token, timeout=30)
        if not ok:
            if espera and espera <= ESPERA_429_MAX:
                time.sleep(espera)
                continue
            return "", "", problema
        if not isinstance(resultado, list):
            return "", "", "Telegram devolvió una lista de mensajes que no pude leer"
        for actualizacion in resultado:
            if not isinstance(actualizacion, dict):
                continue
            uid = actualizacion.get("update_id")
            if isinstance(uid, int):
                offset = uid + 1 if offset is None else max(offset, uid + 1)
            texto, chat = _texto_mensaje(actualizacion)
            if texto != codigo:
                continue
            chat_id = chat.get("id")
            if chat_id is None:
                continue
            hallados[str(chat_id)] = _nombre_chat(chat)
        if len(hallados) == 1:
            chat_id, nombre = next(iter(hallados.items()))
            return chat_id, nombre, ""
        if len(hallados) > 1:
            return "", "", ("más de un chat envió el mismo código. No vinculé ninguno. "
                            "Vuelve a ejecutar --configurar-telegram.")
        if intento + 1 < intentos and pausa:
            time.sleep(pausa)
    return "", "", ("no vi el código en ningún chat. Ábrele el bot, envía exactamente el código "
                    "y vuelve a ejecutar --configurar-telegram.")


def cola_vacia(ahora=None):
    ahora = ahora or dt.datetime.now()
    return {"dominios": 0, "alertas": [], "resumen": ahora.isoformat(), "fallo": "", "en_curso": None}


def encolar(datos, alertas, dominios):
    """Deja las alertas en la cola de Telegram, con el detalle completo."""
    ahora = dt.datetime.now()
    previo = datos.get("telegram") if isinstance(datos.get("telegram"), dict) else cola_vacia(ahora)
    datos["telegram"] = {
        "dominios": previo.get("dominios", 0) + dominios,
        "alertas": list(previo.get("alertas") or []) + [para_telegram(alerta) for alerta in alertas],
        "resumen": previo.get("resumen", ahora.isoformat()),
        "fallo": previo.get("fallo", ""),
        "en_curso": previo.get("en_curso"),
    }


def _guardar_cola(datos):
    try:
        estado.guardar(datos)
    except OSError:
        pass


def _enviar_con_espera(texto):
    ok, problema, permanente, espera = enviar_parte(texto)
    if ok:
        return True, "", False
    if espera and not permanente:
        if espera <= ESPERA_429_MAX:
            time.sleep(espera)
            ok, problema, permanente, espera = enviar_parte(texto)
            if ok:
                return True, "", False
        problema = f"{problema}. Hay que esperar {espera} s" if espera else problema
    return False, problema, permanente


def enviar_cola(datos, equipos):
    """Envía la cola de Telegram. Un fallo temporal se reintenta. Uno permanente no atasca el resto."""
    ahora = dt.datetime.now()
    previo = datos.get("telegram") if isinstance(datos.get("telegram"), dict) else cola_vacia(ahora)
    dominios = previo.get("dominios", 0)
    pendientes = list(previo.get("alertas") or [])
    resumen = previo.get("resumen", ahora.isoformat())
    en_curso = previo.get("en_curso") if isinstance(previo.get("en_curso"), dict) else None
    fallo = datos.get("fallo", "")
    problema, saltados, enviados = "", [], 0

    def persistir():
        datos["telegram"] = {"dominios": dominios, "alertas": pendientes, "resumen": resumen,
                             "fallo": problema, "en_curso": en_curso}
        _guardar_cola(datos)

    while enviados < MAX_ENVIOS:
        if not en_curso:
            diario = avisos.toca_resumen(resumen, ahora)
            if not pendientes and not diario:
                break
            espera_ia = len(datos.get("pendientes", [])) if diario else 0
            grupo = list(pendientes)
            texto = componer(equipos, dominios, grupo, espera_ia, fallo if diario or not grupo else "", diario)
            partes = partir(texto)
            if not partes:
                break
            en_curso = {"partes": partes, "siguiente": 0, "diario": diario, "alertas": len(grupo)}
            persistir()
        partes = list(en_curso.get("partes") or [])
        siguiente = int(en_curso.get("siguiente") or 0)
        if siguiente >= len(partes):
            if en_curso.get("diario"):
                resumen = ahora.isoformat()
            pendientes = pendientes[int(en_curso.get("alertas") or 0):]
            dominios = 0
            en_curso = None
            problema = ""
            persistir()
            continue
        ok, problema_envio, permanente = _enviar_con_espera(partes[siguiente])
        enviados += 1
        if ok:
            en_curso["siguiente"] = siguiente + 1
            problema = ""
            persistir()
            continue
        if permanente:
            print(f"Telegram rechazó este aviso de forma permanente: {problema_envio}. "
                  "No lo reintento y sigo con los siguientes.")
            saltados.append(problema_envio)
            if en_curso.get("diario"):
                resumen = ahora.isoformat()
            pendientes = pendientes[int(en_curso.get("alertas") or 0):]
            dominios = 0
            en_curso = None
            problema = ""
            persistir()
            continue
        print(f"No salió el aviso por Telegram: {problema_envio}.")
        problema = problema_envio
        persistir()
        break

    if saltados and not problema:
        problema = f"Telegram rechazó de forma permanente {len(saltados)} aviso(s)"
        print(problema + ". El detalle quedó arriba; no se descartó en silencio.")
    datos["telegram"] = {"dominios": dominios, "alertas": pendientes, "resumen": resumen,
                         "fallo": problema, "en_curso": en_curso}
    return problema if problema != previo.get("fallo", "") else ""


def avisar_por_telegram(datos, equipos, dominios, alertas):
    encolar(datos, alertas, dominios)
    return enviar_cola(datos, equipos)


def vaciar_cola():
    """Borra las alertas que esperaban salir por Telegram. Devuelve cuántas había."""
    if not rutas.ESTADO.exists():
        return 0
    with estado.con_bloqueo():
        datos = estado.cargar()
        cola = datos.get("telegram")
        if not isinstance(cola, dict):
            return 0
        pendientes = list(cola.get("alertas") or [])
        en_curso = cola.get("en_curso") if isinstance(cola.get("en_curso"), dict) else None
        extra = 1 if en_curso else 0
        datos["telegram"] = cola_vacia()
        estado.guardar(datos)
        return len(pendientes) + extra


def quitar():
    import configuracion as credenciales
    credenciales.guardar_secretos({nombre: valor for nombre, valor in credenciales.secretos_para_guardar().items()
                                   if nombre not in configuracion.TELEGRAM})
    try:
        pendientes = vaciar_cola()
    except (OSError, ValueError, SystemExit) as error:
        print(f"Quité las credenciales, pero no pude vaciar la cola de Telegram ({ocultar_token(error)}).")
        pendientes = None
    print("Avisos por Telegram apagados y datos borrados de esta PC.")
    if pendientes:
        print(f"También borré {pendientes} aviso(s) que esperaban salir por Telegram.")


def codigo_vinculo():
    """Código corto que el usuario envía al bot para confirmar el chat."""
    return secrets.token_hex(3).upper()
