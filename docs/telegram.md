# Avisos por Telegram

Son opcionales y vienen apagados. El script escribe cuando hay alertas, con el detalle completo de cada una, y manda un resumen al día, desde las 20:00. Si la PC está apagada a esa hora, el resumen sale en la primera revisión posterior. Si la IA no pudo revisar algún dominio, el resumen dice cuántos siguen sin evaluar. Si hay un fallo vigente, el resumen lo nombra.

Telegram no sustituye a WhatsApp. Puedes usar uno, el otro o los dos. Cada canal tiene su propia cola: un fallo, un bloqueo o un aviso pendiente en uno no impide ni retrasa el otro, y un aviso ya entregado no se reenvía por ese canal porque el otro haya fallado.

> El detalle, la cola y los reintentos están probados con un servidor simulado. Falta enviar un aviso real desde una PC con Windows.

## Qué recibe Telegram

La fecha de la revisión, cuántos equipos respondieron, cuántos dominios nuevos hubo, cuántos siguen sin evaluar y el texto completo de cada alerta:

- **Equipo nuevo:** su número en el script y su IP dentro de la red.
- **Dominio sospechoso:** el dominio, el riesgo, cuántas consultas hubo y el motivo que dio la IA. El dominio llega tal cual, sin el recorte ni los `[.]` de WhatsApp.
- **Revisión incompleta:** qué falló.

No recibe ninguna MAC ni la lista de dominios normales. El mensaje va en texto plano, sin formato Markdown ni HTML: un nombre de equipo o un dominio no puede convertirse en un enlace con estilo ni en una orden.

Si el texto pasa de 4096 caracteres, sale en varias partes numeradas, en orden. No se pierde contenido. El reintento no repite las partes que Telegram ya aceptó.

## Privacidad

Los chats con bots **no tienen cifrado de extremo a extremo**. Telegram los trata como chats en la nube: el mensaje viaja cifrado hasta sus servidores y el bot lo recibe por la Bot API. No uses este canal para nada que no quieras que pase por Telegram.

El token del bot es una contraseña. Quien lo tenga puede leer lo que le escriban al bot y enviar mensajes en su nombre. El script no lo muestra, no lo guarda en `alertas.txt`, ni en el historial, ni lo expone por MCP.

El bot **solo envía**. Aunque alguien le escriba, el vigilante no lee órdenes ni cambia nada. La única lectura de mensajes ocurre al vincular el chat, y solo acepta el código que te mostró la PC.

## Crear el bot con BotFather

1. Abre Telegram y busca **@BotFather**, la cuenta oficial con la marca de verificación.
2. Pulsa Iniciar o escribe `/start`.
3. Envía `/newbot`.
4. BotFather pide un nombre visible, por ejemplo `Vigilante de red`. Ese nombre se puede cambiar después.
5. Después pide un usuario. Tiene que terminar en `bot`, por ejemplo `vigilante_casa_bot`. El usuario no se puede cambiar.
6. BotFather responde con el token. Es un texto con números, dos puntos y letras, parecido a `110201543:AAH...`. Cópialo y no lo pegues en un chat, ni en un correo, ni en el repositorio.
7. Abre el chat de tu bot nuevo, pulsa Iniciar y déjalo listo. Todavía no hace falta enviarle nada más.

Si el token se filtra, vuelve a @BotFather, entra en el bot y genera uno nuevo con `/token`. El anterior deja de valer. Luego ejecuta otra vez `--configurar-telegram` o actualiza `TELEGRAM_TOKEN`.

## Vincular y probar

En la PC, en la carpeta del programa:

```
python vigilante.py --configurar-telegram
```

El comando pide el token sin mostrarlo, comprueba con Telegram que es válido y te enseña un código. Abre el chat de tu bot, envía exactamente ese código y vuelve a la PC. El script busca el chat que mandó el código, te dice cuál es y pide confirmación. Así no se vincula un desconocido que haya escrito cualquier otra cosa.

Windows guarda el token y el identificador del chat cifrados para tu usuario, en `secretos.dat`. También valen las variables de entorno `TELEGRAM_TOKEN` y `TELEGRAM_CHAT_ID`. Si las dos están definidas, gana la variable de entorno.

Para enviar una prueba:

```
python vigilante.py --probar-telegram
```

Que Telegram acepte el envío significa que recibió el mensaje. Confírmalo en el chat del bot.

## Quitar Telegram

```
python vigilante.py --quitar-telegram
```

Borra el token y el chat de esta PC y vacía la cola de avisos pendientes. WhatsApp, si lo tenías, no se toca. Si más adelante vuelves a activar Telegram, no se envían avisos viejos.

## Si Telegram rechaza el envío

Un fallo temporal, como un corte de red o un límite de uso, deja el aviso en cola para la revisión siguiente. Si Telegram responde que hay que esperar (`retry_after`), el script respeta esa espera.

Un rechazo permanente se dice en claro y no atasca el resto de la cola:

| Situación | Qué hacer |
|---|---|
| Token inválido | Genera uno nuevo en @BotFather y vuelve a configurar |
| Chat inexistente | Vuelve a vincular: `--configurar-telegram` |
| Bot bloqueado | Desbloquea el bot en Telegram o vincula otro chat |
| `retry_after` | Espera; el aviso sigue en cola |

`--demo` no envía Telegram y no lee estas credenciales.
