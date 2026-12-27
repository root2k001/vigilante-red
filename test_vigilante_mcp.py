"""Pruebas del servidor MCP con un historial inventado. Se saltan si no está instalado el SDK."""
import asyncio
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import vigilante as v

try:
    from mcp import Client

    import vigilante_mcp as m
except ImportError:
    raise unittest.SkipTest('falta el SDK: python -m pip install "mcp>=2.4,<3"')


class ServidorMCP(unittest.TestCase):
    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        base = Path(carpeta.name) / "historial.db"
        for parche in (mock.patch.object(v, "HISTORIAL", base), mock.patch.object(m, "HISTORIAL", base),
                       mock.patch.object(v, "ALERTAS", Path(carpeta.name) / "alertas.txt")):
            parche.start()
            self.addCleanup(parche.stop)

    def llamar(self, herramienta, **valores):
        async def pedir():
            async with Client(m.servidor) as cliente:
                return await cliente.call_tool(herramienta, valores)
        return asyncio.run(pedir())

    def test_sin_historial_explica_que_hacer(self):
        respuesta = self.llamar("resumen")
        self.assertTrue(respuesta.is_error)
        self.assertIn("Todavía no hay historial", respuesta.content[0].text)

    def test_resume_y_busca(self):
        v.anotar_historial(3, 2, ["Equipo nuevo 2", "Dominio con riesgo alto: banc0.xyz. Raro."], "")
        v.anotar_historial(3, 0, [], "sin red")
        resumen = self.llamar("resumen").structured_content
        self.assertEqual((resumen["revisiones"], resumen["alertas"], resumen["revisiones_incompletas"]), (2, 2, 1))
        self.assertEqual(self.llamar("buscar_alertas", texto="BANC0").structured_content["total"], 1)
        self.assertEqual(self.llamar("buscar_alertas", texto="' OR 1=1 --").structured_content["total"], 0)
        self.assertEqual(self.llamar("buscar_alertas", limite=1).structured_content["mostradas"], 1)

    def test_no_puede_cambiar_el_historial(self):
        v.anotar_historial(3, 0, ["Equipo nuevo 2"], "")
        with self.assertRaises(sqlite3.OperationalError):
            m.consultar("DELETE FROM alertas", ())


if __name__ == "__main__":
    unittest.main()
