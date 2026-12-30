"""Pruebas con datos inventados: no tocan la red, AdGuard Home ni la API."""
import contextlib
import datetime as dt
import io
import ipaddress
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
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

# setUp parchea subprocess.run; estas copias sirven para lanzar procesos de verdad.
CORRER = subprocess.run
ABRIR = subprocess.Popen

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
        self.carpeta = Path(carpeta.name)
        for parche in (mock.patch.object(v, "ESTADO", self.carpeta / "estado.json"),
                       mock.patch.object(v, "ALERTAS", self.alertas),
                       mock.patch.object(v, "HISTORIAL", self.carpeta / "historial.db"),
                       mock.patch.object(v, "SECRETOS", self.carpeta / "secretos.dat"),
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
        self.assertEqual(v.resultado([], 0, "AdGuard Home no aceptó el usuario o la contraseña"),
                         "revisión incompleta: AdGuard Home no aceptó el usuario o la contraseña")
        self.assertNotIn("sin alertas nuevas", v.resultado([], 0, "AdGuard Home no aceptó el usuario o la contraseña"))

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

    def test_hora_acepta_cualquier_cantidad_de_decimales(self):
        muestras = (
            "2026-01-02T15:04:05Z",
            "2026-01-02T15:04:05.1Z",
            "2026-01-02T15:04:05.12Z",
            "2026-01-02T15:04:05.123Z",
            "2026-01-02T15:04:05.1234Z",
            "2026-01-02T15:04:05.12345Z",
            "2026-01-02T15:04:05.123456Z",
            "2026-01-02T15:04:05.1234567Z",
            "2026-01-02T15:04:05.123456789Z",
            "2026-01-02T15:04:05.123456789+00:00",
        )
        for texto in muestras:
            with self.subTest(texto=texto):
                cuando = v.hora(texto)
                self.assertEqual(cuando.year, 2026)
                self.assertEqual(cuando.tzinfo, dt.timezone.utc)

    def test_un_registro_vacio_de_adguard_conserva_ultima(self):
        with mock.patch.object(v, "pedir_adguard", return_value={"data": []}):
            dominios, reciente = v.leer_dominios("2026-01-02T10:00:00Z")
        self.assertEqual(dominios, {})
        self.assertEqual(reciente, "2026-01-02T10:00:00Z")

    def test_un_registro_con_hora_futura_no_tapa_las_consultas_siguientes(self):
        futuro = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        pagina = {"data": [
            {"time": futuro, "question": {"name": "futuro.example"}},
            {"time": "2026-01-02T10:00:00Z", "question": {"name": "ahora.example"}},
        ]}
        with mock.patch.object(v, "pedir_adguard", return_value=pagina):
            dominios, reciente = v.leer_dominios("")
        self.assertEqual(list(dominios), ["ahora.example"])
        self.assertEqual(reciente, "2026-01-02T10:00:00Z")

    def test_red_invalida_o_enorme_no_hace_pings(self):
        for red, texto in (("no-es-una-red", "no es válida"),
                           ("10.0.0.0/8", "demasiado grande"),
                           ("2001:db8::/32", "IPv4")):
            with self.subTest(red=red), mock.patch.object(v, "RED", red):
                with self.assertRaises(ValueError) as error:
                    v.buscar_equipos()
                self.assertIn(texto, str(error.exception))
                v.subprocess.run.assert_not_called()

    def test_el_resumen_diario_no_dice_sin_alertas_si_sigue_el_fallo(self):
        ayer = (dt.datetime.now() - dt.timedelta(days=1)).isoformat()
        estado = {"fallo": "AdGuard Home no aceptó el usuario o la contraseña",
                  "whatsapp": {"dominios": 0, "resumen": ayer, "fallo": ""}}
        with mock.patch.object(v, "enviar_whatsapp", return_value="") as enviar, \
             contextlib.redirect_stdout(io.StringIO()):
            v.enviar_cola_whatsapp(estado, 3)
        enviar.assert_called_once()
        self.assertEqual(enviar.call_args.args[4], estado["fallo"])
        texto = v.resultado([], 0, estado["fallo"])
        self.assertNotEqual(texto, "sin alertas nuevas")
        self.assertIn("revisión incompleta", texto)

    def test_cero_equipos_avisa_solo_si_se_repite(self):
        self.revisar()
        primera = self.revisar(equipos={})
        self.assertNotIn("ningún equipo respondió", primera)
        segunda = self.revisar(equipos={})
        self.assertIn("ningún equipo respondió", segunda)
        self.assertIn("REVISIÓN INCOMPLETA", segunda)

    def test_adguard_sin_avance_durante_horas_avisa(self):
        self.revisar(dominios=["a.com"])
        estado = json.loads(v.ESTADO.read_text(encoding="utf-8"))
        estado["ultima_avance"] = (dt.datetime.now() - dt.timedelta(hours=4)).isoformat()
        v.ESTADO.write_text(json.dumps(estado), encoding="utf-8")
        salida = self.revisar()
        self.assertIn("lleva horas sin registrar consultas nuevas", salida)
        seguida = self.revisar()
        self.assertIn("lleva horas sin registrar consultas nuevas", seguida)

    def test_dos_revisiones_seguidas_sin_dominios_nuevos_no_alarman(self):
        self.revisar(dominios=["a.com"])
        salida = self.revisar()
        self.assertNotIn("lleva horas", salida)
        self.assertNotIn("REVISIÓN INCOMPLETA", salida)

    def respuesta_openai(self, datos):
        cuerpo = io.BytesIO(json.dumps(datos).encode())
        abierto = mock.MagicMock()
        abierto.__enter__.return_value = cuerpo
        abierto.__exit__.return_value = False
        return abierto

    def test_una_respuesta_incompleta_o_rechazada_no_se_toma_como_buena(self):
        casos = (
            {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}, "output": []},
            {"status": "completed", "output": [{"type": "message", "content": [
                {"type": "refusal", "refusal": "no"}]}]},
            {"status": "completed", "output": [{"type": "message", "content": [
                {"type": "output_text", "text": "{"}]}]},
        )
        for datos in casos:
            with self.subTest(datos=datos), \
                 mock.patch.object(v.urllib.request, "urlopen", return_value=self.respuesta_openai(datos)):
                with self.assertRaises(v.RespuestaCortada):
                    v.preguntar_a_luna(["a.com"])

    def test_informa_los_hallazgos_cuyo_dominio_no_coincide(self):
        datos = {"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text":
            json.dumps({"sospechosos": [
                {"dominio": "banc0.xyz", "riesgo": "alto", "motivo": "Imita a un banco."},
                {"dominio": "otro.xyz", "riesgo": "alto", "motivo": "No estaba en el lote."}]})}]}]}
        pantalla = io.StringIO()
        with mock.patch.object(v.urllib.request, "urlopen", return_value=self.respuesta_openai(datos)), \
             contextlib.redirect_stdout(pantalla):
            hallados = v.preguntar_a_luna(["banc0.xyz"])
        self.assertEqual([h["dominio"] for h in hallados], ["banc0.xyz"])
        self.assertIn("descarté 1 hallazgo", pantalla.getvalue())

    def test_un_lote_cortado_se_parte_y_no_bloquea_la_cola(self):
        self.revisar(dominios=["a.com"])
        llamadas = []

        def luna(lote):
            llamadas.append(list(lote))
            if len(lote) > 1:
                raise v.RespuestaCortada("cortada")
            if lote == ["malo.xyz"]:
                return [{"dominio": "malo.xyz", "riesgo": "alto", "motivo": "Raro."}]
            return []

        salida = self.revisar(dominios=["malo.xyz", "bueno.com"], luna=luna)
        self.assertIn("ALERTA: Dominio con riesgo alto: malo.xyz", salida)
        self.assertGreaterEqual(len(llamadas), 2)
        estado = json.loads(v.ESTADO.read_text(encoding="utf-8"))
        self.assertEqual(estado["pendientes"], [])

    def test_un_lote_que_siempre_se_corta_deja_pasar_al_resto(self):
        self.revisar(dominios=["a.com"])
        self.revisar(dominios=["b.com", "c.com"], luna=v.RespuestaCortada("cortada"))
        self.revisar(luna=v.RespuestaCortada("cortada"))
        salida = self.revisar(luna=v.RespuestaCortada("cortada"))
        self.assertIn("sigo con el resto", salida)
        estado = json.loads(v.ESTADO.read_text(encoding="utf-8"))
        self.assertEqual(estado["pendientes"], [])
        salida = self.revisar(dominios=["d.com"])
        self.luna.assert_called_with(["d.com"])
        self.assertNotIn("PENDIENTE", salida)

    def test_repasar_no_expone_por_mcp_ni_reinicia_el_gasto(self):
        self.revisar(dominios=["a.com", "b.com", "c.com"])
        vistos = []

        def luna(lote):
            vistos.append(list(lote))
            raise OSError("sin red")

        pantalla = io.StringIO()
        with mock.patch.object(v, "buscar_equipos", return_value=ROUTER), \
             mock.patch.object(v, "leer_dominios", return_value=({}, "x")), \
             mock.patch.object(v, "preguntar_a_luna", side_effect=luna), \
             contextlib.redirect_stdout(pantalla):
            v.revisar(True, True)
        self.assertEqual(vistos[0], ["a.com", "b.com", "c.com"])
        self.assertEqual(self.en_espera(), {})
        estado = json.loads(v.ESTADO.read_text(encoding="utf-8"))
        self.assertEqual(estado["repaso"], ["a.com", "b.com", "c.com"])
        vistos.clear()
        otra = io.StringIO()
        with mock.patch.object(v, "buscar_equipos", return_value=ROUTER), \
             mock.patch.object(v, "leer_dominios", return_value=({}, "x")), \
             mock.patch.object(v, "preguntar_a_luna", side_effect=luna), \
             contextlib.redirect_stdout(otra):
            v.revisar(True, True)
        self.assertEqual(vistos[0], ["a.com", "b.com", "c.com"])
        self.assertIn("sigue en curso", otra.getvalue())
        estado = json.loads(v.ESTADO.read_text(encoding="utf-8"))
        self.assertEqual(estado.get("pendientes"), [])

    def test_gana_la_variable_de_entorno_sobre_secretos_dat(self):
        os.environ["OPENAI_API_KEY"] = "del-entorno"
        os.environ.pop("ADGUARD_USER", None)
        with mock.patch.object(v, "leer_secretos", return_value={"OPENAI_API_KEY": "del-archivo",
                                                                "ADGUARD_USER": "archivo"}):
            v.aplicar_credenciales()
        self.assertEqual(os.environ["OPENAI_API_KEY"], "del-entorno")
        self.assertEqual(os.environ["ADGUARD_USER"], "archivo")

    def test_no_pisa_secretos_dat_si_no_se_pudo_abrir(self):
        v.SECRETOS.write_bytes(b"no-se-puede-abrir")
        with mock.patch.object(v, "leer_secretos", return_value=None), \
             mock.patch.object(v.os, "name", "nt"):
            with self.assertRaises(SystemExit) as error:
                v.secretos_para_guardar()
        self.assertIn("No guardé nada", str(error.exception))
        self.assertEqual(v.SECRETOS.read_bytes(), b"no-se-puede-abrir")

    def test_la_escritura_de_secretos_es_atomica_y_el_temporal_no_queda(self):
        with mock.patch.object(v, "cifrado_windows", side_effect=lambda funcion, datos: datos):
            v.guardar_secretos({"ADGUARD_USER": "u"})
        self.assertTrue(v.SECRETOS.exists())
        self.assertFalse((self.carpeta / "secretos.tmp").exists())
        self.assertEqual(json.loads(v.SECRETOS.read_text(encoding="utf-8")), {"ADGUARD_USER": "u"})

    @unittest.skipUnless(os.name == "nt", "el cifrado de secretos.dat es de Windows")
    def test_windows_cifra_descifra_y_no_deja_temporal(self):
        v.guardar_secretos({"ADGUARD_USER": "u", "ADGUARD_PASS": "p"})
        self.assertEqual(v.leer_secretos(), {"ADGUARD_USER": "u", "ADGUARD_PASS": "p"})
        self.assertFalse((self.carpeta / "secretos.tmp").exists())
        v.SECRETOS.write_bytes(b"esto no se puede descifrar")
        self.assertIsNone(v.leer_secretos())
        with self.assertRaises(SystemExit):
            v.secretos_para_guardar()
        self.assertEqual(v.SECRETOS.read_bytes(), b"esto no se puede descifrar")

    def test_un_cierre_a_mitad_no_pierde_las_alertas(self):
        self.revisar()
        original = v.guardar
        veces = {"n": 0}

        def guardar_y_cortar(estado):
            original(estado)
            veces["n"] += 1
            if veces["n"] == 1:
                raise RuntimeError("corte a mitad")

        with mock.patch.object(v, "guardar", side_effect=guardar_y_cortar):
            with self.assertRaises(RuntimeError):
                self.revisar(ROUTER | CELULAR)
        estado = json.loads(v.ESTADO.read_text(encoding="utf-8"))
        self.assertTrue(any("Equipo nuevo 2" in aviso for aviso in estado.get("avisos", [])))
        salida = self.revisar(ROUTER | CELULAR)
        self.assertIn("ALERTA: Equipo nuevo 2", salida)

    def test_el_aviso_inesperado_no_lleva_secretos_ni_mac_completa(self):
        os.environ["OPENAI_API_KEY"] = "sk-secreto-de-prueba"
        texto = v.sin_secretos("falló sk-secreto-de-prueba en aa:bb:cc:dd:ee:ff")
        self.assertNotIn("sk-secreto-de-prueba", texto)
        self.assertNotIn("aa:bb:cc:dd:ee:ff", texto)
        self.assertIn("aa:bb:cc", texto)

    def test_solo_un_error_inesperado_avisa_una_vez_y_sale_distinto_de_cero(self):
        carpeta = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(carpeta, ignore_errors=True))
        shutil.copy(v.__file__, carpeta / "vigilante.py")
        (carpeta / "estado.json").write_text("{esto no es json", encoding="utf-8")
        entorno = {k: val for k, val in os.environ.items() if k not in VARIABLES_ENTORNO}
        entorno["VIGILANTE_RED"] = "192.168.18.0/24"
        primera = CORRER([sys.executable, str(carpeta / "vigilante.py"), "--solo", "--sin-ia"],
                         cwd=carpeta, env=entorno, capture_output=True, text=True, timeout=20)
        self.assertNotEqual(primera.returncode, 0)
        alertas = (carpeta / "alertas.txt").read_text(encoding="utf-8")
        self.assertIn("Error inesperado", alertas)
        self.assertNotIn("aa:bb:cc:dd:ee:ff", alertas)
        segunda = CORRER([sys.executable, str(carpeta / "vigilante.py"), "--solo", "--sin-ia"],
                         cwd=carpeta, env=entorno, capture_output=True, text=True, timeout=20)
        self.assertNotEqual(segunda.returncode, 0)
        self.assertEqual((carpeta / "alertas.txt").read_text(encoding="utf-8").count("Error inesperado"), 1)

    def test_red_invalida_avisa_antes_de_los_pings_en_una_ejecucion_real(self):
        carpeta = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(carpeta, ignore_errors=True))
        shutil.copy(v.__file__, carpeta / "vigilante.py")
        entorno = {k: val for k, val in os.environ.items() if k not in VARIABLES_ENTORNO}
        entorno["VIGILANTE_RED"] = "no-es-una-red"
        hecho = CORRER([sys.executable, str(carpeta / "vigilante.py"), "--sin-ia"],
                       cwd=carpeta, env=entorno, capture_output=True, text=True, timeout=10)
        self.assertNotEqual(hecho.returncode, 0)
        self.assertIn("VIGILANTE_RED no es válida", hecho.stdout + hecho.stderr)


class BloqueoEntreProcesos(unittest.TestCase):
    def test_la_segunda_ejecucion_no_pisa_el_estado_y_el_bloqueo_se_suelta_al_morir(self):
        carpeta = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(carpeta, ignore_errors=True))
        shutil.copy(Path(v.__file__), carpeta / "vigilante.py")
        (carpeta / "estado.json").write_text(json.dumps({
            "equipos": {"aa:bb:cc:00:00:01": {"numero": 1, "nombre": ""}},
            "dominios": [], "pendientes": [], "ultima": "", "aprendio_dominios": False,
        }), encoding="utf-8")
        codigo = (
            "import sys, time\n"
            f"sys.path.insert(0, {str(carpeta)!r})\n"
            "import vigilante as v\n"
            "v.tomar_bloqueo()\n"
            "print('listo', flush=True)\n"
            "sys.stdin.readline()\n"
        )
        poseedor = ABRIR([sys.executable, "-c", codigo], cwd=carpeta,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True)
        self.addCleanup(lambda: poseedor.kill() if poseedor.poll() is None else None)
        self.addCleanup(poseedor.stdout.close)
        self.addCleanup(poseedor.stderr.close)
        self.addCleanup(poseedor.stdin.close)
        linea = poseedor.stdout.readline()
        self.assertEqual(linea.strip(), "listo")
        segunda = CORRER([sys.executable, str(carpeta / "vigilante.py"), "--nombrar", "1", "Router"],
                         cwd=carpeta, capture_output=True, text=True, timeout=15)
        self.assertNotEqual(segunda.returncode, 0)
        self.assertIn("Ya hay otra ejecución", segunda.stdout + segunda.stderr)
        estado = json.loads((carpeta / "estado.json").read_text(encoding="utf-8"))
        self.assertEqual(estado["equipos"]["aa:bb:cc:00:00:01"]["nombre"], "")
        poseedor.kill()
        poseedor.wait(timeout=10)
        tercera = CORRER([sys.executable, str(carpeta / "vigilante.py"), "--nombrar", "1", "Router"],
                         cwd=carpeta, capture_output=True, text=True, timeout=15)
        self.assertEqual(tercera.returncode, 0, tercera.stdout + tercera.stderr)
        estado = json.loads((carpeta / "estado.json").read_text(encoding="utf-8"))
        self.assertEqual(estado["equipos"]["aa:bb:cc:00:00:01"]["nombre"], "Router")


if __name__ == "__main__":
    unittest.main()
