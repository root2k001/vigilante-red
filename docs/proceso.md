# Cómo se hizo, paso a paso

El objetivo era saber qué equipos se conectan a mi red, a qué dominios va mi PC y recibir avisos si algo se ve raro.

## 1. Hacer el inventario

Entré al panel del router y revisé la lista de equipos conectados. La marca de cada uno se puede deducir de los primeros dígitos de su MAC. Algunos celulares salen dos veces porque usan una MAC inventada en cada red wifi.

## 2. Revisar el router

| Punto | Qué busqué |
|---|---|
| Contraseña del panel | Cambiarla por una propia |
| WPS | Desactivarlo, porque permite conectarse sin escribir la clave |
| Cifrado del wifi | WPA2 o WPA3 |
| DMZ, redirección de puertos y UPnP | Que no hubiera entradas abiertas desde internet |

El router no deja cambiar el DNS para toda la casa. Por eso empecé solo con mi PC.

## 3. Instalar AdGuard Home en la PC

AdGuard Home responde las consultas DNS y guarda un registro de los dominios.

- **Conflicto en el puerto 53.** Ya lo usaba el servicio de Windows que da red a WSL. No lo desactivé: AdGuard Home escucha solo en `127.0.0.1` y los dos conviven.
- **Conflicto en el puerto 3000.** Lo ocupaba otro programa, así que el panel quedó en el 3001.
- **Comprobación.** Antes de cambiar el DNS de Windows, hice una consulta con `nslookup` y confirmé que aparecía en el registro.
- **Cómo deshacerlo.** Anoté el DNS anterior para poder volver a él.

## 4. Vigilar con un script

`vigilante.py` recuerda los equipos y dominios conocidos y separa los nuevos. Lo probé por etapas:

1. **Sin IA.** La primera lectura guardó 91 dominios como conocidos. En la siguiente completa solo separó 16 nuevos.
2. **Un error útil.** Escribí mal una contraseña y el script dijo «Sin alertas», aunque no había podido leer los dominios. Ahora dice «REVISIÓN INCOMPLETA» y el motivo.
3. **Con IA.** Revisó 148 dominios y no señaló ninguno.
4. **Primeras alertas.** Avisó de dos equipos. Los comparé con la lista del router y ya estaban registrados ahí.
5. **Automático.** La primera ejecución de la tarea programada terminó completa.
6. **Una falsa alarma.** Después, la IA señaló un dominio con riesgo medio. Al investigarlo resultó ser el actualizador oficial de un programa. Por eso una alerta es un motivo para mirar, no una conclusión.

## 5. Controlar el gasto y los permisos

La clave de la API es exclusiva del script. Solo puede hacer peticiones a los modelos y tiene un límite de gasto mensual.

## 6. Activar los avisos por WhatsApp

Usé la API oficial de Meta con su número de prueba, y el mensaje de muestra llegó. Para avisar por iniciativa propia, el script necesita una plantilla aprobada.

- **Primera versión.** Meta advirtió que rechazaría la plantilla como «Utilidad».
- **Corrección.** La reescribí para dejar claro que es el aviso de un servicio que yo activé. Meta la aprobó.
- **Error 10, de permisos.** La primera prueba falló aunque el token tenía el permiso de envío. El número tiene dos cuentas, la de WhatsApp y la de mensajería, y el usuario del sistema solo tenía acceso a la primera. Al darle acceso a la segunda, el mensaje salió con el mismo token.

- **Mensajes útiles.** Al principio solo llegaban cantidades, y había que ir a la PC para ver qué había pasado. Ahora cada alerta trae el equipo o el dominio y el motivo, con la misma plantilla. A cambio, ese texto pasa por Meta.

La plantilla y los pasos están en [whatsapp.md](whatsapp.md).

## 7. Guardar un historial

`alertas.txt` sirve para leer lo último, pero no para buscar. Cada revisión y sus alertas quedan ahora en `historial.db`, con SQLite, que ya viene con Python y es un solo archivo. La primera vez, el script trae también las alertas anteriores.

## 8. Preguntarle al historial

Para no depender de comandos, hice un servidor MCP que deja a un asistente de IA consultar el historial.

- **Un solo servidor.** MCP es un estándar abierto, así que el mismo programa sirve para varios asistentes.
- **Solo lectura.** SQLite abre el archivo sin permiso de escritura. Una prueba intenta borrar las alertas y comprueba que la base lo rechaza.
- **Textos ajenos.** Un dominio lo elige quien lo registra, y podría contener una instrucción para la IA. El servidor avisa al asistente de que esos textos son datos.

Los pasos están en [mcp.md](mcp.md).

## 9. Prever que la IA se quede sin créditos

Sin créditos, el vigilante ya seguía buscando equipos y guardando cada revisión. Pero los dominios en espera quedaban en un archivo que el asistente no puede leer, y el resumen diario decía «sin alertas nuevas». Cambié tres cosas:

- **Historial.** Cada dominio que la IA no evaluó queda en SQLite como «sin evaluar», con la fecha en que entró en espera.
- **Resumen diario.** Dice cuántos siguen así, para que un silencio no parezca una buena noticia.
- **Asistente.** Puede pedir esa lista por MCP y evaluarla mientras tanto.

Al recargar, la IA revisa sola lo atrasado, hasta 150 dominios por hora. Está probado con servidores simulados: tres días sin créditos y después una recarga. Falta verlo con una falta de créditos real.

## Próximos pasos

- Identificar los equipos que faltan.
- Ver los dominios de más equipos. Las opciones están en [dns.md](dns.md).

Mejoras en estudio, en este orden:

1. **Detectar mejor.** Sumar las listas de amenazas de AdGuard Home, medir cuánto acierta la IA y avisar si quedan consultas sin leer.
2. **Cubrir toda la casa** con un equipo siempre encendido.

Telegram se sumó después como canal de avisos opcional, con cola propia y el detalle completo de cada alerta. WhatsApp sigue igual. Los pasos están en [telegram.md](telegram.md).
