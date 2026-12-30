# Avisos por WhatsApp

Son opcionales. El script escribe cuando hay alertas, con el detalle de cada una, y manda un resumen al día, desde las 20:00. Si la PC está apagada a esa hora, el resumen sale en la primera revisión posterior. Si la IA no pudo revisar algún dominio, el resumen dice cuántos siguen sin evaluar. Si hay un fallo vigente, por ejemplo AdGuard Home rechazando la contraseña, el resumen lo nombra y no dice solo «sin alertas nuevas». La plantilla sigue teniendo las mismas 4 variables.

> Probado con el número de prueba de Meta: el primer mensaje de `--probar-whatsapp` llegó, y puede tardar un minuto o más. El detalle de las alertas está probado con un servidor simulado; falta verlo con una alerta real.

## Qué recibe Meta

Tu número, la fecha de la revisión, cuántos equipos respondieron, cuántos dominios nuevos hubo, cuántos siguen sin evaluar y el texto de cada alerta:

- **Equipo nuevo:** su número en el script y su IP dentro de la red, para que puedas buscarlo en el router.
- **Dominio sospechoso:** el dominio, el riesgo, cuántas consultas hubo y el motivo que dio la IA.
- **Revisión incompleta:** qué falló.

No recibe ninguna MAC ni la lista de dominios normales. La primera versión mandaba solo cantidades, pero obligaba a ir a la PC para saber qué había pasado.

Los dominios sospechosos llegan escritos así: `malo[.]com`. Los corchetes evitan que WhatsApp los convierta en un enlace que alguien pueda tocar por error.

Las alertas de una revisión van juntas, separadas por `|`. Si no caben en un mensaje, salen en varios, hasta cinco por revisión. Lo que falte sale en la siguiente.

## La plantilla

| Campo | Valor |
|---|---|
| Nombre | `aviso_vigilante_red` |
| Categoría | Utilidad |
| Idioma | Español, sin país (`es`) |
| Encabezado, pie y botones | Ninguno |

Cuerpo:

```
Aviso del servicio Vigilante de red que activaste. Tu revisión programada del {{1}} terminó. Equipos conectados: {{2}}. Dominios nuevos: {{3}}. Resultado: {{4}}. Puedes ver el detalle en alertas.txt en tu PC.
```

| Variable | Contenido | Ejemplo |
|---|---|---|
| `{{1}}` | Fecha y hora | `24/12 20:00` |
| `{{2}}` | Equipos que respondieron | `6` |
| `{{3}}` | Dominios nuevos | `35` |
| `{{4}}` | Alertas, o «sin alertas nuevas». En el resumen diario, también los dominios sin evaluar y el fallo vigente, si lo hay | `Dominio con riesgo alto: banc0[.]xyz (consultas: 3). Imita a un banco` |

El script envía siempre esas cuatro variables, en ese orden. Meta no acepta saltos de línea dentro de una variable, y el cuerpo admite 1024 caracteres. Por eso cada alerta va en una sola línea y el script limita su largo.

## Pasos

1. Crea una app en [Meta for Developers](https://developers.facebook.com/apps) con el caso de uso de WhatsApp.
2. Agrega tu número como destinatario del número de prueba y envía el mensaje de muestra.
3. Crea la plantilla y envíala a revisión.
4. En la configuración del negocio, crea un usuario del sistema y dale acceso total a tres cosas:
   - la app
   - la cuenta de WhatsApp
   - la **cuenta de mensajería** del mismo número, que Meta trata por separado
5. Con ese usuario, genera un token solo con el permiso `whatsapp_business_messaging`. El de la página de pruebas es temporal.
6. Cuando la plantilla esté activa (también vale «calidad pendiente»), guarda los datos y prueba el envío:

```
python vigilante.py --configurar-whatsapp
python vigilante.py --probar-whatsapp
```

Pide el token, el identificador del número de teléfono (Phone Number ID, no el de la cuenta) y tu número con código de país. Windows los cifra para tu usuario. Para apagar los avisos y borrar esos datos:

```
python vigilante.py --quitar-whatsapp
```

## Si Meta rechaza el envío

El script muestra el motivo y la respuesta original de Meta. Que Meta acepte el envío no confirma que el mensaje haya llegado al teléfono: eso solo se ve en WhatsApp.

| Error | Qué revisar |
|---|---|
| 10 o 200 | El usuario del sistema necesita acceso a la cuenta de WhatsApp **y** a la de mensajería. El token necesita `whatsapp_business_messaging` |
| 190 | El token venció o no es válido |
| 131030 | Tu número no está en la lista de destinatarios del número de prueba |
| 132000 | La plantilla no tiene las cuatro variables |
| 132001 | La plantilla no existe en español sin país, o aún no está aprobada |
| 131042 | Meta pide un método de pago |
