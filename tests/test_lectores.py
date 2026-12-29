import html
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from tracker.config import ELECTRONICA, PERFUMES, ROPA, TIENDAS  # noqa: E402
from tracker.lectores import (a_clp, enlaces_a_fichas, leer_html, leer_markdown, leer_solotodo, leer_vtex,  # noqa: E402
                              tienda_de_url)


def pagina(cuerpo, ld=None, cabeza=""):
    s = f'<script type="application/ld+json">{json.dumps(ld)}</script>' if ld else ""
    return f"<html><head>{cabeza}{s}</head><body>{cuerpo}</body></html>"


def producto(nombre, *precios, stock="InStock", **extra):
    return {"@type": "Product", "name": nombre, "offers": [
        {"@type": "Offer", "price": p, "availability": f"https://schema.org/{stock}"} for p in precios], **extra}


class Montos(unittest.TestCase):
    def test_formatos(self):
        for v, n in (("$59.990", 59990), ("$ 1.259.990", 1259990), ("59990.00", 59990), (59990.0, 59990),
                     ("59,990", 59990), ("0.00", None), ("$459.00", None), (None, None), ("sin precio", None)):
            self.assertEqual(a_clp(v), n, v)


class Html(unittest.TestCase):
    """Textos copiados de la estructura real de cada tienda (diciembre 2026)."""

    def test_myshop_transferencia_y_otros_medios(self):
        u = "https://myshop.cl/producto/seagate-expansion-2-tb--p28378"
        [o] = leer_html(TIENDAS["myshop"], u, pagina(
            "<h1>Disco Externo 2 TB</h1><p>$153.990 14% OFF $179.990 Efectivo o transferencia · $162.459 con otros medios "
            "de pago 14% OFF Disponible</p>", producto("Disco Externo 2 TB", 153990)), ELECTRONICA)
        self.assertEqual((o.precio, o.precio_tarjeta, o.tachado, o.dual), (153990, 162459, 179990, True))

    def test_bip_ignora_precios_comentados(self):
        u = "https://bip.cl/cable-extension-usb-20-18m-0150026_11127"
        [o] = leer_html(TIENDAS["bip"], u, pagina(
            "<h1>Cable USB</h1>Precio Efectivo / Transferencia <b>$11.990</b> <!-- <s>$45.900</s> 55% off --> "
            "Otros Medio Pago <b>$12.352</b> <!-- <s>$45.900</s> --> Disponibilidad"), ELECTRONICA)
        self.assertEqual((o.precio, o.precio_tarjeta, o.tachado), (11990, 12352, None))

    def test_magento_tachado_junto_al_precio(self):
        u = "https://www.kliper.cl/camisa-oxford-de-corte-regular-ch191123-ldhi"
        [o] = leer_html(TIENDAS["kliper"], u, pagina(
            "DESPACHO GRATIS POR COMPRAS SOBRE $80.000 <h1>Camisa Oxford</h1> $59.994 $99.990 SKU CH191123",
            cabeza='<meta property="product:price:amount" content="59994"/>'), ROPA)
        self.assertEqual((o.titulo, o.precio, o.tachado, o.precio_tarjeta), ("Camisa Oxford", 59994, 99990, None))

    def test_carrusel_previo_con_el_mismo_precio(self):
        def caja(final, anterior):
            return (f'<span data-price-amount="{final}" data-price-type="finalPrice">${final // 1000}.{final % 1000:03}</span>'
                    f'<span data-price-amount="{anterior}" data-price-type="oldPrice">${anterior // 1000}.{anterior % 1000:03}</span>')
        u = "https://www.surprice.cl/polera-pique-hombre-tskoss26-m01-ko059"
        [o] = leer_html(TIENDAS["surprice"], u, pagina(
            f"Sugeridos: Otra polera {caja(8990, 14990)} Agregar <h1>Polera piqué hombre</h1>{caja(8990, 19990)} Agregar",
            cabeza='<meta property="product:price:amount" content="8990"/>'), ROPA)
        self.assertEqual((o.precio, o.tachado), (8990, 19990))

    def test_paris_dos_ofertas_y_vendedor(self):
        u = "https://www.paris.cl/zapatilla-urbana-hombre-341760.html"
        [o] = leer_html(TIENDAS["paris"], u, pagina(
            "Zapatilla Vendido por Paris SKU 341760002 49% $27.990 $54.990 Talla", producto("Zapatilla", 54990, 27990)), ROPA)
        self.assertEqual((o.precio, o.tachado, o.oficial), (27990, 54990, True))
        [o] = leer_html(TIENDAS["paris"], u, pagina(
            "Zapatilla Vendido por Zapatos Sur SKU 1 $27.990", producto("Zapatilla", 27990)), ROPA)
        self.assertEqual((o.vendedor, o.oficial), ("Zapatos Sur", False))

    def test_woocommerce_un_precio_por_formato(self):
        variantes = [{"variation_id": 1, "attributes": {"a": "botella-100-ml"}, "display_price": 60000,
                      "display_regular_price": 77000, "is_in_stock": True},
                     {"variation_id": 2, "attributes": {"a": "decant-5-ml"}, "display_price": 6500,
                      "display_regular_price": 6500, "is_in_stock": True}]
        u = "https://www.zonaperfumes.cl/perfume-versace-dylan-blue-edp-mujer/"
        obs = leer_html(TIENDAS["zona"], u, pagina(
            f'<form data-product_variations="{html.escape(json.dumps(variantes))}"></form>Precio oferta pago por '
            "transferencia $60.000 Precio normal pago con tarjetas: $63.000", producto("Perfume Dylan Blue EDP Mujer", 60000)),
            PERFUMES)
        self.assertEqual([(o.titulo, o.precio, o.tachado) for o in obs],
                         [("Perfume Dylan Blue EDP Mujer botella 100 ml", 60000, 77000),
                          ("Perfume Dylan Blue EDP Mujer decant 5 ml", 6500, None)])
        self.assertEqual(obs[0].precio_tarjeta, 63000)

    def test_sin_stock(self):
        [o] = leer_html(TIENDAS["silk"], "https://silkperfumes.cl/products/yara-edp-100-ml",
                        pagina("Yara $19.990", producto("Yara EDP 100 ml", "19990.00", stock="OutOfStock")), PERFUMES)
        self.assertFalse(o.disponible)

    def test_cuotas_y_productos_relacionados_no_cuentan(self):
        [o] = leer_html(TIENDAS["silk"], "https://silkperfumes.cl/products/yara-edp-100-ml", pagina(
            "Yara EDP $19.990 6 cuotas de $3.332 sin interés " + "texto " * 40 + "También te puede gustar $89.990 $129.990",
            producto("Yara EDP 100 ml", "19990.00")), PERFUMES)
        self.assertEqual((o.precio, o.tachado), (19990, None))


class OtrasFuentes(unittest.TestCase):
    def test_markdown_de_tavily(self):
        u = "https://www.falabella.com/falabella-cl/product/80734737/perfume"
        md = ("Envío gratis sobre $19.990\n\n# Perfume Good Girl EDP 80 ml\n\nVendido por **Perfumes Sur**\n\n$ 74.990\n\n"
              "$ 189.990\n\nAgregar al carro\n\n" + "relleno " * 40 + "[Otro](https://x.cl) $ 9.990")
        [o] = leer_markdown(TIENDAS["falabella"], u, "x", md, PERFUMES)
        self.assertEqual((o.titulo, o.precio, o.tachado, o.vendedor, o.oficial),
                         ("Perfume Good Girl EDP 80 ml", 74990, 189990, "Perfumes Sur", False))

    def test_markdown_sin_precio_no_inventa(self):
        u = "https://www.falabella.com/falabella-cl/product/1/x"
        self.assertEqual(leer_markdown(TIENDAS["falabella"], u, "x", "# Perfume\n\nSin precio", PERFUMES), [])

    def test_vtex(self):
        cuerpo = json.dumps([{"productName": "Cooler 29 L", "items": [{"images": [{"imageUrl": "https://i/1.jpg"}], "sellers": [
            {"commertialOffer": {"Price": 79990.0, "ListPrice": 116990.0, "AvailableQuantity": 1}}]}]}])
        [o] = leer_vtex(TIENDAS["casaroyal"], "https://www.casaroyal.cl/cooler-29-litros/p", cuerpo, ELECTRONICA)
        self.assertEqual((o.precio, o.tachado, o.disponible), (79990, 116990, True))

    def test_solotodo(self):
        def e(tienda, oferta, normal, url, cond="New", **k):
            return {"name": "SSD 1TB", "store": tienda, "external_url": url, "seller": None,
                    "condition": f"https://schema.org/{cond}Condition",
                    "active_registry": {"is_available": True, "offer_price": oferta, "normal_price": normal, **k}}
        obs, minimos = leer_solotodo({"product": {"id": 7, "name": "Kingston NV3", "picture_url": None}, "entities": [
            e(5144, "34990.00", "36890.00", "https://myshop.cl/producto/ssd-kingston-nv3-p1"),
            e(12, "71990.00", "74990.00", "https://www.pcfactory.cl/producto/123-ssd"),
            e(999, "20000.00", "20000.00", "https://otra.cl/x", cond="Refurbished"),
            e(193, "0.00", "0.00", "https://claro.cl", cell_monthly_payment="28000.00")]}, ELECTRONICA)
        self.assertEqual(minimos, {"5144": 34990, "12": 71990})
        self.assertEqual([(o.tienda, o.precio, o.precio_tarjeta) for o in obs],
                         [("myshop", 34990, 36890), ("pcfactory", 71990, 74990)])

    def test_enlaces_de_un_listado(self):
        md = ("[A](https://silkperfumes.cl/collections/sale/products/yara-edp-100-ml?variant=1) "
              "[B](https://silkperfumes.cl/products/yara-edp-100-ml) [C](https://otra.cl/products/x) "
              "[D](https://silkperfumes.cl/collections/sale)")
        self.assertEqual(enlaces_a_fichas(TIENDAS["silk"], "https://silkperfumes.cl/", md),
                         ["https://silkperfumes.cl/collections/sale/products/yara-edp-100-ml"])

    def test_dominio_parecido_no_es_la_tienda(self):
        self.assertIsNone(tienda_de_url("https://falabella.com.ofertas.xyz/falabella-cl/product/1/x"))
        self.assertIsNone(tienda_de_url("https://notparis.cl/x-123456.html"))
        self.assertEqual(tienda_de_url("https://www.paris.cl/x-123456.html").id, "paris")


if __name__ == "__main__":
    unittest.main()
