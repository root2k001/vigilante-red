# Vigilante de red

[![CI](https://github.com/root2k001/vigilante-red/actions/workflows/ci.yml/badge.svg)](https://github.com/root2k001/vigilante-red/actions/workflows/ci.yml)

Un monitor para la red de casa. Avisa cuando se conecta un equipo nuevo y le pide a un modelo de IA que revise los dominios que la PC visita por primera vez.

El programa corre en la PC, no es un servicio en la nube. El núcleo no necesita dependencias externas: solo Python 3.11 o superior. A la IA solo van nombres de dominio. Si una revisión no pudo leer, lo dice; no finge que no hay alertas. Las credenciales las cifra Windows. El historial queda en SQLite, en la misma PC, y un asistente puede leerlo por MCP sin poder cambiarlo.

`vigilante.py` es la entrada; el resto está en módulos de la misma carpeta. Los datos siguen junto a `vigilante.py`.

Para verlo sin AdGuard Home, sin claves y también en Linux:

```
python vigilante.py --demo
```

Esa salida usa datos de ejemplo. No hace ping, no lee tu red y no toca el historial real.

## El problema

Quería saber qué equipos se conectan a mi red, a qué dominios va mi PC y enterarme si algo se ve raro. El router de mi proveedor muestra la lista de equipos, pero no avisa de los nuevos ni me deja cambiar el DNS para toda la casa.

La revisión de verdad pide Windows, AdGuard Home y, si se usa la IA, una clave de la API. El demo de arriba no pide nada de eso.

## Decisiones técnicas

- **Privacidad:** a la IA solo van nombres de dominio. No van direcciones IP ni MAC, ni la hora de cada visita. Tampoco van nombres internos de la red, como `.internal`, `.home`, `.corp` o `.home.arpa`. Un nombre raro o con guion bajo sí se envía: esa rareza es la señal que se busca.
- **Credenciales:** Windows las cifra para mi usuario (DPAPI). No están en el código ni quedan a la vista en un archivo.
- **La IA no decide sola:** su respuesta tiene un formato fijo, y el script descarta cualquier dominio que ella mencione y que no se le haya enviado.
- **Un fallo no parece una buena noticia:** si algo no se pudo revisar, dice «REVISIÓN INCOMPLETA» y el motivo. El resumen diario de WhatsApp y el de Telegram también nombran el fallo vigente, para no decir «sin alertas» mientras AdGuard Home rechaza la contraseña. La primera versión decía «Sin alertas» aunque no hubiera podido leer, y lo corregí.
- **Gasto controlado:** cada dominio se revisa una sola vez, y la clave de la API es exclusiva del script, con permisos mínimos. Si la IA entrega una respuesta incompleta o rechazada, el lote se parte; no se queda atascado ni se paga lo mismo cada hora sin avanzar.
- **Una sola escritura a la vez:** dos ejecuciones no pisan `estado.json`. El bloqueo lo suelta el sistema si el proceso muere. La segunda sale con un mensaje claro.
- **Si se corta a mitad:** las alertas quedan en cola antes de avisar. No se pierden. Si el corte ocurre después de que Meta aceptó el mensaje y antes del segundo guardado, ese WhatsApp puede repetirse. En Telegram cada parte aceptada se anota al momento: el reintento no repite lo ya entregado.
- **Dos canales de aviso, cada uno por su lado:** WhatsApp y Telegram se pueden usar solos o juntos. Cada uno tiene su cola. Un fallo en uno no impide, no retrasa y no duplica el otro.
- **Cero dependencias en el núcleo:** pings, ARP, SQLite, el cifrado de Windows y las peticiones HTTP salen de la biblioteca estándar.

## Cómo funciona

![Esquema: la PC busca equipos en la red, lee los dominios de AdGuard Home, consulta los nuevos con la IA y avisa en Windows, por WhatsApp y por Telegram, y guarda un historial que un asistente puede leer por MCP](docs/esquema.svg)

1. Hace ping a toda la red y lee la tabla ARP para saber qué equipos responden. Los compara con los que ya conoce.
2. Lee el registro de AdGuard Home y separa los dominios que nunca había visto.
3. Manda esos nombres a la IA, que devuelve los que parecen riesgosos y por qué.
4. Si hay un equipo nuevo o un dominio sospechoso, avisa en Windows y, si lo activas, por WhatsApp, por Telegram o por los dos. Cada revisión queda en un historial local.

![Salida real de python vigilante.py --demo. Datos de ejemplo: IP 192.0.2.0/24, MAC de documentación y dominios .example. No es la red del autor.](docs/demo.png)

## Probar el demo en un minuto

Hace falta Python 3.11 o superior. No hace falta AdGuard Home, ni claves, ni Windows.

```
git clone https://github.com/root2k001/vigilante-red.git
cd vigilante-red
python vigilante.py --demo
```

El demo enseña dos revisiones de ejemplo, el aviso de un equipo nuevo y el de un dominio sospechoso, y el historial que dejarían. Las IP son de `192.0.2.0/24`, las MAC son de documentación y los dominios terminan en `.example`.

## Requisitos

Para el demo: Python 3.11 o posterior. Lo probé con 3.15 en la revisión real.

Para vigilar de verdad: Windows, el mismo Python y [AdGuard Home](https://github.com/AdguardTeam/AdGuardHome) como DNS de la PC. La revisión con IA necesita además una clave de la API de OpenAI.

**Antes de descargarlo para usarlo en tu red, revisa el DNS.** Para vigilar una sola PC basta con cambiar el DNS en esa PC. Para ver los dominios de toda la casa necesitas poder cambiar el DNS en tu router, y muchos proveedores de internet bloquean esa opción. Si es tu caso, pídeles que la habiliten o mira las alternativas en [docs/dns.md](docs/dns.md).

## Instalación

Clona el repositorio y entra en la carpeta:

```
git clone https://github.com/root2k001/vigilante-red.git
cd vigilante-red
```

Si tu red no es `192.168.18.0/24` o el panel de AdGuard Home no está en el puerto 3001, indícalo con `setx`. `setx` guarda el valor para las ventanas nuevas: cierra esta terminal y abre otra, en `cmd` o en PowerShell. `VIGILANTE_RED` tiene que ser una red IPv4 de como máximo una `/22`. También vale la IP de un equipo con su máscara, como `192.168.1.10/24`: el script usa esa red. IPv6 y un rango más grande se rechazan con un mensaje claro. Si `ADGUARD_URL` no es una URL válida, también lo dice. HTTP hacia otro equipo de la red avisa que las credenciales viajan sin cifrar, y sigue adelante porque en la LAN es un uso válido.

```
setx VIGILANTE_RED "192.168.1.0/24"
setx ADGUARD_URL "http://127.0.0.1:3000"
```

Después, en la terminal nueva, guarda las credenciales cifradas:

```
python vigilante.py --configurar
```

## Uso

Primera lectura, sin usar la API:

```
python vigilante.py --sin-ia
```

Poner nombre a un equipo, o sacarlo del inventario:

```
python vigilante.py --nombrar 1 "Router"
python vigilante.py --retirar 1
```

Revisión con IA, y la misma revisión cada hora con la sesión abierta:

```
python vigilante.py
python vigilante.py --programar
```

`--retirar` usa el mismo bloqueo que la revisión. El número del equipo no se reutiliza, tampoco si retiras el último. Si ese equipo vuelve a conectarse, avisa como nuevo.

`--sin-ia` se puede usar con `--entrar`. Las opciones que se contradicen, como `--configurar` con `--historial` o `--repasar` con `--sin-ia`, terminan con un mensaje claro. `--demo` tampoco se combina con otras opciones.

Una revisión completa termina con código 0. Si queda incompleta, o hay un error, el código es distinto de 0. Si las opciones no se pueden usar juntas, el código es 2.

La primera lectura guarda los dominios como conocidos sin revisarlos. Con `--repasar`, la IA los revisa también.

Los avisos por WhatsApp son opcionales y vienen apagados. Usan la API oficial de Meta: escriben cuando hay alertas y mandan un resumen al día, que también dice cuántos dominios siguen sin evaluar y si hay un fallo vigente. Cada alerta trae su detalle: la IP local del equipo nuevo, o el dominio sospechoso y el motivo. Ese texto pasa por Meta, pero nunca lleva una MAC. Ya envié un mensaje de prueba con el script y llegó a mi WhatsApp. Cómo configurarlos está en [docs/whatsapp.md](docs/whatsapp.md).

Los avisos por Telegram también son opcionales y vienen apagados. Usan la Bot API oficial. Mandan el detalle completo de cada alerta, sin el recorte de WhatsApp, y también el resumen diario y los fallos de la revisión automática. Nunca llevan una MAC. Los chats con bots no tienen cifrado de extremo a extremo. Cómo crear el bot, vincularlo, probarlo y quitarlo está en [docs/telegram.md](docs/telegram.md).

### Telegram, en corto

1. En Telegram, abre **@BotFather**, envía `/newbot`, elige un nombre y un usuario que termine en `bot`, y copia el token. No lo pegues en ningún chat.
2. Abre el chat de tu bot y pulsa Iniciar.
3. En la PC:

```
python vigilante.py --configurar-telegram
```

Pide el token sin mostrarlo, comprueba que Telegram lo acepta y te da un código. Envía ese código al bot, vuelve a la PC y confirma el chat que aparece. Así no se vincula otra persona que haya escrito al bot.

```
python vigilante.py --probar-telegram
python vigilante.py --quitar-telegram
```

`--quitar-telegram` borra el token, el chat y la cola de ese canal. WhatsApp no se toca. Si el token se filtra, genera uno nuevo en BotFather con `/token` y vuelve a configurar. También valen `TELEGRAM_TOKEN` y `TELEGRAM_CHAT_ID`; si están definidas, ganan sobre `secretos.dat`.

Si la tarea programada (`--solo`) se encuentra un error que el script no esperaba, avisa una vez, deja el detalle en `ultima-revision.txt` y termina con un código distinto de 0. El mismo aviso no se repite cada hora. Ningún aviso lleva secretos ni una MAC completa.

También avisa si en dos revisiones seguidas no responde ningún equipo, o si AdGuard Home lleva tres horas sin registrar consultas nuevas. Dos revisiones seguidas sin dominios nuevos no disparan esa alarma.

Las credenciales de `secretos.dat` y las variables de entorno siguen la misma regla en la configuración, en las pruebas y en la revisión: gana la variable de entorno. Eso vale también para `TELEGRAM_TOKEN` y `TELEGRAM_CHAT_ID`. Si `secretos.dat` existe y no se puede descifrar, el script no lo pisa.

Con `--repasar`, la IA vuelve a mirar los dominios ya conocidos. Esa cola no se copia a `pendientes`, así que el asistente por MCP no ve la lista completa. Si repites `--repasar` mientras el anterior sigue, no se reinicia el gasto.

El historial se guarda en `historial.db`, una base de datos SQLite en tu PC. Para ver las alertas pasadas o buscar entre ellas:

```
python vigilante.py --historial
python vigilante.py --historial banco
```

También puedes preguntarle a Claude u otro asistente compatible con MCP. `vigilante_mcp.py` le deja leer el historial, sin poder cambiarlo. Cómo conectarlo está en [docs/mcp.md](docs/mcp.md). `--demo` no crea ese historial.

### Si la IA se queda sin créditos

El vigilante sigue buscando equipos nuevos, guardando cada revisión y avisando. Lo que se detiene es la evaluación de los dominios nuevos, que quedan en `historial.db` como «sin evaluar».

- **Cómo te enteras:** avisa cuando empieza y, en el resumen diario de WhatsApp, dice cuántos siguen en espera. También lo muestra `--historial`.
- **Mientras tanto:** un asistente conectado por MCP puede leer esa lista y evaluarla. AdGuard Home sigue bloqueando lo que esté en sus filtros.
- **Para recuperarlo:** agrega créditos en la [página de facturación de OpenAI](https://platform.openai.com/settings/organization/billing), o sube el límite de gasto si el aviso habla de un límite. La IA revisa sola lo atrasado, hasta 150 dominios por hora.

## Estructura

| Archivo | Qué contiene |
|---|---|
| `vigilante.py` | Entrada. Arranca la línea de comandos |
| `cli.py` | Opciones, revisión, `--nombrar`, `--retirar` y la tarea programada |
| `demo.py` | `--demo`: datos de ejemplo, sin red ni archivos reales |
| `rutas.py` | Carpeta del programa y rutas de los datos |
| `configuracion.py` | Variables, secretos cifrados y `--configurar` |
| `red.py` | Pings, tabla ARP y `VIGILANTE_RED` |
| `adguard.py` | URL, lectura del registro DNS y nombres internos |
| `ia.py` | Consulta a Luna, lotes y `--repasar` |
| `avisos.py` | `alertas.txt`, globo de Windows y WhatsApp |
| `telegram.py` | Bot API, cola propia, partes de 4096 y vínculo del chat |
| `estado.py` | Bloqueo, `estado.json` e historial |
| `vigilante_mcp.py` | Servidor MCP de solo lectura, opcional |

Los módulos quedan junto a `vigilante.py`. Así, al ejecutar el archivo por su ruta, Python los encuentra aunque el directorio de trabajo sea otro. Los datos siguen en esa misma carpeta.

## Pruebas

Las pruebas automáticas usan datos inventados y no tocan la red. El núcleo (`vigilante.py` y sus módulos) no necesita paquetes extra. Las del demo comprueban que, aunque existan `estado.json`, el historial y credenciales, `--demo` no los lee ni los escribe y no abre la red.

Para correr las del núcleo:

```
python -m unittest test_vigilante.py
```

Para correr también las del servidor MCP:

```
python -m pip install -r requirements-dev.txt
python -m unittest
```

El CI prueba Python 3.11 y 3.12 en Ubuntu y en Windows, incluida una prueba real del bloqueo entre dos procesos.

## Resultado

| Prueba en mi red | Resultado |
|---|---|
| Equipos | Detectó dos que no habían respondido antes. Los comparé con la lista del router y ya estaban registrados ahí |
| Dominios | La IA revisó 148 y no señaló ninguno |
| Ejecución automática | La primera terminó completa, sin alertas |

El proceso completo, con los problemas que aparecieron, está en [docs/proceso.md](docs/proceso.md).

## Límites

- Solo ve los dominios de la PC que usa AdGuard Home, no los del resto de la casa. Cómo cubrirla está en [docs/dns.md](docs/dns.md).
- Solo vigila mientras la PC está encendida y con la sesión abierta.
- Lee hasta 20 000 consultas DNS por revisión. Si hay más, las más antiguas quedan sin leer y todavía no avisa.
- Una VPN, un navegador con DNS seguro propio o el DNS por IPv6 pueden saltarse el registro. Si AdGuard Home deja de registrar consultas durante tres horas, el vigilante avisa.
- Un equipo que no responda en ese momento no aparece. Un celular que cambie su MAC sale como nuevo.
- La IA ve solo el nombre del dominio, así que puede equivocarse. Que no señale nada no garantiza que todo esté bien.
- Otro programa que corra con el mismo usuario de Windows podría descifrar las credenciales.
- Que Meta acepte un WhatsApp no garantiza que llegue al teléfono. Los fallos de entrega posteriores no vuelven al script.
- Un aviso que Meta rechaza de forma permanente no bloquea los siguientes. Un fallo temporal sí se reintenta. `--quitar-whatsapp` borra también la cola de alertas pendientes.
- Si el proceso se corta después de enviar un WhatsApp y antes de guardar, ese mensaje puede salir otra vez. Las alertas no se pierden.
- Telegram recibe el detalle de las alertas en texto plano. Un chat con un bot no es un chat secreto: no hay cifrado de extremo a extremo.
- Un rechazo permanente de Telegram, como un token inválido, un chat inexistente o el bot bloqueado, se informa y no atasca el resto de la cola. `--quitar-telegram` borra también esa cola.
- `--demo` no sustituye una revisión: no mira tu red y no deja historial.

## Qué aprendí

- Dos servicios pueden compartir el puerto 53 si uno escucha solo en `127.0.0.1`. Así AdGuard Home convive con el servicio que da red a WSL.
- Wireshark en una PC solo ve el tráfico de esa PC. Para ver qué dominios se visitan, un DNS propio es más práctico.
- Muchos celulares usan una MAC inventada en cada red wifi, y eso complica reconocerlos.

## Privacidad de este repositorio

`estado.json` guarda las MAC y los dominios visitados. El archivo `.gitignore` evita subirlo, igual que las credenciales, las alertas y el historial. Las capturas del demo solo muestran datos de ejemplo.

Hecho con ayuda de Claude. Definí el objetivo, instalé y configuré todo en mi red y lo probé.

## Licencia

Código abierto con licencia [MIT](LICENSE).
