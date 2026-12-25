"""Pruebas con datos inventados: no tocan la red, AdGuard Home ni la API."""
import contextlib
import io
import ipaddress
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import vigilante as v

ARP = """
Interfaz: 192.168.18.5 --- 0x7
  192.168.18.1          aa-bb-cc-00-00-01     dinámico
  192.168.18.9          02-bb-cc-00-00-09     dinámico
  192.168.18.255        ff-ff-ff-ff-ff-ff     estático
  224.0.0.22            01-00-5e-00-00-16     estático
  172.20.0.1            00-15-5d-00-00-01     dinámico
"""
ROUTER = {"aa:bb:cc:00:00:01": "192.168.18.1"}
CELULAR = {"02:bb:cc:00:00:09": "192.168.18.9"}


class Vigilante(unittest.TestCase):
    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.alertas = Path(carpeta.name) / "alertas.txt"
        secretos = {"ADGUARD_USER": "u", "ADGUARD_PASS": "p", "OPENAI_API_KEY": "k"}
        for parche in (mock.patch.object(v, "ESTADO", Path(carpeta.name) / "estado.json"),
                       mock.patch.object(v, "ALERTAS", self.alertas),
                       mock.patch.object(v.subprocess, "run"),
                       mock.patch.dict(os.environ, secretos)):
            parche.start()
            self.addCleanup(parche.stop)

    def revisar(self, equipos=ROUTER, dominios=(), luna=None, adguard=None):
        """Hace una revisión y devuelve lo que saldría en pantalla."""
        pantalla = io.StringIO()
        leer = mock.Mock(return_value=(dict.fromkeys(dominios, 1), "x"), side_effect=adguard)
        self.luna = mock.Mock(return_value=[], side_effect=luna)
        with mock.patch.object(v, "buscar_equipos", return_value=equipos), \
             mock.patch.object(v, "leer_dominios", leer), \
             mock.patch.object(v, "preguntar_a_luna", self.luna), contextlib.redirect_stdout(pantalla):
            v.revisar(True)
        return pantalla.getvalue()

    def test_arp_descarta_lo_que_no_es_un_equipo_de_la_red(self):
        equipos = v.leer_arp(ARP, ipaddress.ip_network("192.168.18.0/24"))
        self.assertEqual(equipos, ROUTER | CELULAR)

    def test_primera_lectura_no_alerta_ni_gasta_api(self):
        self.assertIn("Revisión completa, sin alertas", self.revisar(dominios=["a.com"]))
        self.luna.assert_not_called()

    def test_avisa_una_sola_vez_de_un_equipo_nuevo(self):
        self.revisar()
        self.assertIn("Equipo nuevo 2", self.revisar(ROUTER | CELULAR))
        self.assertNotIn("Equipo nuevo", self.revisar(ROUTER | CELULAR))

    def test_solo_manda_a_la_ia_los_dominios_nuevos(self):
        self.revisar(dominios=["a.com"])
        hallazgo = [{"dominio": "banc0.xyz", "riesgo": "alto", "motivo": "Imita a un banco."}]
        salida = self.revisar(dominios=["a.com", "banc0.xyz"], luna=lambda lote: hallazgo)
        self.luna.assert_called_once_with(["banc0.xyz"])
        self.assertIn("ALERTA: Dominio con riesgo alto: banc0.xyz", salida)

    def test_si_la_ia_falla_lo_dice_y_reintenta(self):
        self.revisar(dominios=["a.com"])
        salida = self.revisar(dominios=["b.com"], luna=OSError("sin red"))
        self.assertIn("REVISIÓN INCOMPLETA", salida)
        self.assertIn("PENDIENTE: 1", salida)
        self.revisar()
        self.luna.assert_called_once_with(["b.com"])

    def test_una_clave_rechazada_no_parece_buena_noticia(self):
        salida = self.revisar(adguard=urllib.error.HTTPError("", 401, "", None, io.BytesIO()))
        self.assertIn("REVISIÓN INCOMPLETA: AdGuard Home no aceptó", salida)
        self.assertNotIn("sin alertas", salida)

    def test_whatsapp_reintenta_y_no_repite(self):
        estado = {}
        with mock.patch.object(v, "enviar_whatsapp", side_effect=["sin red", ""]) as enviar:
            v.avisar_por_whatsapp(estado, 3, 1, {"equipo": 1})
            v.avisar_por_whatsapp(estado, 3, 2, {})
            v.avisar_por_whatsapp(estado, 3, 0, {})
        self.assertEqual(enviar.call_count, 2)
        self.assertEqual(enviar.call_args.args[:2], (3, 3))
        self.assertEqual(v.resultado(enviar.call_args.args[2]), "1 equipo nuevo")


if __name__ == "__main__":
    unittest.main()
