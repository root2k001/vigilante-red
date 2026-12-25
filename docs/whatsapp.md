# Avisos por WhatsApp

Son opcionales. El script escribe cuando hay alertas y manda un resumen al día, desde las 20:00. Si la PC está apagada a esa hora, el resumen sale en la primera revisión posterior.

> Lo probé con un servidor simulado. La prueba real está pendiente de que Meta apruebe la plantilla.

## Qué recibe Meta

Tu número, la fecha de la revisión, cuántos equipos respondieron, cuántos dominios nuevos hubo y el tipo de alerta. No recibe nombres de equipos, IP, MAC ni dominios. El detalle queda en `alertas.txt`, en tu PC.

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
| `{{4}}` | Resultado | `1 equipo nuevo` |

El script envía siempre esas cuatro variables, en ese orden.

## Pasos

1. Crea una app en [Meta for Developers](https://developers.facebook.com/apps) con el caso de uso de WhatsApp.
2. Agrega tu número como destinatario del número de prueba y envía el mensaje de muestra.
3. Crea la plantilla y envíala a revisión.
4. Crea un usuario del sistema y genera un token solo con el permiso `whatsapp_business_messaging`. El de la página de pruebas es temporal.
5. Cuando la plantilla esté activa, guarda los datos y prueba el envío:

```
python vigilante.py --configurar-whatsapp
python vigilante.py --probar-whatsapp
```

Pide el token, el identificador del número de teléfono y tu número con código de país. Windows los cifra para tu usuario. Para apagar los avisos y borrar esos datos:

```
python vigilante.py --quitar-whatsapp
```
