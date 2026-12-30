# Consultar el historial desde un asistente de IA

`vigilante_mcp.py` es un servidor [MCP](https://modelcontextprotocol.io), un estándar abierto para dar herramientas a los asistentes de IA. Con él puedes preguntar «¿qué alertas hubo esta semana?» en vez de buscar en la PC. Es opcional.

> Probado con el cliente oficial de MCP y un historial inventado. Falta confirmarlo dentro de cada asistente.

## Qué puede hacer el asistente

| Herramienta | Qué devuelve |
|---|---|
| `resumen` | Revisiones de los últimos días, cuáles quedaron incompletas y por qué, dominios nuevos, número de alertas y dominios sin evaluar |
| `buscar_alertas` | Alertas con su fecha, filtradas por texto y por días |
| `dominios_sin_evaluar` | Dominios que la IA del vigilante no pudo revisar, por ejemplo por falta de créditos, y desde cuándo esperan |

No puede cambiar nada: la base se abre en modo de solo lectura y no hay ninguna herramienta para escribir. Tampoco puede leer las credenciales, las MAC, las colas de WhatsApp o Telegram ni la lista completa de dominios visitados: solo los nuevos que esperan evaluación. `--repasar` no vuelca ahí los dominios ya conocidos.

**Privacidad:** lo que el asistente consulta, como la IP local de un equipo, un dominio sospechoso o los dominios sin evaluar, llega a la empresa que lo ofrece.

## Instalar

Ejecuta antes el vigilante al menos una vez, para que exista el historial. `--demo` no lo crea: solo muestra datos de ejemplo en pantalla. Después:

Instala el SDK y prueba lo que vería el asistente:

```
python -m pip install "mcp>=2.4,<3"
```

```
python vigilante_mcp.py --probar
```

La segunda línea muestra lo que vería el asistente.

## Claude Desktop

Cierra Claude Desktop del todo, también desde el icono junto al reloj, y ejecuta:

```
python vigilante_mcp.py --conectar-claude
```

Agrega el servidor a `claude_desktop_config.json` sin tocar lo demás y guarda antes una copia. Actualiza todas las carpetas de Claude que encuentra, porque la ubicación [cambia según la instalación](https://github.com/anthropics/claude-code/issues/26073). Abre Claude y pregunta: «Usa vigilante-red y dime qué alertas hubo esta semana».

## Suplir a la IA del vigilante

Si la IA del vigilante se queda sin créditos, los dominios nuevos quedan en espera. Mientras recargas, pide al asistente: «Usa vigilante-red, revisa los dominios sin evaluar y dime cuáles te parecen riesgosos».

El asistente solo lee, así que su opinión no queda guardada. Cuando la IA del vigilante vuelva, revisará también esos dominios. Además, el asistente solo trabaja cuando le preguntas: no reemplaza la revisión de cada hora.

## Google Antigravity

Antigravity CLI [reemplazó a Gemini CLI](https://geminicli.com/docs/tools/mcp-server/) para las cuentas gratuitas y Google One el 18 de junio de 2026. Agrega esto a `mcp_config.json`, en la carpeta `.gemini\config` de tu usuario, con tus rutas:

```json
{
  "mcpServers": {
    "vigilante-red": {
      "command": "C:\\ruta\\a\\python.exe",
      "args": ["C:\\ruta\\a\\vigilante_mcp.py"]
    }
  }
}
```

La ruta de Python sale con `where python`. Más detalle en la [guía de Antigravity](https://antigravity.google/docs/cli/mcp). Gemini CLI usa el mismo bloque en `.gemini\settings.json`.

## ChatGPT

ChatGPT no abre programas de tu PC. Necesita el [túnel seguro de OpenAI](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels.md): un programa aparte, `tunnel-client`, que debe quedar abierto y usa una clave de la API. No abre puertos en el router, pero sí deja que un servicio externo llegue a este servidor. Todavía no lo he probado.
