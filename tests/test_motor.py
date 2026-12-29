import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from tracker.config import ELECTRONICA, PERFUMES, ROPA  # noqa: E402
from tracker.lectores import Observacion  # noqa: E402
from tracker.motor import evaluar, excluir, historial_vacio, id_producto, podar, registrar  # noqa: E402

HOY = date(2026, 12, 29)


def obs(tienda="silk", titulo="Armani Code EDT 50 ml", precio=50000, categoria=PERFUMES, **k):
    k.setdefault("url", f"https://x.cl/{titulo.replace(' ', '-')}")
    return Observacion(tienda=tienda, ficha=titulo, titulo=titulo, categoria=categoria, precio=precio,
                       **{"oficial": True, "vendedor": tienda, **k})


class Base(unittest.TestCase):
    def setUp(self):
        self.h, self.mercado = historial_vacio(), {}

    def ver(self, o, hace=0):
        return registrar(self.h, o, HOY - timedelta(days=hace))

    def pasado(self, precio, dias, **k):
        for d in range(1, dias + 1):
            self.ver(obs(precio=precio, **k), d)

    def evaluar(self, excluidos=()):
        return evaluar(self.h, self.mercado, HOY, list(excluidos))


class Referencia(Base):
    def test_mediana_de_30_dias(self):
        for d, p in enumerate([100000, 100000, 100000, 100000, 140000, 60000, 100000], 1):
            self.ver(obs(precio=p), d)
        self.ver(obs(precio=50000))
        [o] = self.evaluar()["ofertas"]
        self.assertEqual((o["referencia"]["valor"], o["referencia"]["fuente"], o["descuento_real"], o["oferta_real"]),
                         (100000, "historial", 50.0, True))

    def test_49_9_no_es_oferta_real(self):
        self.pasado(100000, 10)
        self.ver(obs(precio=50100))
        [o] = self.evaluar()["ofertas"]
        self.assertEqual((o["descuento_real"], o["oferta_real"]), (49.9, False))

    def test_se_publica_desde_25(self):
        self.pasado(100000, 10)
        self.ver(obs(precio=75000))
        r = self.evaluar()
        self.assertEqual((r["ofertas"][0]["descuento_real"], r["ofertas"][0]["oferta_real"]), (25.0, False))
        self.assertEqual(r["resumen"]["desde"], "2026-12-19")
        self.ver(obs(precio=75100))
        r = self.evaluar()
        self.assertEqual((r["ofertas"], r["resumen"]["filtrados"]["bajo_umbral"]), ([], 1))

    def test_el_precio_de_hoy_no_altera_su_referencia(self):
        self.pasado(100000, 7)
        self.ver(obs(precio=40000))
        self.ver(obs(precio=45000))
        [o] = self.evaluar()["ofertas"]
        self.assertEqual((o["precio"]["actual"], o["referencia"]["valor"], o["referencia"]["dias"]), (45000, 100000, 7))

    def test_primera_aparicion_usa_solotodo_sin_contar_la_propia_tienda(self):
        self.ver(obs("myshop", "SSD Kingston NV3", 34990, ELECTRONICA, solotodo_id=7))
        self.mercado[7] = {"5144": 34990, "12": 71990, "4": 75990}
        [o] = self.evaluar()["ofertas"]
        self.assertEqual((o["referencia"]["valor"], o["referencia"]["fuente"]), (71990, "solotodo"))
        self.assertIn("Bajo referencia SoloTodo", o["verificaciones"])

    def test_primera_aparicion_usa_mediana_de_otras_tiendas(self):
        self.ver(obs("silk", precio=30000))
        self.ver(obs("elite", "Giorgio Armani Code EDT 50ml", 70000))
        self.assertEqual(self.evaluar()["ofertas"], [])      # una sola tienda no basta
        self.ver(obs("zona", "Armani Code Eau de Toilette Hombre 50 ml", 80000))
        [o] = self.evaluar()["ofertas"]
        self.assertEqual((o["referencia"]["valor"], o["referencia"]["fuente"], o["tienda"]["id"]),
                         (75000, "otras_tiendas", "silk"))

    def test_no_compara_version_hombre_con_version_mujer(self):
        self.ver(obs("silk", "Versace Dylan Blue EDP Hombre 100 ml", 30000))
        self.ver(obs("elite", "Versace Dylan Blue EDP Mujer 100 ml", 80000))
        self.ver(obs("zona", "Versace Dylan Blue EDP Mujer 100ml", 80000))
        self.assertEqual(self.evaluar()["ofertas"], [])

    def test_un_vendedor_externo_no_sirve_de_referencia(self):
        self.ver(obs("silk", precio=30000))
        self.ver(obs("falabella", precio=90000, oficial=False))
        self.ver(obs("paris", precio=90000, oficial=None))
        self.assertEqual(self.evaluar()["ofertas"], [])

    def test_sin_referencia_no_se_cree_en_el_tachado(self):
        self.ver(obs(precio=20000, tachado=100000))
        r = self.evaluar()
        self.assertEqual((r["ofertas"], r["resumen"]["filtrados"]["sin_referencia"]), ([], 1))


class Inflados(Base):
    def test_oferta_falsa(self):
        self.pasado(80000, 20)
        self.ver(obs(precio=75000, tachado=190000))
        [o] = self.evaluar()["ofertas"]
        self.assertEqual((o["posible_inflado"], o["oferta_real"], o["descuento_anunciado"]), (True, False, 60.5))
        self.assertEqual(o["exceso_tachado"], 138)

    def test_limite_de_35_por_ciento(self):
        self.pasado(100000, 10)
        self.ver(obs(precio=40000, tachado=135000))
        self.assertFalse(self.evaluar()["ofertas"][0]["posible_inflado"])
        self.ver(obs(precio=40000, tachado=135001))
        [o] = self.evaluar()["ofertas"]
        self.assertEqual((o["posible_inflado"], o["oferta_real"]), (True, True))

    def test_subir_el_precio_antes_de_la_oferta_no_engana(self):
        for d in range(1, 31):
            self.ver(obs(precio=100000 if d <= 10 else 60000), d)
        self.ver(obs(precio=50000, tachado=100000))
        [o] = self.evaluar()["ofertas"]
        self.assertEqual((o["referencia"]["valor"], o["oferta_real"], o["posible_inflado"]), (60000, False, True))


class Reglas(Base):
    def test_exclusiones(self):
        casos = [("reacondicionado", obs(titulo="Notebook T480 Reacondicionado", categoria=ELECTRONICA)),
                 ("reacondicionado", obs(condicion="https://schema.org/RefurbishedCondition")),
                 ("formato", obs(titulo="Decant Armani Code EDT 5 ml")), ("formato", obs(titulo="Armani Code EDT 10 ml")),
                 ("sin_volumen", obs(titulo="Armani Code EDT")), ("sin_stock", obs(disponible=False))]
        for esperado, o in casos:
            self.assertEqual(excluir(o)[0], esperado, o.titulo)
        self.assertIsNone(excluir(obs()))
        self.assertIsNone(excluir(obs(titulo="Armani Code EDT 50 ml Tester")))

    def test_reacondicionado_va_al_contador(self):
        self.pasado(100000, 8)
        self.ver(obs(precio=40000))
        r = self.evaluar([{"motivo": "reacondicionado", "titulo": "x", "tienda": "SoloTodo", "detalle": ""}])
        self.assertEqual((r["resumen"]["filtrados"]["reacondicionado"], r["resumen"]["revisados"]), (1, 2))

    def test_precio_sin_fecha_no_se_publica_ni_sirve_de_referencia(self):
        """Caso real: Elite figuraba a $24.493 en una copia vieja y estaba a $12.990."""
        self.pasado(100000, 10)
        self.ver(obs(precio=30000, sin_fecha=True))
        r = self.evaluar()
        self.assertEqual((r["ofertas"], r["resumen"]["filtrados"]["sin_confirmar"]), ([], 1))
        self.assertEqual(r["resumen"]["por_tienda"], {"Silk Perfumes": {"sin_confirmar": 1}})
        for p in self.h["productos"].values():      # ayer se leyó una copia vieja: hoy no crea una oferta falsa
            p["obs"] = [{"f": (HOY - timedelta(days=1)).isoformat(), "p": 100000, "c": 1}]
        self.ver(obs(precio=30000))
        r = self.evaluar()
        self.assertEqual((r["ofertas"], r["resumen"]["filtrados"]["sin_referencia"]), ([], 1))

    def test_resumen_por_tienda(self):
        self.ver(obs())
        malos = [{"motivo": "sin_stock", "titulo": str(i), "tienda": "Elite Perfumes", "detalle": ""} for i in range(9)]
        r = evaluar(self.h, {}, HOY, malos, ["aviso"])["resumen"]
        self.assertEqual(r["por_tienda"], {"Elite Perfumes": {"sin_stock": 9}, "Silk Perfumes": {"leidos": 1}})
        self.assertEqual((len(r["ejemplos_filtrados"]), r["filtrados"]["sin_stock"], r["avisos"]), (3, 9, ["aviso"]))

    def test_un_precio_de_ayer_no_se_publica(self):
        self.pasado(100000, 10)
        self.ver(obs(precio=30000), 1)
        self.assertEqual(self.evaluar()["ofertas"], [])

    def test_etiqueta_minimo_dice_los_dias_que_hay(self):
        self.pasado(100000, 12)
        self.ver(obs(precio=40000))
        self.assertEqual(self.evaluar()["ofertas"][0]["verificaciones"], ["Mínimo 12 días"])

    def test_poda(self):
        self.ver(obs(titulo="Viejo EDP 50 ml"), 31)
        self.ver(obs(), 31)
        self.ver(obs(), 30)
        podar(self.h, HOY)
        self.assertEqual(list(self.h["productos"]), [id_producto(obs())])
        self.assertEqual(len(self.h["productos"][id_producto(obs())]["obs"]), 1)

    def test_ropa_solo_se_verifica_con_historial(self):
        self.pasado(74990, 9, tienda="kliper", titulo="Polera Lacoste", categoria=ROPA)
        self.ver(obs("kliper", "Polera Lacoste", 29990, ROPA, tachado=79990))
        [o] = self.evaluar()["ofertas"]
        self.assertEqual((o["oferta_real"], o["perfume"], o["posible_inflado"]), (True, None, False))


if __name__ == "__main__":
    unittest.main()
