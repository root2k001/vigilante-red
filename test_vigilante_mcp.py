"""Pruebas del servidor MCP con un historial inventado. Se saltan si no está instalado el SDK."""
import asyncio
import contextlib
import importlib.util
import io
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

import estado
import rutas

if importlib.util.find_spec("mcp") is None:
    raise unittest.SkipTest('falta el SDK: python -m pip install "mcp>=2.4,<3"')

from mcp import Client

import vigilante_mcp as m


class ServidorMCP(unittest.TestCase):
    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        base = Path(carpeta.name) / "historial.db"
        for parche in (mock.patch.object(rutas, "HISTORIAL", base), mock.patch.object(m, "HISTORIAL", base),
                       mock.patch.object(rutas, "ALERTAS", Path(carpeta.name) / "alertas.txt")):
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
        estado.anotar_historial(3, 2, ["Equipo nuevo 2", "Dominio con riesgo alto: banc0.xyz. Raro."], "")
        estado.anotar_historial(3, 0, [], "sin red")
        resumen = self.llamar("resumen").structured_content
        self.assertEqual((resumen["revisiones"], resumen["alertas"], resumen["revisiones_incompletas"]), (2, 2, 1))
        self.assertEqual(self.llamar("buscar_alertas", texto="BANC0").structured_content["total"], 1)
        self.assertEqual(self.llamar("buscar_alertas", texto="' OR 1=1 --").structured_content["total"], 0)
        self.assertEqual(self.llamar("buscar_alertas", limite=1).structured_content["mostradas"], 1)

    def test_lista_los_dominios_que_la_ia_no_evaluo(self):
        estado.anotar_historial(3, 2, [], "sin créditos", ["a.com", "b.com"])
        with closing(sqlite3.connect(rutas.HISTORIAL)) as base, base:
            base.execute("UPDATE sin_evaluar SET fecha = '2026-01-02 10:00'")
        estado.anotar_historial(3, 1, [], "sin créditos", ["a.com", "b.com", "c.com"])
        self.assertEqual(self.llamar("resumen").structured_content["dominios_sin_evaluar"], 3)
        lista = self.llamar("dominios_sin_evaluar", limite=2).structured_content
        self.assertEqual((lista["total"], lista["mostrados"]), (3, 2))
        self.assertEqual(list(lista["por_fecha"].values()), [["c.com"], ["a.com"]])
        self.assertEqual(self.llamar("dominios_sin_evaluar", salto=2).structured_content["por_fecha"],
                         {"2026-01-02 10:00": ["b.com"]})

    def test_un_historial_de_la_version_anterior_no_rompe_el_resumen(self):
        estado.anotar_historial(3, 0, ["Equipo nuevo 2"], "")
        with closing(sqlite3.connect(rutas.HISTORIAL)) as base, base:
            base.execute("DROP TABLE sin_evaluar")
        self.assertIsNone(self.llamar("resumen").structured_content["dominios_sin_evaluar"])
        self.assertIn("Ejecuta antes", self.llamar("dominios_sin_evaluar").content[0].text)
        with contextlib.redirect_stdout(io.StringIO()) as pantalla:
            estado.ver_historial("")
        self.assertIn("Alertas: 1.", pantalla.getvalue())

    def test_no_puede_cambiar_el_historial(self):
        estado.anotar_historial(3, 0, ["Equipo nuevo 2"], "")
        with self.assertRaises(sqlite3.OperationalError):
            m.consultar("DELETE FROM alertas", ())


if __name__ == "__main__":
    unittest.main()
