"""Configuración: tiendas, búsquedas y umbrales. Es el único archivo que hay que
tocar para agregar una tienda, cambiar una consulta o ajustar una regla."""
from __future__ import annotations

import re
from dataclasses import dataclass

# --- Reglas del motor antifraude -------------------------------------------
DIAS_HISTORIAL = 30          # ventana de la mediana histórica
MIN_DIAS_HISTORIAL = 7       # con menos días manda la referencia de mercado, si existe
MIN_OTRAS_TIENDAS = 2        # una sola tienda "de comparación" también podría estar inflada
DIAS_VIGENCIA_COMPARACION = 7  # antigüedad máxima del precio de otra tienda para comparar
UMBRAL_OFERTA_REAL = 50.0    # % para «Súper ofertas» y la etiqueta "Oferta Real ≥50%"
UMBRAL_PUBLICACION = 25.0    # % mínimo que llega a deals.json (sección «Ofertas»)
ANUNCIO_MINIMO = 40.0        # % que debe prometer una tienda para mostrar su tachado inflado
EXCESO_TACHADO = 1.35        # tachado > referencia × 1,35 → "Posible precio inflado"
ML_MINIMO = 15               # bajo esto es decant/miniatura aunque el título no lo diga

# --- Presupuesto Tavily (plan gratis: 1.000 créditos al mes) ----------------
CREDITOS_DIARIOS = 30        # 31 días × 30 = 930
BUSQUEDAS_DIARIAS = 16       # 1 crédito cada una; el resto se usa en Extract (5 URL = 1 crédito)
HORAS_FRESCURA = 3           # Tavily solo puede entregar copias de las últimas 3 h (no cuesta más)

# --- Lectura directa --------------------------------------------------------
USER_AGENT = "TrackerPreciosChile/1.0 (comparador personal; respeta robots.txt)"
PAUSA_SEGUNDOS = 1.0
SEGUNDOS_POR_TIENDA = 240
MAX_FICHAS_POR_TIENDA = 120
PARTE_CONOCIDOS = 0.75       # del cupo diario de cada tienda, lo reservado a productos ya seguidos

PERFUMES, ELECTRONICA, ROPA = "perfumes", "electronica", "ropa"


@dataclass(frozen=True)
class Tienda:
    id: str
    nombre: str
    dominio: str
    rubros: tuple[str, ...]
    ficha: str                      # regex de URL de producto; el grupo 1 identifica la ficha
    lector: str = "html"            # html | vtex | tavily (la tienda rechaza bots)
    medio: str = "unico"            # qué significa su precio más bajo:
                                    # unico | transferencia | tarjeta_tienda
    marketplace: bool = False
    pausa: float = PAUSA_SEGUNDOS
    solotodo: tuple[int, ...] = ()  # ids de la tienda en SoloTodo
    solotodo_terceros: tuple[int, ...] = ()

    def identificar(self, url: str) -> str | None:
        """Identificador estable de la ficha, o None si la URL no es un producto."""
        m = re.search(self.ficha, url, re.I)
        return m.group(1).lower() if m else None


_SHOPIFY = r"/products/([^/?#]+)"
_WOO = (r"^https?://[^/]+/((?!categoria|marca|tienda|blog|carrito|contacto|politica|"
        r"preguntas|mi-cuenta|wp-|nosotros|envio)[a-z0-9-]{12,})/?(?:[?#]|$)")
_MAGENTO = r"^https?://[^/]+/((?=[^/?#]*\d)[a-z0-9-]{15,}?)(?:\.html)?/?(?:[?#]|$)"

TIENDAS: dict[str, Tienda] = {t.id: t for t in [
    # Perfumes (prioridad 1)
    Tienda("silk", "Silk Perfumes", "silkperfumes.cl", (PERFUMES,), _SHOPIFY),
    Tienda("elite", "Elite Perfumes", "eliteperfumes.cl", (PERFUMES,), _SHOPIFY),
    Tienda("zona", "Zona Perfumes", "zonaperfumes.cl", (PERFUMES,), _WOO, medio="transferencia"),
    Tienda("dperfumes", "Dperfumes", "dperfumes.cl", (PERFUMES,), _WOO),
    Tienda("perfumisimo", "Perfumisimo", "perfumisimo.cl", (PERFUMES,), _SHOPIFY),
    # Multitiendas
    Tienda("falabella", "Falabella", "falabella.com", (PERFUMES, ROPA, ELECTRONICA),
           r"/falabella-cl/product/(\d+)", lector="tavily", medio="tarjeta_tienda",
           marketplace=True, solotodo=(9,), solotodo_terceros=(8147,)),
    Tienda("paris", "Paris", "paris.cl", (PERFUMES, ROPA, ELECTRONICA),
           r"-([a-z0-9]{6,})\.html", medio="tarjeta_tienda", marketplace=True,
           solotodo=(11,), solotodo_terceros=(8148,)),
    Tienda("ripley", "Ripley", "simple.ripley.cl", (PERFUMES, ROPA, ELECTRONICA),
           r"-((?:mpm)?\d{8,})p?(?:[?#]|$)", lector="tavily", medio="tarjeta_tienda",
           marketplace=True, solotodo=(18,), solotodo_terceros=(8510,)),
    # Ropa y calzado
    Tienda("kliper", "Kliper", "kliper.cl", (ROPA,), _MAGENTO, pausa=3.0),
    Tienda("surprice", "Surprice", "surprice.cl", (ROPA,), _MAGENTO, pausa=3.0),
    Tienda("adidas", "adidas", "adidas.cl", (ROPA,), r"/([a-z0-9]{6})\.html", lector="tavily"),
    Tienda("hm", "H&M", "cl.hm.com", (ROPA,), r"^https?://[^/]+/([^/?#]+)/p(?:[?#]|$)", lector="vtex"),
    Tienda("zara", "Zara", "zara.com", (ROPA,), r"/cl/.*-p(\d{6,})\.html", lector="tavily"),
    # Electrónica y computación
    Tienda("pcfactory", "PC Factory", "pcfactory.cl", (ELECTRONICA,), r"/producto/(\d+)",
           lector="tavily", medio="transferencia", solotodo=(12,)),
    Tienda("myshop", "MyShop", "myshop.cl", (ELECTRONICA,), r"/producto/.+-(p\d+)",
           medio="transferencia", solotodo=(5144,)),
    Tienda("bip", "Bip", "bip.cl", (ELECTRONICA,), r"^https?://[^/]+/[a-z0-9-]+_(\d+)(?:[?#]|$)",
           medio="transferencia", solotodo=(4,)),
    Tienda("pcexpress", "PC Express", "tienda.pc-express.cl", (ELECTRONICA,),
           r"[?&]product_id=(\d+)", medio="transferencia", solotodo=(34,)),
    Tienda("casaroyal", "Casa Royal", "casaroyal.cl", (ELECTRONICA,),
           r"^https?://[^/]+/([^/?#]+)/p(?:[?#]|$)", lector="vtex", solotodo=(201,)),
    Tienda("bestmart", "Bestmart", "bestmart.cl", (ELECTRONICA,), _SHOPIFY),
]}
# Johnson no aparece: johnson.cl ya no responde como tienda propia (se integró a Paris).

SOLOTODO_DOMINIO = "solotodo.cl"
SOLOTODO_API = "https://publicapi.solotodo.com"
SOLOTODO_PERFUMES = 780
# Se excluyen planes de celular (20) y las categorías fuera de electrónica.
SOLOTODO_ELECTRONICA = frozenset({1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 16, 25, 28, 29, 30, 31,
                                  33, 37, 39, 40, 41, 42, 48, 50, 53, 54})

# --- Búsquedas --------------------------------------------------------------
# "fija" se ejecuta todos los días; "rotativa" se reparte entre los cupos que quedan.
# De cada lista de términos se usa uno por día, en orden.
BUSQUEDAS_FIJAS = [
    ("silk", PERFUMES, ["perfume oferta edp 100 ml", "perfume hombre edt descuento",
                        "perfume mujer edp liquidación", "perfume árabe lattafa armaf"]),
    ("elite", PERFUMES, ["perfume oferta edp 100 ml", "perfume mujer edp descuento",
                         "perfume hombre edt liquidación", "perfume tester"]),
    ("zona", PERFUMES, ["perfume nicho botella 100 ml oferta", "extrait de parfum botella",
                        "perfume hombre edp botella", "perfume mujer edp botella"]),
    ("dperfumes", PERFUMES, ["eau de parfum 100 ml oferta", "eau de toilette 100 ml descuento"]),
    ("perfumisimo", PERFUMES, ["perfume edp 100 ml oferta", "perfume edt hombre descuento",
                               "perfume unisex árabe edp"]),
    ("falabella", PERFUMES, ["perfume edp 100 ml oferta", "perfume hombre edt 100 ml descuento"]),
    ("solotodo", ELECTRONICA, ["notebook oferta", "monitor gamer", "ssd nvme 1tb", "tarjeta de video rtx",
                               "audífonos inalámbricos", "smart tv 55", "celular samsung galaxy",
                               "tablet", "teclado mecánico gamer", "procesador ryzen"]),
    ("solotodo", PERFUMES, ["perfume eau de parfum 100 ml", "perfume eau de toilette 100 ml"]),
]
BUSQUEDAS_ROTATIVAS = [
    ("kliper", ROPA, ["polera hombre sale", "zapatillas mujer sale", "chaqueta sale", "polerón sale"]),
    ("myshop", ELECTRONICA, ["liquidación notebook monitor", "oferta ssd tarjeta de video"]),
    ("surprice", ROPA, ["parka outlet", "zapatillas outlet", "polera outlet", "pantalón outlet"]),
    ("pcfactory", ELECTRONICA, ["liquidación notebook", "oferta monitor audífonos"]),
    ("falabella", ROPA, ["zapatillas oferta", "chaqueta mujer oferta", "jeans hombre oferta"]),
    ("paris", PERFUMES, ["perfume edp 100 ml oferta"]),
    ("bip", ELECTRONICA, ["oferta monitor teclado", "liquidación ssd memoria ram"]),
    ("paris", ROPA, ["zapatillas oferta", "vestido liquidación", "polerón oferta"]),
    ("pcexpress", ELECTRONICA, ["oferta notebook monitor", "ssd memoria ram oferta"]),
    ("ripley", PERFUMES, ["perfume edp 100 ml oferta"]),
    ("ripley", ROPA, ["zapatillas oferta", "chaqueta liquidación"]),
    ("casaroyal", ELECTRONICA, ["audífonos parlante oferta", "televisor proyector oferta"]),
    ("adidas", ROPA, ["zapatillas outlet", "ropa deportiva outlet"]),
    ("bestmart", ELECTRONICA, ["consola videojuego oferta", "audífonos smartwatch oferta"]),
    ("hm", ROPA, ["sale mujer", "sale hombre"]),
    ("zara", ROPA, ["rebajas mujer", "rebajas hombre"]),
]


def dominio_busqueda(id_tienda: str) -> str:
    return SOLOTODO_DOMINIO if id_tienda == "solotodo" else TIENDAS[id_tienda].dominio
