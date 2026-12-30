"""Vigilante de red: avisa de equipos nuevos y de dominios raros.

Uso:
  python vigilante.py --demo         Muestra una revisión con datos de ejemplo, sin red ni claves
  python vigilante.py --configurar   Guarda cifradas las credenciales de AdGuard Home y la clave de la API
  python vigilante.py --sin-ia       Solo inventario y dominios nuevos, sin usar la API
  python vigilante.py                Además pide a Luna que revise los dominios nuevos
  python vigilante.py --repasar      Pide a Luna que revise también los dominios ya conocidos
  python vigilante.py --entrar       Pide las credenciales de AdGuard Home solo para esta vez
  python vigilante.py --nombrar 3 "Laptop"    Pone nombre al equipo 3
  python vigilante.py --retirar 3    Saca el equipo 3 del inventario; su número no se reutiliza
  python vigilante.py --historial    Muestra las últimas alertas; con un texto detrás, solo las que lo tengan
  python vigilante.py --programar    Lo ejecuta cada hora mientras tengas la sesión abierta
  python vigilante.py --desprogramar Quita esa tarea

Avisos por WhatsApp, con la API oficial de Meta. Están apagados hasta que los configures.
Escribe cuando hay alertas, con el detalle de cada una, y manda un resumen al día, desde las 20:00:
  python vigilante.py --configurar-whatsapp   Guarda cifrados el token, el identificador y tu número
  python vigilante.py --probar-whatsapp       Envía un aviso de prueba
  python vigilante.py --quitar-whatsapp       Borra esos datos y los apaga

Los secretos quedan en secretos.dat, cifrados por Windows para tu usuario. También se pueden
dar como variables de entorno: OPENAI_API_KEY, ADGUARD_USER, ADGUARD_PASS.

El programa está partido en módulos junto a este archivo. Los datos siguen en esta carpeta.
--demo no lee ni escribe esos datos.
"""
import cli

if __name__ == "__main__":
    cli.arrancar()
