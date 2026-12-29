"""Convierten una ficha (HTML, API VTEX, markdown de Tavily o SoloTodo) en observaciones de precio."""
from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

from .config import PERFUMES, TIENDAS, Tienda
from .normalizar import limpiar, plano

PRECIO_MIN, PRECIO_MAX = 990, 20_000_000


@dataclass
class Observacion:
    tienda: str
    ficha: str                       # identificador estable dentro de la tienda
    url: str
    titulo: str
    categoria: str
    precio: int                      # el más bajo que publica la tienda
    precio_tarjeta: int | None = None  # con otros medios de pago, si es distinto
    tachado: int | None = None
    dual: bool = False               # la ficha distingue transferencia de tarjeta
    disponible: bool | None = True   # None = la página no permite confirmarlo
    condicion: str = ""
    descripcion: str = ""
    vendedor: str | None = None
    oficial: bool | None = None      # None = marketplace sin vendedor identificado
    imagen: str | None = None
    sin_fecha: bool = False          # copia de Tavily Extract: no informa de cuándo es
    solotodo_id: int | None = None
    extra: dict = field(default_factory=dict)


def a_clp(valor) -> int | None:
    """'59.990', '$ 59.990', 59990.0 o '59990.00' → 59990. Fuera de rango → None."""
    if isinstance(valor, (int, float)):
        n = int(valor)
    else:
        t = re.sub(r"[^\d.,]", "", str(valor or ""))
        t = re.sub(r"[.,]\d{1,2}$", "", t)       # decimales de APIs: 59990.00
        t = re.sub(r"[.,]", "", t)
        n = int(t) if t else 0
    return n if PRECIO_MIN <= n <= PRECIO_MAX else None


# --- Lectura de precios en texto visible -----------------------------------
_PRECIO = re.compile(r"\$\s?(\d{1,3}(?:[.,]\d{3})+|\d{4,8})(?![\d.,]*\d)")
_IGNORAR = re.compile(r"cuotas?\b|mensual|al mes|\bdespacho|\benvio|\bsobre\b|ahorr|\bpuntos|gift|hasta|"
                      r"cupon|\bx ?\d+ de\b|precio por \d|unitario")
_TRANSFERENCIA = re.compile(r"transferencia|efectivo|deposito")
_TARJETA = re.compile(r"otros? medios?|con tarjetas?|tarjetas? de credito|webpay|mercado ?pago")
_TARJETA_TIENDA = re.compile(r"t\. ?credito|\bcmr\b|tarjeta (?:ripley|cencosud|paris|falabella)")
_LISTA = re.compile(r"\bantes\b|\bnormal\b|\blista\b|\bregular\b")


def _tokens(texto: str) -> list[dict]:
    """Cada precio del texto con las palabras que lo rodean."""
    ms = [m for m in _PRECIO.finditer(texto) if a_clp(m.group(1))]
    salida = []
    for i, m in enumerate(ms):
        ini = max(ms[i - 1].end() if i else 0, m.start() - 70)
        fin = min(ms[i + 1].start() if i + 1 < len(ms) else len(texto), m.end() + 50)
        salida.append({"valor": a_clp(m.group(1)), "ini": m.start(), "fin": m.end(),
                       "antes": plano(texto[ini:m.start()]), "despues": plano(texto[m.end():fin]),
                       "tachado": "~~" in texto[max(0, m.start() - 4):m.start()]})
    return [t for t in salida if not _IGNORAR.search(t["antes"][-28:])
            and not re.match(r"(?:en )?\d+ cuotas|c u\b", t["despues"])]


def precios_de_texto(texto: str, titulo: str, conocido: int | None = None) -> dict | None:
    """Precio actual, precio con tarjeta y tachado del bloque de precios de la ficha.

    `conocido` es el precio de los datos estructurados: ancla el bloque correcto y evita leer
    los "productos relacionados". Sin él se toma el primer bloque que sigue al título."""
    toks = _tokens(texto)
    if conocido:
        i = next((i for i, t in enumerate(toks) if t["valor"] == conocido), None)
        if i is None:
            return {"precio": conocido, "precio_tarjeta": None, "tachado": None, "dual": False}
        inicio = max(0, i - 2)
        while inicio < i and toks[inicio + 1]["ini"] - toks[inicio]["fin"] > 90:
            inicio += 1
    else:
        desde = _posicion_titulo(texto, titulo)
        if desde is None:
            return None
        inicio = next((i for i, t in enumerate(toks) if desde <= t["ini"] <= desde + 1500), None)
        if inicio is None:
            return None
    bloque = [toks[inicio]]
    for t in toks[inicio + 1:inicio + 6]:
        if t["ini"] - bloque[-1]["fin"] > 90:
            break
        bloque.append(t)

    actual = conocido or min(t["valor"] for t in bloque)
    tarjeta = lista = None
    dual = any(_TRANSFERENCIA.search(t["antes"] + " " + t["despues"]) for t in bloque)
    for t in bloque:
        v, etiqueta = t["valor"], t["antes"] + " " + t["despues"]
        if v < actual and conocido and dual and v >= actual * 0.8 and _TRANSFERENCIA.search(etiqueta):
            # Los datos estructurados traían el precio con tarjeta.
            tarjeta, actual = actual, v
        elif v > actual and dual and v <= actual * 1.15 and _TARJETA.search(etiqueta) and not t["tachado"]:
            tarjeta = tarjeta or v
        elif v > actual and v != tarjeta and v <= actual * 12:
            if t["tachado"] or _LISTA.search(t["antes"]) or lista is None:
                lista = max(v, lista or 0)
    # Ripley, Falabella y Paris: si el mínimo exige su tarjeta, se conserva también el precio para el resto.
    propia = next((t for t in bloque if t["valor"] == actual and _TARJETA_TIENDA.search(t["antes"])), None)
    internet = next((t["valor"] for t in bloque if re.search(r"\binternet\b", t["antes"])), None)
    if propia and internet and internet > actual:
        tarjeta, dual = internet, True
        mayores = [t["valor"] for t in bloque if t["valor"] > internet]
        lista = max(mayores) if mayores else None
    return {"precio": actual, "precio_tarjeta": tarjeta, "tachado": lista, "dual": dual}


def _posicion_titulo(texto: str, titulo: str) -> int | None:
    m = re.search(r"^#\s+.+$", texto, re.M)      # H1 en markdown
    if m:
        return m.start()
    corto = limpiar(titulo).split(" | ")[0].split(" - ")[0][:40]
    i = texto.lower().find(corto.lower()) if len(corto) > 8 else -1
    return i if i >= 0 else None


# --- HTML de la tienda ------------------------------------------------------
def texto_visible(pagina: str) -> str:
    t = re.sub(r"<!--.*?-->", " ", pagina, flags=re.S)   # Bip deja precios viejos comentados
    t = re.sub(r"<(script|style|noscript|svg)\b.*?</\1>", " ", t, flags=re.S | re.I)
    return limpiar(re.sub(r"<[^>]+>", " ", t))


def _texto_del_producto(pagina: str, h1: int | None, precio: int | None) -> str:
    """Texto desde el título del producto. Los carruseles de sugeridos pueden ir antes y repetir su precio."""
    if h1 is not None:
        cola = texto_visible(pagina[h1:])
        if not precio or any(t["valor"] == precio and t["ini"] < 3000 for t in _tokens(cola)):
            return cola
    return texto_visible(pagina)


def _nodos(dato):
    if isinstance(dato, list):
        for d in dato:
            yield from _nodos(d)
    elif isinstance(dato, dict):
        yield dato
        yield from _nodos(dato.get("@graph") or [])


def _producto_jsonld(pagina: str) -> dict | None:
    for bruto in re.findall(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", pagina, re.S | re.I):
        try:
            datos = json.loads(bruto.strip(), strict=False)
        except ValueError:
            continue
        for n in _nodos(datos):
            tipo = n.get("@type")
            if "Product" in (tipo if isinstance(tipo, list) else [tipo]) and n.get("name"):
                return n
    return None


def _meta(pagina: str, nombre: str) -> str | None:
    for etiqueta in re.findall(r"<meta\b[^>]*>", pagina, re.I):
        if re.search(rf"""(?:property|name|itemprop)=["']{re.escape(nombre)}["']""", etiqueta, re.I):
            m = re.search(r"""content=["']([^"']*)["']""", etiqueta, re.I)
            if m:
                return html.unescape(m.group(1))
    return None


def _primero(v):
    return v[0] if isinstance(v, list) and v else v


def leer_html(t: Tienda, url: str, pagina: str, categoria: str) -> list[Observacion]:
    ficha = t.identificar(url)
    if not ficha:
        return []
    ld = _producto_jsonld(pagina) or {}
    h1 = re.search(r"<h1[^>]*>(.*?)</h1>", pagina, re.S | re.I)
    titulo = titulo_limpio(t, ld.get("name") or (h1 and re.sub(r"<[^>]+>", " ", h1.group(1)))
                           or _meta(pagina, "og:title"))
    ofertas = [o for o in _aplanar_ofertas(ld.get("offers"))]
    precios = [p for p in (a_clp(o.get("price") or o.get("lowPrice")) for o in ofertas) if p]
    precio = min(precios) if precios else a_clp(_meta(pagina, "product:price:amount") or _meta(pagina, "price"))
    if not titulo or not (precio or t.medio == "transferencia"):
        return []

    base = dict(tienda=t.id, url=url, categoria=categoria,
                condicion=" ".join(str(o.get("itemCondition") or "") for o in ofertas),
                descripcion=limpiar(re.sub(r"<[^>]+>", " ", str(ld.get("description") or ""))),
                imagen=_imagen(ld, pagina, url))
    texto = _texto_del_producto(pagina, h1.start() if h1 else None, precio)
    salida = []
    for v in _variantes_woo(pagina):
        p = precios_de_texto(texto, titulo, v["precio"])
        salida.append(Observacion(
            ficha=f"{ficha}:{v['id']}", titulo=f"{titulo} {v['nombre']}", precio=v["precio"],
            precio_tarjeta=p["precio_tarjeta"], dual=p["dual"] or t.medio == "transferencia",
            tachado=v["lista"], disponible=v["stock"], **base, **_vendedor(t, None)))
    if salida:
        return salida

    p = precios_de_texto(texto, titulo, precio)
    if not p:
        return []
    # Magento (Kliper, Surprice) marca cuál es el precio vigente y cuál el anterior.
    magento = re.findall(r'data-price-amount="([\d.]+)"\s+data-price-type="(finalPrice|oldPrice)"',
                         pagina[h1.start():] if h1 else "")
    if magento and a_clp(magento[0][0]) == p["precio"]:
        p["tachado"] = a_clp(magento[1][0]) if len(magento) > 1 and magento[1][1] == "oldPrice" else None
    # Paris publica precio vigente y precio normal como dos ofertas del mismo producto.
    if len(set(precios)) > 1 and not p["tachado"]:
        p["tachado"] = max(precios)
    estados = [str(o.get("availability") or "") for o in ofertas if o.get("availability")]
    disponible = not estados or any(re.search(r"InStock|LimitedAvailability|PreOrder|BackOrder", e) for e in estados)
    m = re.search(r"Vendido por:? ([\wÁÉÍÓÚÑáéíóúñ&.\- ]{2,40}?)(?= SKU| C[óo]d| \d| Despach|$)", texto)
    return [Observacion(ficha=ficha, titulo=titulo, disponible=disponible, **p, **base,
                        **_vendedor(t, m.group(1) if m else None))]


def _aplanar_ofertas(ofertas):
    for o in ofertas if isinstance(ofertas, list) else [ofertas]:
        if isinstance(o, dict):
            if o.get("price") or o.get("lowPrice"):
                yield o
            elif o.get("offers"):
                yield from _aplanar_ofertas(o["offers"])


def _imagen(ld: dict, pagina: str, url: str) -> str | None:
    img = _primero(ld.get("image"))
    if isinstance(img, dict):
        img = img.get("url")
    img = img or _meta(pagina, "og:image")
    img = urljoin(url, img) if isinstance(img, str) else None
    return img.replace("http://", "https://", 1) if img else None


def _variantes_woo(pagina: str) -> list[dict]:
    """WooCommerce: cada formato (botella 100 ml, decant 5 ml…) tiene su propio precio."""
    m = re.search(r"""data-product_variations=(?:"([^"]+)"|'([^']+)')""", pagina)
    if not m:
        return []
    try:
        datos = json.loads(html.unescape(m.group(1) or m.group(2)))
    except ValueError:
        return []
    salida = []
    for v in datos if isinstance(datos, list) else []:
        nombre = " ".join(str(x) for x in (v.get("attributes") or {}).values()).replace("-", " ")
        precio, lista = a_clp(v.get("display_price")), a_clp(v.get("display_regular_price"))
        if precio and nombre:
            salida.append({"id": v.get("variation_id") or nombre.replace(" ", "-"), "nombre": nombre,
                           "precio": precio, "lista": lista if lista and lista > precio else None,
                           "stock": bool(v.get("is_in_stock"))})
    return salida


def _vendedor(t: Tienda, nombre: str | None) -> dict:
    if not t.marketplace:
        return {"vendedor": t.nombre, "oficial": True}
    if not nombre:
        return {"vendedor": None, "oficial": None}
    return {"vendedor": limpiar(nombre), "oficial": plano(nombre).startswith(plano(t.nombre))}


# --- VTEX (Casa Royal, H&M) -------------------------------------------------
def leer_vtex(t: Tienda, url: str, cuerpo: str, categoria: str) -> list[Observacion]:
    try:
        productos = json.loads(cuerpo)
    except ValueError:
        return []
    for p in productos if isinstance(productos, list) else []:
        for item in p.get("items") or []:
            oferta = ((item.get("sellers") or [{}])[0]).get("commertialOffer") or {}
            precio, lista = a_clp(oferta.get("Price")), a_clp(oferta.get("ListPrice"))
            if not precio:
                continue
            return [Observacion(
                tienda=t.id, ficha=t.identificar(url) or "", url=url, categoria=categoria,
                titulo=limpiar(p.get("productName")), precio=precio,
                tachado=lista if lista and lista > precio else None,
                disponible=(oferta.get("AvailableQuantity") or 0) > 0,
                descripcion=limpiar(re.sub(r"<[^>]+>", " ", p.get("description") or "")),
                imagen=((item.get("images") or [{}])[0]).get("imageUrl"), **_vendedor(t, None))]
    return []


# --- Markdown de Tavily (tiendas que no aceptan lectura directa) -----------
_ENLACE = re.compile(r"!?\[((?:[^\[\]]|\[[^\]]*\])*)\]\(([^)\s]*)[^)]*\)")
_OTROS_PRODUCTOS = re.compile(r"patrocinad|relacionad|recomendad|tambi[eé]n te|te puede|similares|"
                              r"vistos recientemente|otros clientes|completa tu", re.I)
_BOTON_COMPRA = re.compile(r"(?:agregar|anadir|sumar) al (?:carrito|carro|bolso|bolsa)|comprar ahora")
_AGOTADO = re.compile(r"\bagotad[oa]\b|\bsin stock\b|\bsin existencias\b|\bno disponible\b")
_EN_STOCK = re.compile(r"\ben stock\b|\bultim[oa]s? disponibles?\b|\bdisponible a pedido\b|\bsolo quedan? \d|"
                       r"\bdisponibles \W?\d|" + _BOTON_COMPRA.pattern)
_AGOTADO_OCULTO = ("silk", "elite")    # su plantilla trae «Agotado» escondido en todas las fichas


def titulo_limpio(t: Tienda, titulo: str) -> str:
    """Quita el nombre de la tienda que muchas páginas agregan al final: «… - Dperfumes.cl»."""
    marca = "|".join(re.escape(x) for x in (t.dominio, t.nombre))
    return re.sub(rf"\s*[-–—|]\s*(?:{marca})\s*$", "", limpiar(titulo), flags=re.I)


def _zona_del_producto(t: Tienda, ficha: str, texto: str, titulo: str) -> str | None:
    """Texto entre el título y el primer enlace o sección de otro producto.
    Los patrocinados se intercalan con la ficha: pasado ese punto un precio puede ser de cualquiera."""
    desde = _posicion_titulo(texto, titulo)
    if desde is None:
        return None
    zona = texto[desde:]
    for m in _ENLACE.finditer(zona):
        otra = t.identificar(m.group(2))
        if otra and otra != ficha:
            zona = zona[:m.start()]
            break
    m = _OTROS_PRODUCTOS.search(zona)
    zona = zona[:m.start()] if m else zona
    return _ENLACE.sub(r"\1", zona)


def _stock(t: Tienda, texto: str, titulo: str, zona: str) -> bool | None:
    cerca = plano(zona[:1500])
    if t.id in _AGOTADO_OCULTO:
        # La etiqueta visible va entre el SKU y el título: «SKU: X Agotado -60% Título» o «SKU: X -55% Título».
        # Solo se cree en «disponible» si ahí aparece el descuento: prueba que el texto conserva las etiquetas.
        nombre = r"\W+".join(re.escape(x) for x in titulo.split()[:3])
        for m in re.finditer(rf"\bSKU\b(.{{0,400}}?){nombre}", texto, re.S | re.I):
            if _AGOTADO.search(plano(m.group(1))):
                return False
            if re.search(r"\d\s?%", m.group(1)):
                return True
        return True if _BOTON_COMPRA.search(cerca) else None
    # Dperfumes informa aparte el local físico; aquí importa si se puede comprar en línea.
    cerca = re.sub(r"stock tienda fisica\W*(?:agotado|sin stock)", " ", cerca)
    si, no = _EN_STOCK.search(cerca), _AGOTADO.search(cerca)
    return not no or bool(si and si.start() < no.start())


def muestra(texto: str, titulo: str) -> str:
    """Trozo del texto recibido, para entender después por qué una ficha no se pudo leer."""
    desde = _posicion_titulo(texto, titulo) or 0
    return limpiar(texto[max(0, desde - 200):desde + 400])


def _botellas(t: Tienda, zona: str) -> list[dict] | None:
    """Zona Perfumes ofrece decants y botella en la misma ficha; el precio principal es el del decant."""
    if t.id != "zona":
        return None
    salida = []
    for m in re.finditer(r"botella\s+(\d{2,3})\s*ml(\s+tester)?([^$]{0,60})(\$\s?[\d.]+)?", re.sub(r"[*|_#]", " ", zona), re.I):
        precio = a_clp(m.group(4)) if m.group(4) else None
        agotada = bool(_AGOTADO.search(plano(m.group(3))))
        if not precio and not agotada:
            continue        # solo la nombra (un menú, otro producto): no dice su precio ni su stock
        nombre = f"botella {m.group(1)} ml{' tester' if m.group(2) else ''}"
        if nombre not in {b["nombre"] for b in salida}:
            salida.append({"nombre": nombre, "precio": precio or PRECIO_MIN, "disponible": not agotada})
    return salida


def leer_markdown(t: Tienda, url: str, titulo: str, texto: str, categoria: str) -> list[Observacion]:
    ficha = t.identificar(url)
    h1 = re.search(r"^#\s+(.+)$", texto or "", re.M)
    titulo = titulo_limpio(t, re.sub(r"[*_`]|\[|\]\([^)]*\)", "", h1.group(1)) if h1 else titulo)
    if not ficha or not texto or not titulo:
        return []
    zona = _zona_del_producto(t, ficha, texto, titulo)
    if not zona:
        return []
    botellas = _botellas(t, zona)
    if botellas is not None:
        return [Observacion(tienda=t.id, ficha=f"{ficha}:{b['nombre'].replace(' ', '-')}", url=url,
                            titulo=f"{titulo} {b['nombre']}", categoria=categoria, precio=b["precio"],
                            dual=True, disponible=b["disponible"], **_vendedor(t, None)) for b in botellas]
    p = precios_de_texto(zona, titulo)
    if not p:
        return []
    cerca = zona[:1500]
    v = re.search(r"Vendido por:?\s*\**([^\n*|]{2,40})", cerca, re.I)
    return [Observacion(tienda=t.id, ficha=ficha, url=url, titulo=titulo, categoria=categoria,
                        disponible=_stock(t, texto, titulo, zona), descripcion=limpiar(cerca[:600]), **p,
                        **_vendedor(t, v.group(1) if v else None))]


def enlaces_a_fichas(t: Tienda, url_base: str, contenido: str) -> list[str]:
    """Fichas enlazadas desde un listado (HTML o markdown), sin repetir y sin parámetros de rastreo."""
    vistos: dict[str, str] = {}
    for u in re.findall(r"""href=["']([^"'#]+)|\]\((https?://[^)\s]+)""", html.unescape(contenido or "")):
        absoluta = urljoin(url_base, u[0] or u[1])
        if not es_de_tienda(t, absoluta):
            continue
        limpia = absoluta if "product_id=" in absoluta else absoluta.split("?")[0]
        ident = t.identificar(limpia)
        if ident:
            vistos.setdefault(ident, limpia)
    return list(vistos.values())


def es_de_tienda(t: Tienda, url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host == t.dominio or host.endswith("." + t.dominio)


def tienda_de_url(url: str) -> Tienda | None:
    return next((t for t in TIENDAS.values() if es_de_tienda(t, url)), None)


# --- SoloTodo ---------------------------------------------------------------
def leer_solotodo(registro: dict, categoria: str) -> tuple[list[Observacion], dict[str, int]]:
    """Devuelve las ofertas en tiendas objetivo y el precio más bajo por tienda (para la referencia)."""
    prod = registro["product"]
    por_id = {i: (t, True) for t in TIENDAS.values() for i in t.solotodo}
    por_id |= {i: (t, False) for t in TIENDAS.values() for i in t.solotodo_terceros}
    obs, minimos = [], {}
    for e in registro.get("entities") or []:
        r = e.get("active_registry") or {}
        oferta, normal = a_clp(r.get("offer_price")), a_clp(r.get("normal_price"))
        if not r.get("is_available") or r.get("cell_monthly_payment") or e.get("cell_plan") or not oferta:
            continue
        nuevo = "NewCondition" in (e.get("condition") or "")
        id_tienda = int(str(e.get("store")).rstrip("/").split("/")[-1])
        t, oficial = por_id.get(id_tienda, (None, True))
        if nuevo:
            minimos[str(id_tienda)] = min(oferta, minimos.get(str(id_tienda), oferta))
        ficha = t.identificar(e["external_url"]) if t else None
        if not ficha:
            continue
        titulo = prod["name"] if categoria == PERFUMES else limpiar(e.get("name") or prod["name"])
        obs.append(Observacion(
            tienda=t.id, ficha=ficha, url=e["external_url"], titulo=titulo, categoria=categoria,
            precio=oferta, precio_tarjeta=normal if normal and normal > oferta else None,
            dual=bool(normal and normal > oferta), condicion=e.get("condition") or "",
            descripcion=limpiar(e.get("scraped_condition") or ""), vendedor=e.get("seller") or (t.nombre if oficial else None),
            oficial=oficial, imagen=prod.get("picture_url"), solotodo_id=prod["id"],
            extra={"nombre_tienda": limpiar(e.get("name")), "tienda_solotodo": str(id_tienda)}))
    return obs, minimos
