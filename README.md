# Vigilante de red

Un monitor para la red de casa. Avisa cuando se conecta un equipo nuevo y le pide a un modelo de IA que revise los dominios que la PC visita por primera vez.

El vigilante es un solo archivo de Python, sin dependencias externas, y se ejecuta en Windows. Un segundo archivo, opcional, deja consultar el historial desde un asistente de IA.

## El problema

Quería saber qué equipos se conectan a mi red, a qué dominios va mi PC y enterarme si algo se ve raro. El router de mi proveedor muestra la lista de equipos, pero no avisa de los nuevos ni me deja cambiar el DNS para toda la casa.

## Cómo funciona

![Esquema: la PC busca equipos en la red, lee los dominios de AdGuard Home, consulta los nuevos con la IA y avisa en Windows y por WhatsApp, y guarda un historial que un asistente puede leer por MCP](docs/esquema.svg)

1. Hace ping a toda la red y lee la tabla ARP para saber qué equipos responden. Los compara con los que ya conoce.
2. Lee el registro de AdGuard Home y separa los dominios que nunca había visto.
3. Manda esos nombres a la IA, que devuelve los que parecen riesgosos y por qué.
4. Si hay un equipo nuevo o un dominio sospechoso, avisa en Windows y, si lo activas, por WhatsApp. Cada revisión queda en un historial local.

## Decisiones de diseño

- **Privacidad:** a la IA solo van nombres de dominio. No van direcciones IP ni MAC, ni la hora de cada visita.
- **Credenciales:** Windows las cifra para mi usuario (DPAPI). No están en el código ni quedan a la vista en un archivo.
- **La IA no decide sola:** su respuesta tiene un formato fijo, y el script descarta cualquier dominio que ella mencione y que no se le haya enviado.
- **Un fallo no parece una buena noticia:** si algo no se pudo revisar, dice «REVISIÓN INCOMPLETA» y el motivo. La primera versión decía «Sin alertas» aunque AdGuard Home hubiera rechazado la contraseña, y lo corregí.
- **Gasto controlado:** cada dominio se revisa una sola vez, y la clave de la API es exclusiva del script, con permisos mínimos.

## Resultado

| Prueba en mi red | Resultado |
|---|---|
| Equipos | Detectó dos que no habían respondido antes. Los comparé con la lista del router y ya estaban registrados ahí |
| Dominios | La IA revisó 148 y no señaló ninguno |
| Ejecución automática | La primera terminó completa, sin alertas |

El proceso completo, con los problemas que aparecieron, está en [docs/proceso.md](docs/proceso.md).

## Instalación

Necesitas Windows, Python 3 (lo probé con 3.15) y [AdGuard Home](https://github.com/AdguardTeam/AdGuardHome) como DNS de la PC. La revisión con IA necesita además una clave de la API de OpenAI.

**Antes de descargarlo, revisa el DNS.** Para vigilar una sola PC basta con cambiar el DNS en esa PC. Para ver los dominios de toda la casa necesitas poder cambiar el DNS en tu router, y muchos proveedores de internet bloquean esa opción. Si es tu caso, pídeles que la habiliten o mira las alternativas en [docs/dns.md](docs/dns.md).

Si tu red no es `192.168.18.0/24` o el panel de AdGuard Home no está en el puerto 3001, indícalo antes en `cmd` y abre una ventana nueva:

```
setx VIGILANTE_RED "192.168.1.0/24"
setx ADGUARD_URL "http://127.0.0.1:3000"
```

Después:

```
python vigilante.py --configurar      guarda las credenciales cifradas
python vigilante.py --sin-ia          primera lectura, sin usar la API
python vigilante.py --nombrar 1 "Router"
python vigilante.py                   revisión con IA
python vigilante.py --programar       la repite cada hora con la sesión abierta
```

La primera lectura guarda los dominios como conocidos sin revisarlos. Con `--repasar`, la IA los revisa también.

Los avisos por WhatsApp son opcionales y vienen apagados. Usan la API oficial de Meta: escriben cuando hay alertas y mandan un resumen al día, que también dice cuántos dominios siguen sin evaluar. Cada alerta trae su detalle: la IP local del equipo nuevo, o el dominio sospechoso y el motivo. Ese texto pasa por Meta, pero nunca lleva una MAC. Ya envié un mensaje de prueba con el script y llegó a mi WhatsApp. Cómo configurarlos está en [docs/whatsapp.md](docs/whatsapp.md).

El historial se guarda en `historial.db`, una base de datos SQLite en tu PC. Para ver las alertas pasadas o buscar entre ellas:

```
python vigilante.py --historial
python vigilante.py --historial banco
```

También puedes preguntarle a Claude u otro asistente compatible con MCP. `vigilante_mcp.py` le deja leer el historial, sin poder cambiarlo. Cómo conectarlo está en [docs/mcp.md](docs/mcp.md).

### Si la IA se queda sin créditos

El vigilante sigue buscando equipos nuevos, guardando cada revisión y avisando. Lo que se detiene es la evaluación de los dominios nuevos, que quedan en `historial.db` como «sin evaluar».

- **Cómo te enteras:** avisa cuando empieza y, en el resumen diario de WhatsApp, dice cuántos siguen en espera. También lo muestra `--historial`.
- **Mientras tanto:** un asistente conectado por MCP puede leer esa lista y evaluarla. AdGuard Home sigue bloqueando lo que esté en sus filtros.
- **Para recuperarlo:** agrega créditos en la [página de facturación de OpenAI](https://platform.openai.com/settings/organization/billing), o sube el límite de gasto si el aviso habla de un límite. La IA revisa sola lo atrasado, hasta 150 dominios por hora.

Las pruebas automáticas usan datos inventados y no tocan la red:

```
python -m unittest
```

## Límites

- Solo ve los dominios de la PC que usa AdGuard Home, no los del resto de la casa. Cómo cubrirla está en [docs/dns.md](docs/dns.md).
- Solo vigila mientras la PC está encendida y con la sesión abierta.
- Lee hasta 20 000 consultas DNS por revisión. Si hay más, las más antiguas quedan sin leer y todavía no avisa.
- Una VPN, un navegador con DNS seguro propio o el DNS por IPv6 pueden saltarse el registro.
- Un equipo que no responda en ese momento no aparece. Un celular que cambie su MAC sale como nuevo.
- La IA ve solo el nombre del dominio, así que puede equivocarse. Que no señale nada no garantiza que todo esté bien.
- Otro programa que corra con el mismo usuario de Windows podría descifrar las credenciales.

## Qué aprendí

- Dos servicios pueden compartir el puerto 53 si uno escucha solo en `127.0.0.1`. Así AdGuard Home convive con el servicio que da red a WSL.
- Wireshark en una PC solo ve el tráfico de esa PC. Para ver qué dominios se visitan, un DNS propio es más práctico.
- Muchos celulares usan una MAC inventada en cada red wifi, y eso complica reconocerlos.

## Privacidad de este repositorio

`estado.json` guarda las MAC y los dominios visitados. El archivo `.gitignore` evita subirlo, igual que las credenciales, las alertas y el historial.

Hecho con ayuda de Claude. Definí el objetivo, instalé y configuré todo en mi red y lo probé.

## Licencia

Código abierto con licencia [MIT](LICENSE).
