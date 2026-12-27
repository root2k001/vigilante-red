# Consultar el historial desde un asistente de IA

`vigilante_mcp.py` es un servidor [MCP](https://modelcontextprotocol.io), un estándar abierto para dar herramientas a los asistentes de IA. Con él puedes preguntar «¿qué alertas hubo esta semana?» en vez de buscar en la PC. Es opcional.

> Probado con el cliente oficial de MCP y un historial inventado. Falta confirmarlo dentro de cada asistente.

## Qué puede hacer el asistente

| Herramienta | Qué devuelve |
|---|---|
| `resumen` | Revisiones de los últimos días, cuáles quedaron incompletas y por qué, dominios nuevos y número de alertas |
| `buscar_alertas` | Alertas con su fecha, filtradas por texto y por días |

No puede cambiar nada: la base se abre en modo de solo lectura y no hay ninguna herramienta para escribir. Tampoco puede leer las credenciales, las MAC ni la lista completa de dominios visitados.

**Privacidad:** lo que el asistente consulta, como la IP local de un equipo o un dominio sospechoso, llega a la empresa que lo ofrece.

## Instalar

Ejecuta antes el vigilante al menos una vez, para que exista el historial. Después:

```
python -m pip install "mcp>=2.4,<3"
python vigilante_mcp.py --probar
```

La segunda línea muestra lo que vería el asistente.

## Claude Desktop

Cierra Claude Desktop del todo, también desde el icono junto al reloj, y ejecuta:

```
python vigilante_mcp.py --conectar-claude
```

Agrega el servidor a `claude_desktop_config.json` sin tocar lo demás y guarda antes una copia. Actualiza todas las carpetas de Claude que encuentra, porque la ubicación [cambia según la instalación](https://github.com/anthropics/claude-code/issues/26073). Abre Claude y pregunta: «Usa vigilante-red y dime qué alertas hubo esta semana».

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
