"""Pruebas con datos inventados: no tocan la red, AdGuard Home ni la API."""
import contextlib
import io
import ipaddress
import os
import re
import sqlite3
import tempfile
import unittest
import urllib.error
from contextlib import closing
from pathlib import Path
from unittest import mock

# Variables que lee vigilante.py. Se quitan del entorno para que las pruebas
# no dependan de lo que tenga definido el usuario ni peguen a APIs reales.
VARIABLES_ENTORNO = (
    "ADGUARD_PASS", "ADGUARD_URL", "ADGUARD_USER",
    "OPENAI_API_KEY",
    "USERDOMAIN", "USERNAME",
    "VIGILANTE_AVISO", "VIGILANTE_MODELO", "VIGILANTE_RED",
    "WHATSAPP_ID", "WHATSAPP_NUMERO", "WHATSAPP_TOKEN",
)
for _nombre in VARIABLES_ENTORNO:
    os.environ.pop(_nombre, None)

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
        entorno = mock.patch.dict(os.environ)
        entorno.start()
        self.addCleanup(entorno.stop)
        for nombre in VARIABLES_ENTORNO:
            os.environ.pop(nombre, None)
        os.environ.update(secretos)
        for parche in (mock.patch.object(v, "ESTADO", Path(carpeta.name) / "estado.json"),
                       mock.patch.object(v, "ALERTAS", self.alertas),
                       mock.patch.object(v, "HISTORIAL", Path(carpeta.name) / "historial.db"),
                       mock.patch.object(v, "RED", "192.168.18.0/24"),
                       mock.patch.object(v, "ADGUARD", "http://127.0.0.1:3001"),
                       mock.patch.object(v, "MODELO", "gpt-5.6-luna"),
                       mock.patch.object(v.subprocess, "run")):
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

    def en_espera(self):
        with closing(sqlite3.connect(v.HISTORIAL)) as base:
            return dict(base.execute("SELECT dominio, fecha FROM sin_evaluar ORDER BY rowid"))

    def test_sin_creditos_guarda_los_dominios_y_sigue_vigilando(self):
        self.revisar(dominios=["a.com"])
        sin_saldo = urllib.error.HTTPError(
            "", 429, "", None, io.BytesIO(b'{"error": {"code": "credit_balance_exhausted"}}'))
        salida = self.revisar(ROUTER | CELULAR, ["b.com", "c.com"], luna=sin_saldo)
        self.assertIn("REVISIÓN INCOMPLETA: Luna no respondió (se acabaron los créditos de la API)", salida)
        self.assertIn("ALERTA: Equipo nuevo 2", salida)
        self.assertEqual(list(self.en_espera()), ["b.com", "c.com"])
        self.assertIn("Dominios sin evaluar por la IA: 2", self.historial())

    def test_al_volver_la_ia_vacia_la_espera_por_partes(self):
        self.revisar(dominios=["a.com"])
        self.revisar(dominios=[f"{n}.com" for n in range(v.MAX_DOMINIOS + 20)], luna=OSError("sin saldo"))
        with closing(sqlite3.connect(v.HISTORIAL)) as base, base:
            base.execute("UPDATE sin_evaluar SET fecha = '2026-01-02 10:00'")
        self.revisar()
        self.assertEqual(self.en_espera(), {f"{n}.com": "2026-01-02 10:00" for n in range(150, 170)})
        self.revisar()
        self.assertEqual(self.en_espera(), {})
        self.assertNotIn("sin evaluar", self.historial())

    def test_un_limite_de_gasto_no_se_confunde_con_falta_de_creditos(self):
        def motivo(cuerpo):
            return v.explicar(urllib.error.HTTPError("", 429, "", None, io.BytesIO(cuerpo)))
        self.assertIn("límite de gasto que pusiste", motivo(b'{"error": {"code": "api_key_spend_limit_exceeded"}}'))
        self.assertIn("sin saldo, o llegaste al límite", motivo(b"<html>"))

    def whatsapp(self, estado, alertas, fallos=(), dato=2):
        """Avisa con envíos simulados y devuelve las alertas de cada mensaje, u otro de sus datos."""
        with mock.patch.object(v, "enviar_whatsapp", side_effect=[*fallos, *[""] * 9]) as enviar, \
             contextlib.redirect_stdout(io.StringIO()):
            v.avisar_por_whatsapp(estado, 3, 1, alertas)
        return [llamada.args[dato] for llamada in enviar.call_args_list]

    def test_el_resumen_diario_cuenta_los_dominios_sin_evaluar(self):
        ayer = {"dominios": 0, "resumen": "2026-01-02T20:17", "fallo": ""}
        estado = {"pendientes": ["b.com"] * 120, "whatsapp": ayer}
        self.assertEqual(self.whatsapp(estado, [], fallos=["sin red"], dato=3), [120])
        self.assertEqual(self.whatsapp(estado, [], dato=3), [120])
        self.assertEqual(self.whatsapp(estado, ["Equipo nuevo 2"], dato=3), [0])   # el resumen de hoy ya salió
        self.assertEqual(v.resultado([], 120), "sin alertas nuevas, pero 120 dominios siguen sin evaluar por la IA")
        self.assertEqual(v.resultado(["Equipo nuevo 2."], 1), "Equipo nuevo 2 | 1 dominio sigue sin evaluar por la IA")
        self.assertEqual(v.resultado([], 0), "sin alertas nuevas")

    def test_el_mensaje_mas_largo_cabe_en_la_plantilla_de_meta(self):
        guia = (Path(v.__file__).parent / "docs" / "whatsapp.md").read_text(encoding="utf-8")
        cuerpo = re.search(r"^Aviso del servicio.+$", guia, re.M).group()
        for numero, valor in enumerate(("27/12 20:17", 254, 99999, v.resultado(["x" * v.MAX_DETALLE], 99999)), 1):
            cuerpo = cuerpo.replace(f"{{{{{numero}}}}}", str(valor))
        self.assertNotIn("{", cuerpo)
        self.assertLessEqual(len(cuerpo), 1024)

    def test_whatsapp_reintenta_y_no_repite(self):
        estado = {}
        self.whatsapp(estado, ["Equipo nuevo 2"], fallos=["sin red"])
        self.assertEqual(self.whatsapp(estado, ["Equipo nuevo 3"]), [["Equipo nuevo 2", "Equipo nuevo 3"]])
        self.assertEqual(self.whatsapp(estado, []), [])

    def test_whatsapp_reparte_muchas_alertas_sin_perder_ninguna(self):
        estado, alertas = {}, [f"{n} " + "x" * 300 for n in range(14)]
        mensajes = self.whatsapp(estado, alertas) + self.whatsapp(estado, [])
        self.assertEqual([alerta for mensaje in mensajes for alerta in mensaje], alertas)
        self.assertTrue(all(len(" | ".join(mensaje)) <= v.MAX_DETALLE for mensaje in mensajes))

    def test_whatsapp_no_deja_enlaces_ni_saltos_de_linea(self):
        texto = v.para_whatsapp("Dominio: a.banc0.xyz.\nImita a banco.com. En 192.168.18.9")
        self.assertEqual(texto, "Dominio: a[.]banc0[.]xyz. Imita a banco[.]com. En 192.168.18.9")


    def historial(self, texto=""):
        pantalla = io.StringIO()
        with contextlib.redirect_stdout(pantalla):
            v.ver_historial(texto)
        return pantalla.getvalue()

    def test_historial_guarda_busca_y_trae_lo_anterior(self):
        self.assertIn("no hay historial", self.historial())
        self.alertas.write_text("2026-01-02 10:00  Dominio con riesgo alto: viejo.xyz. Raro.\n"
                                "2026-01-02 11:00  Revisión incompleta: sin red.\n", encoding="utf-8")
        self.revisar()
        self.revisar(ROUTER | CELULAR)
        self.assertIn("2, incompletas: 0", self.historial())
        self.assertIn("Alertas: 2.", self.historial())
        self.assertIn("Alertas con «VIEJO.xyz»: 1.", self.historial("VIEJO.xyz"))

    def test_un_historial_danado_no_calla_las_alertas(self):
        self.revisar()
        v.HISTORIAL.write_bytes(b"esto no es una base de datos" * 50)
        salida = self.revisar(ROUTER | CELULAR)
        self.assertIn("ALERTA: Equipo nuevo 2", salida)
        self.assertIn("REVISIÓN INCOMPLETA: no pude guardar el historial", salida)


if __name__ == "__main__":
    unittest.main()
