"""Corrida completa con una red simulada: Tavily, tiendas y SoloTodo responden desde un diccionario."""
import json
import sys
import unittest
import urllib.error
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import update_deals as u  # noqa: E402
from tracker import config as c  # noqa: E402
from tracker.fuentes import SoloTodo, Tavily  # noqa: E402
from tracker.motor import evaluar, historial_vacio  # noqa: E402

HOY = date(2026, 12, 29)
SILK = "https://silkperfumes.cl/products/armani-code-edt-50-ml"
KLIPER = "https://www.kliper.cl/polera-lacoste-pima-th670923-lcca"


class Red:
    """Silk rechaza bots (429); Kliper permite leer; Tavily entrega el texto de Silk."""

    def __init__(self, estado_tavily=200):
        self.llamadas, self.estado = [], estado_tavily

    def __call__(self, url, *, datos=None, cabeceras=None, espera=0):
        self.llamadas.append((url, datos))
        if url.endswith("/robots.txt"):
            return "User-agent: *\nDisallow: /checkout"
        if url == Tavily.URL + "/search":
            if self.estado != 200:
                raise urllib.error.HTTPError(url, self.estado, "", {}, None)
            dominio = datos["include_domains"][0]
            if dominio == "silkperfumes.cl":
                return json.dumps({"results": [{"url": SILK, "title": "Armani Code", "raw_content":
                                                "Armani | SKU: ARM7\n\n-60%\n\n# Armani Code EDT 50 ml\n\n$30.000\n\n$75.000\n\nAgotado"}]})
            if dominio == "solotodo.cl":
                return json.dumps({"results": [{"url": "https://www.solotodo.cl/products/7-ssd", "raw_content": ""}]})
            return '{"results": []}'
        if url == Tavily.URL + "/extract":
            return json.dumps({"results": [{"url": x, "raw_content": "# Yara EDP 100 ml\n\n$19.990"} for x in datos["urls"]]})
        if "available_entities" in url:
            def e(tienda, precio, link, cond="New"):
                return {"name": "SSD Kingston NV3", "store": tienda, "external_url": link, "seller": None,
                        "condition": f"https://schema.org/{cond}Condition", "active_registry":
                        {"is_available": True, "offer_price": f"{precio}.00", "normal_price": f"{precio + 2000}.00"}}
            return json.dumps({"results": [{"product": {"id": 7, "name": "Kingston NV3", "category_id": 39, "picture_url": None},
                                            "entities": [e(5144, 34990, "https://myshop.cl/producto/ssd-nv3-p1"),
                                                         e(12, 71990, "https://www.pcfactory.cl/producto/9-ssd"),
                                                         e(4, 25000, "https://bip.cl/ssd-nv3-kingston_55", "Refurbished")]}]})
        if "publicapi.solotodo.com" in url:
            return '{"results": []}'
        if url == KLIPER:
            return ('<meta property="product:price:amount" content="29990"><h1>Polera Lacoste TH670923</h1>$29.990 $79.990 SKU')
        raise urllib.error.HTTPError(url, 429, "", {}, None)


def correr(red, historial=None, tope=30):
    h = historial or historial_vacio()
    x = u.Corrida(h, HOY, Tavily("clave", tope, red), SoloTodo(red, pausa=0), red)
    x.buscar()
    x.agregar_conocidos()
    x.leer()
    return x, evaluar(h, x.consultar_solotodo(), HOY, list(x.excluidos.values()))


class CorridaCompleta(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pausas = {k: t.pausa for k, t in c.TIENDAS.items()}
        for t in c.TIENDAS.values():
            object.__setattr__(t, "pausa", 0)

    @classmethod
    def tearDownClass(cls):
        for k, t in c.TIENDAS.items():
            object.__setattr__(t, "pausa", cls.pausas[k])

    def historial_kliper(self):
        return {**historial_vacio(), "productos": {"kliper-x": {
            "tienda": "kliper", "url": KLIPER, "titulo": "Polera", "categoria": c.ROPA, "oficial": True, "clave": None,
            "obs": [{"f": (HOY - timedelta(days=d)).isoformat(), "p": 74990} for d in range(9, 0, -1)]}}}

    def test_de_la_busqueda_a_las_ofertas(self):
        red = Red()
        x, r = correr(red)
        tiendas = {p["tienda"] for p in x.h["productos"].values()}
        self.assertEqual(tiendas, {"silk", "myshop", "pcfactory"})
        [o] = r["ofertas"]
        self.assertEqual((o["tienda"]["id"], o["precio"], o["oferta_real"]),
                         ("myshop", {"actual": 34990, "medio": "transferencia", "tarjeta": 36990, "tachado": None}, True))
        self.assertEqual(r["resumen"]["filtrados"]["reacondicionado"], 1)      # la oferta de Bip en SoloTodo
        self.assertEqual(r["resumen"]["filtrados"]["sin_referencia"], 1)       # Silk, visto por primera vez

    def test_tienda_que_rechaza_se_intenta_una_sola_vez(self):
        red = Red()
        h = historial_vacio()
        for i in range(5):
            h["productos"][f"silk-{i}"] = {"tienda": "silk", "url": f"https://silkperfumes.cl/products/yara-{i}", "titulo": "Yara",
                                           "categoria": c.PERFUMES, "obs": [{"f": "2026-12-28", "p": 20000}]}
        correr(red, h)
        directas = [l for l, _ in red.llamadas if l.startswith("https://silkperfumes.cl/products/")]
        self.assertEqual(len(directas), 1)
        extraidas = [d["urls"] for l, d in red.llamadas if l.endswith("/extract")]
        self.assertEqual(sum(map(len, extraidas)), 5)

    def test_relee_productos_conocidos_y_suma_historial(self):
        x, r = correr(Red(), self.historial_kliper())
        kliper = [p for p in x.h["productos"].values() if p["tienda"] == "kliper"]
        self.assertTrue(any(p["obs"][-1] == {"f": HOY.isoformat(), "p": 29990, "l": 79990} for p in kliper))

    def test_lo_nuevo_no_desplaza_a_lo_ya_seguido(self):
        h = historial_vacio()
        for i in range(200):
            h["productos"][f"myshop-{i}"] = {"tienda": "myshop", "url": f"https://myshop.cl/producto/viejo-p{i}", "categoria":
                                             c.ELECTRONICA, "obs": [{"f": f"2026-12-{10 + i % 19}", "p": 20000}]}
        x = u.Corrida(h, HOY, None, SoloTodo(Red(), pausa=0), Red())
        for i in range(500, 700):       # descubiertos hoy, antes de cargar los conocidos
            x._anotar(c.TIENDAS["myshop"], f"https://myshop.cl/producto/nuevo-p{i}", c.ELECTRONICA)
        x.agregar_conocidos()
        cola = [url for _, (url, _) in x._cola(c.TIENDAS["myshop"])][:c.MAX_FICHAS_POR_TIENDA]
        self.assertEqual((sum("viejo" in url for url in cola), sum("nuevo" in url for url in cola)), (90, 30))
        fechas = [h["productos"][f"myshop-{url.rsplit('p', 1)[1]}"]["obs"][0]["f"] for url in cola if "viejo" in url]
        self.assertEqual(fechas, sorted(fechas))
        self.assertEqual(len(x._cola(c.TIENDAS["myshop"])), 400)

    def test_solotodo_corrige_una_copia_vieja_de_tavily(self):
        """Caso real: el 29-12 Tavily entregó $89.990 para un perfume que Ripley vendía a $137.990."""
        ripley, u_ripley = c.TIENDAS["ripley"], "https://simple.ripley.cl/notebook-prueba-2000400203573p"
        def leido(precio, tachado=None, **k):
            return u.Observacion("ripley", ripley.identificar(u_ripley), u_ripley, "Notebook prueba 16 GB",
                                 c.ELECTRONICA, precio, tachado=tachado, oficial=True, **k)
        x = u.Corrida(historial_vacio(), HOY, None, None)
        dia = lambda: [p["obs"] for p in x.h["productos"].values()]  # noqa: E731
        x._registrar([leido(89990, 165990)], tavily=True)
        x._registrar([leido(137990, solotodo_id=5)], corrige=True)
        self.assertEqual(dia(), [[{"f": HOY.isoformat(), "p": 137990}]])
        # Si coinciden, queda confirmado.
        x = u.Corrida(historial_vacio(), HOY, None, None)
        x._registrar([leido(89990, 165990, sin_fecha=True)], tavily=True)
        self.assertEqual(dia()[0][0]["c"], 1)
        x._registrar([leido(89990)], corrige=True)
        self.assertNotIn("c", dia()[0][0])
        # Se conserva el tachado; una lectura directa de la tienda no se toca.
        x = u.Corrida(historial_vacio(), HOY, None, None)
        x._registrar([leido(89990, 165990)], tavily=True)
        x._registrar([leido(89990)], corrige=True)
        self.assertEqual(dia()[0][0]["l"], 165990)
        x = u.Corrida(historial_vacio(), HOY, None, None)
        x._registrar([leido(89990)])
        x._registrar([leido(137990)], corrige=True)
        self.assertEqual(dia()[0][0]["p"], 89990)
        # Si SoloTodo sabe que es reacondicionado, sale aunque Tavily no lo dijera.
        x = u.Corrida(historial_vacio(), HOY, None, None)
        x._registrar([leido(89990)], tavily=True)
        x._registrar([leido(89990, condicion="https://schema.org/RefurbishedCondition")], corrige=True)
        self.assertEqual((dia(), [e["motivo"] for e in x.excluidos.values()], x.vistos_hoy), ([], ["reacondicionado"], set()))

    def test_ficha_ilegible_deja_una_muestra(self):
        x = u.Corrida(historial_vacio(), HOY, Tavily("clave", 30, lambda *a, **k: json.dumps(
            {"results": [{"url": SILK, "raw_content": "# Armani Code EDT 50 ml\n\nSin precio visible"}]})), None)
        x._extraer([(c.TIENDAS["silk"], SILK, c.PERFUMES)])
        r = evaluar(x.h, {}, HOY, list(x.excluidos.values()))["resumen"]
        self.assertEqual(r["filtrados"]["ilegible"], 1)
        self.assertIn("Sin precio visible", r["ejemplos_filtrados"][0]["muestra"])

    def test_respeta_el_tope_de_creditos(self):
        red = Red()
        x, _ = correr(red, tope=5)
        self.assertLessEqual(x.tavily.creditos, 5)
        self.assertEqual(sum(l.endswith("/search") for l, _ in red.llamadas), 5)
        self.assertTrue(x.avisos)

    def test_clave_invalida_no_rompe_la_corrida(self):
        x, _ = correr(Red(estado_tavily=401), self.historial_kliper())
        self.assertIn("clave inválida", x.avisos[0])
        self.assertTrue(x.vistos_hoy)

    def test_presupuesto_mensual_cabe_en_el_plan_gratis(self):
        self.assertLessEqual(c.CREDITOS_DIARIOS * 31, 1000)
        for n in range(40):
            plan = u.plan_busquedas(HOY + timedelta(days=n))
            self.assertEqual(len(plan), c.BUSQUEDAS_DIARIAS)
        usadas = {t for n in range(40) for t in u.plan_busquedas(HOY + timedelta(days=n))}
        todas = {(t, cat, q) for t, cat, qs in c.BUSQUEDAS_FIJAS + c.BUSQUEDAS_ROTATIVAS for q in qs}
        self.assertEqual(usadas, todas)


if __name__ == "__main__":
    unittest.main()
