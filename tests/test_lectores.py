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

    def test_agotado_oculto_de_shopify(self):
        """Texto real de Silk Perfumes con el producto disponible."""
        u = "https://silkperfumes.cl/products/lattafa-khamrah-edp-100ml"
        oculto = ("\n\n$26.990 $59.390\n\nPrecio unitario / Agotado\n\n4 reseñas\n\nLattafa Khamrah EDP 100 ml está agotado y se "
                  "enviará tan pronto como vuelva a estar disponible.\n\n")
        [o] = leer_markdown(TIENDAS["silk"], u, "", f"# Lattafa Khamrah EDP 100 ml{oculto}Agregar al carrito", PERFUMES)
        self.assertEqual((o.precio, o.tachado, o.disponible), (26990, 59390, True))
        # Tavily omite los botones: queda la etiqueta entre el SKU y el título.
        for etiqueta, esperado in (("-55%", True), ("Agotado\n\n-55%", False), ("", None)):
            md = f"Lattafa | SKU: LTTF28\n\n{etiqueta}\n\n# Lattafa Khamrah EDP 100 ml{oculto}Envío a Domicilio"
            [o] = leer_markdown(TIENDAS["silk"], u, "", md, PERFUMES)
            self.assertIs(o.disponible, esperado, etiqueta)
        [o] = leer_markdown(TIENDAS["silk"], u, "", f"# Lattafa Khamrah EDP 100 ml{oculto}Envío", PERFUMES)
        self.assertIsNone(o.disponible)

    def test_etiquetas_de_elite(self):
        u = "https://www.eliteperfumes.cl/products/lattafa-asad-hombre-edp-100-ml-h"
        resto = "Lattafa Asad EDP 100 ML (H)\n\nPrecio de venta $22.890 Precio normal $49.990\n\nPrecio unitario\n\nAgotado\n\nCant."
        for etiqueta, esperado in (("Restock 54% OFF ★★★★★ (396)", True), ("Agotado 26% OFF ★★★★★ (1)", False)):
            [o] = leer_markdown(TIENDAS["elite"], u, "", f"Lattafa | SKU: 6291108735411 {etiqueta}\n\n# {resto}", PERFUMES)
            self.assertIs(o.disponible, esperado, etiqueta)

    def test_stock_de_perfumisimo_y_dperfumes(self):
        perfumisimo = "https://perfumisimo.cl/products/afnan-9am-dive-edp-100ml-hombre"
        dperfumes = "https://dperfumes.cl/valentina-edp-80-ml-valentino/"
        for tienda, u, texto, esperado in (
                ("perfumisimo", perfumisimo, "Precio: Precio de venta$ 35.900 / Stock: Solo quedan 13 unidades Cantidad:", True),
                ("perfumisimo", perfumisimo, "Precio: Precio de venta$ 35.900 / Stock: Disponibles (23 unidades), listas", True),
                ("perfumisimo", perfumisimo, "Precio: Precio de venta$ 35.900 / Stock: Agotado Cantidad: Retiro no disponible", False),
                ("dperfumes", dperfumes, "$164.000 $123.000 Disponible a pedido (+7 días) Stock tienda física Agotado", True),
                ("dperfumes", dperfumes, "$164.000 $123.000 Stock tienda física Agotado ¡Último disponible!", True),
                ("dperfumes", dperfumes, "$164.000 $123.000 Agotado Avísame", False)):
            [o] = leer_markdown(TIENDAS[tienda], u, "", f"# Perfume de prueba EDP 100 ml\n\n{texto}", PERFUMES)
            self.assertIs(o.disponible, esperado, texto)

    def test_a_pedido_se_puede_comprar(self):
        u = "https://dperfumes.cl/valentina-edp-80-ml-valentino/"
        for estado, esperado in (("BackOrder", True), ("OutOfStock", False)):
            p = pagina("$164.000 $123.000", producto("Valentina Eau de Parfum 80 ml - Valentino", 123000)).replace("InStock", estado)
            self.assertIn(estado, p)
            [o] = leer_html(TIENDAS["dperfumes"], u, p, PERFUMES)
            self.assertEqual(o.disponible, esperado)

    def test_ripley_no_lee_productos_patrocinados(self):
        u = "https://simple.ripley.cl/chaqueta-hombre-jack-jones-acolchada-2000405419283"
        ajeno = "[PANTUFLAS HOMBRE $9.990 $5.990](https://simple.ripley.cl/pantuflas-hombre-2000377777777p)\n\n$9.990\n\n$5.990"
        propio = "Vendido por: Ripley\n\nNormal\n\n$49.990\n\nInternet\n\n$14.990\n\n-70%\n\nT. Crédito\n\n{}\n\n"
        titulo = "# CHAQUETA HOMBRE JACK & JONES ACOLCHADA\n\n"
        self.assertEqual(leer_markdown(TIENDAS["ripley"], u, "", titulo + ajeno, ROPA), [])
        self.assertEqual(leer_markdown(TIENDAS["ripley"], u, "", titulo + "Patrocinado\n\n$9.990 $5.990", ROPA), [])
        [o] = leer_markdown(TIENDAS["ripley"], u, "", titulo + propio.format("$14.990") + ajeno, ROPA)
        self.assertEqual((o.precio, o.precio_tarjeta, o.tachado, o.oficial), (14990, None, 49990, True))
        [o] = leer_markdown(TIENDAS["ripley"], u, "", titulo + propio.format("$12.990") + ajeno, ROPA)
        self.assertEqual((o.precio, o.precio_tarjeta, o.tachado, o.dual), (12990, 14990, 49990, True))

    def test_fichas_reales_de_elite_y_ripley(self):
        """Estructura copiada de las páginas del 29-12-2026."""
        [o] = leer_markdown(TIENDAS["elite"], "https://www.eliteperfumes.cl/products/lattafa-asad-hombre-edp-100-ml-h", "", (
            "# Lattafa Asad EDP 100 ML (H)\n\n Precio de venta $22.890    Precio normal $49.990   \n\nPrecio unitario \n\n Agotado \n\n"
            "[4,6 reseñas](https://www.eliteperfumes.cl/products/lattafa-asad-hombre-edp-100-ml-h#r)\n\n Cant. \n\nAgregar al Carrito\n\n"
            "bodega testers outlet: 2"), PERFUMES)
        self.assertEqual((o.precio, o.tachado, o.disponible), (22890, 49990, True))
        for unidad in ("$299.833", "$59.990"):
            [o] = leer_markdown(TIENDAS["ripley"], "https://simple.ripley.cl/perfume-etienne-aura-mujer-edp-100-ml-2000398315425p", "", (
                "# PERFUME ETIENNE AURA MUJER EDP 100 ML\n\nVendido por: Ripley\n\nInternet\n$17.990\n\nT. Crédito\n\n$14.390-20%\n\n"
                f"Solicítala ahora\n\nPrecio por 100 Gramos {unidad}\n\nComprar ahora\n\n[OTRO EDT 100ML $39.990$31.990$27.990 Patrocinado]"
                "(https://simple.ripley.cl/big-pony-no-2-mpm10003330446)"), PERFUMES)
            self.assertEqual((o.precio, o.precio_tarjeta, o.tachado, o.dual), (14390, 17990, None, True))

    def test_zona_usa_la_botella_y_no_el_decant(self):
        u = "https://www.zonaperfumes.cl/perfume-creed-aventus-edp-hombre/"
        md = ("# Perfume Creed Aventus EDP Hombre\n\nPrecio oferta pago por transferencia Desde $21.500\n\nPruébalo en decant desde $21.500\n\n"
              "**3 ml** $21.500 $7.167/ml\n\n**15 ml** $83.000 $5.533/ml\n\n**Botella 100 ml** {}\n\nAgregar al carrito")
        [o] = leer_markdown(TIENDAS["zona"], u, "", md.format("$399.000"), PERFUMES)
        self.assertEqual((o.titulo, o.precio, o.disponible), ("Perfume Creed Aventus EDP Hombre botella 100 ml", 399000, True))
        [o] = leer_markdown(TIENDAS["zona"], u, "", md.format("Sin stock por ahora · Avísame"), PERFUMES)
        self.assertFalse(o.disponible)
        self.assertEqual(leer_markdown(TIENDAS["zona"], u, "", md.split("**Botella")[0], PERFUMES), [])
        # Nombrar la botella sin precio ni stock (pasa en el menú de otro producto) no dice nada de esta.
        self.assertEqual(leer_markdown(TIENDAS["zona"], u, "", md.format("Tester Perfume Burberry Her EDP Mujer"), PERFUMES), [])

    def test_titulo_sin_el_nombre_de_la_tienda(self):
        u = "https://dperfumes.cl/boss-bottled-infinite-edp-100-ml-hugo-boss/"
        [o] = leer_html(TIENDAS["dperfumes"], u, pagina(
            "$132.000 $92.400", producto("Boss Bottled Infinite Eau de Parfum 100 ml - Hugo Boss - Dperfumes.cl", 92400)), PERFUMES)
        self.assertEqual(o.titulo, "Boss Bottled Infinite Eau de Parfum 100 ml - Hugo Boss")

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
