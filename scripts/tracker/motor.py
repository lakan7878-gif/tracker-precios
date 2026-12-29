"""Motor antifraude: exclusiones, precio de referencia, descuento real y etiquetas.
No usa red ni reloj: con las mismas entradas entrega siempre el mismo resultado."""
from __future__ import annotations

import hashlib
from collections import Counter
from datetime import date, timedelta
from statistics import median

from . import config as c
from .lectores import Observacion
from .normalizar import (atributos_perfume, clave_general, clave_perfume, es_perfume,
                         formato_perfume_excluido, motivo_no_nuevo, precio_100ml)

MOTIVOS = {
    "reacondicionado": "Reacondicionados, usados o de exhibición",
    "formato": "Decants, muestras y otros formatos de perfume",
    "sin_volumen": "Perfumes sin volumen identificable",
    "sin_stock": "Sin stock",
    "stock_dudoso": "Stock sin confirmar",
    "ilegible": "Precio no legible",
    "sin_confirmar": "Precio sin confirmar: la copia leída no indica su fecha",
    "sin_referencia": "Todavía sin precio de referencia",
    "bajo_umbral": "Descuento real menor a 25%",
}


# --- Historial --------------------------------------------------------------
def historial_vacio() -> dict:
    return {"version": 1, "demo": False, "actualizado": None, "productos": {}}


def id_producto(o: Observacion) -> str:
    return f"{o.tienda}-{hashlib.sha1(o.ficha.encode()).hexdigest()[:10]}"


def excluir(o: Observacion) -> tuple[str, str] | None:
    """(código, detalle) si el producto no puede entrar al tracker."""
    titulo = f"{o.titulo} {o.extra.get('nombre_tienda', '')}"
    motivo = motivo_no_nuevo(titulo, o.url, o.condicion, o.descripcion)
    if motivo:
        return "reacondicionado", motivo
    if o.categoria == c.PERFUMES:
        formato = formato_perfume_excluido(titulo, o.url)
        if formato:
            return "formato", f"«{formato}»"
        atr = atributos_perfume(o.titulo, o.url)
        if atr["ml"] and atr["ml"] < c.ML_MINIMO:
            return "formato", f"{atr['ml']} ml"
        if not atr["ml"] and not atr["estuche"]:
            return "sin_volumen", "el título no indica ml"
    if o.disponible is None:
        return "stock_dudoso", "la página no permite confirmarlo"
    if not o.disponible:
        return "sin_stock", "agotado en la tienda"
    return None


def registrar(historial: dict, o: Observacion, hoy: date) -> str:
    """Guarda el precio de hoy. Un registro por día: el último visto reemplaza al anterior."""
    pid = id_producto(o)
    p = historial["productos"].setdefault(pid, {"obs": []})
    p.update(tienda=o.tienda, url=o.url, titulo=o.titulo, categoria=o.categoria,
             vendedor=o.vendedor, oficial=o.oficial)
    if o.imagen:
        p["imagen"] = o.imagen
    if o.solotodo_id:
        p["solotodo_id"] = o.solotodo_id
    if o.categoria == c.PERFUMES:
        p["perfume"] = atributos_perfume(o.titulo, o.url)
        p["clave"] = clave_perfume(o.titulo, p["perfume"])
    else:
        p["clave"] = clave_general(o.titulo)
    dia = {"f": hoy.isoformat(), "p": o.precio}
    if o.precio_tarjeta:
        dia["n"] = o.precio_tarjeta
    if o.tachado and o.tachado > o.precio:
        dia["l"] = o.tachado
    if o.dual:
        dia["d"] = 1
    if o.sin_fecha:
        dia["c"] = 1        # se guarda, pero ni se publica ni sirve de referencia
    p["obs"] = sorted([x for x in p["obs"] if x["f"] != dia["f"]] + [dia], key=lambda x: x["f"])
    return pid


def podar(historial: dict, hoy: date) -> None:
    """Conserva solo los últimos 30 días y olvida los productos que dejaron de verse."""
    desde = (hoy - timedelta(days=c.DIAS_HISTORIAL)).isoformat()
    for pid, p in list(historial["productos"].items()):
        p["obs"] = [x for x in p["obs"] if x["f"] >= desde]
        if not p["obs"]:
            del historial["productos"][pid]


# --- Precio de referencia ---------------------------------------------------
def _de_otras_tiendas(pid: str, p: dict, por_clave: dict, hoy: date) -> list[int]:
    """Precio más bajo y reciente de cada una de las otras tiendas (nunca vendedores externos)."""
    if not p.get("clave"):
        return []
    limite = (hoy - timedelta(days=c.DIAS_VIGENCIA_COMPARACION)).isoformat()
    pares = [q for qid, q in por_clave.get(p["clave"], [])
             if qid != pid and q["tienda"] != p["tienda"] and q.get("oficial") and q["obs"][-1]["f"] >= limite
             and not q["obs"][-1].get("c")]
    if p["categoria"] == c.PERFUMES:
        # «Dylan Blue» existe para hombre y para mujer: ante la duda no se comparan.
        propio = p["perfume"]["genero"]
        generos = {q["perfume"]["genero"] for q in pares} | {propio}
        if len(generos - {None}) > 1:
            pares = [q for q in pares if propio and q["perfume"]["genero"] == propio]
    precios: dict[str, int] = {}
    for q in pares:
        precios[q["tienda"]] = min(q["obs"][-1]["p"], precios.get(q["tienda"], q["obs"][-1]["p"]))
    return list(precios.values())


def referencia(pid: str, p: dict, por_clave: dict, mercado: dict, hoy: date) -> dict | None:
    """Precio habitual del producto. El precio de hoy nunca forma parte de su propia referencia.

    1. Mediana de los últimos 30 días, con al menos 7 días de datos.
    2. Producto nuevo en el tracker: el más bajo de las demás tiendas en SoloTodo.
    3. Mediana de otras tiendas objetivo (mínimo 2).
    4. Historial corto, si no hay con qué más comparar."""
    desde, corte = (hoy - timedelta(days=c.DIAS_HISTORIAL)).isoformat(), hoy.isoformat()
    previos = [x["p"] for x in p["obs"] if desde <= x["f"] < corte and not x.get("c")]
    if len(previos) >= c.MIN_DIAS_HISTORIAL:
        return {"valor": round(median(previos)), "fuente": "historial", "dias": len(previos)}
    propias = c.TIENDAS[p["tienda"]].solotodo + c.TIENDAS[p["tienda"]].solotodo_terceros
    otras = [v for k, v in mercado.get(p.get("solotodo_id"), {}).items() if int(k) not in propias]
    if otras:
        return {"valor": min(otras), "fuente": "solotodo", "tiendas": len(otras)}
    comparables = _de_otras_tiendas(pid, p, por_clave, hoy)
    if len(comparables) >= c.MIN_OTRAS_TIENDAS:
        return {"valor": round(median(comparables)), "fuente": "otras_tiendas", "tiendas": len(comparables)}
    if previos:
        return {"valor": round(median(previos)), "fuente": "historial_corto", "dias": len(previos)}
    return None


def descuento(ref: int, precio: int) -> float:
    return round((ref - precio) / ref * 100, 1)


# --- Evaluación -------------------------------------------------------------
def _medio(t: c.Tienda, dia: dict) -> str:
    if dia.get("d") or (t.medio == "transferencia" and dia.get("n")):
        return "tarjeta_tienda" if t.medio == "tarjeta_tienda" else "transferencia"
    return "unico"


def _verificaciones(p: dict, precio: int, ref: dict, mercado: dict, hoy: date) -> list[str]:
    previos = [x for x in p["obs"] if x["f"] < hoy.isoformat() and not x.get("c")]
    salida = []
    if len(previos) >= c.MIN_DIAS_HISTORIAL and precio <= min(x["p"] for x in previos):
        dias = min(c.DIAS_HISTORIAL, (hoy - date.fromisoformat(previos[0]["f"])).days)
        salida.append(f"Mínimo {dias} días")
    propias = c.TIENDAS[p["tienda"]].solotodo + c.TIENDAS[p["tienda"]].solotodo_terceros
    otras = [v for k, v in mercado.get(p.get("solotodo_id"), {}).items() if int(k) not in propias]
    if otras and precio < min(otras):
        salida.append("Bajo referencia SoloTodo")
    if ref["fuente"] == "otras_tiendas" and precio < ref["valor"]:
        salida.append(f"Bajo la mediana de {ref['tiendas']} tiendas")
    return salida


def _ejemplos(excluidos: list[dict]) -> list[dict]:
    """Hasta 3 por tienda y motivo, para que una sola tienda no llene la lista. El primero lleva su muestra."""
    vistos, salida = Counter(), []
    for e in excluidos:
        vistos[e["tienda"], e["motivo"]] += 1
        n = vistos[e["tienda"], e["motivo"]]
        if n <= 3:
            salida.append({k: v for k, v in e.items() if k != "muestra" or (v and n == 1)})
    return salida[:60]


def _por_tienda(historial: dict, hoy: date, excluidos: list[dict]) -> dict:
    """Cuántos precios se leyeron hoy por tienda y cuántos se excluyeron: delata a la que dejó de leerse bien."""
    cuenta: dict[str, Counter] = {}
    for p in historial["productos"].values():
        if p["obs"][-1]["f"] == hoy.isoformat():
            clave = "sin_confirmar" if p["obs"][-1].get("c") else "leidos"
            cuenta.setdefault(c.TIENDAS[p["tienda"]].nombre, Counter())[clave] += 1
    for e in excluidos:
        cuenta.setdefault(e["tienda"], Counter())[e["motivo"]] += 1
    return {k: dict(v) for k, v in sorted(cuenta.items())}


def evaluar(historial: dict, mercado: dict, hoy: date, excluidos: list[dict] | None = None,
            avisos: list[str] | None = None) -> dict:
    """Genera el contenido de deals.json con los productos vistos hoy."""
    excluidos = list(excluidos or [])
    por_clave: dict[str, list] = {}
    for pid, p in historial["productos"].items():
        if p.get("clave"):
            por_clave.setdefault(p["clave"], []).append((pid, p))

    ofertas, conteo = [], Counter(e["motivo"] for e in excluidos)
    revisados = len(excluidos)
    for pid, p in historial["productos"].items():
        dia = p["obs"][-1]
        if dia["f"] != hoy.isoformat():
            continue        # un precio de ayer no se publica como si fuera de hoy
        revisados += 1
        if dia.get("c"):
            conteo["sin_confirmar"] += 1
            continue
        ref = referencia(pid, p, por_clave, mercado, hoy)
        if not ref:
            conteo["sin_referencia"] += 1
            continue
        t, precio, tachado = c.TIENDAS[p["tienda"]], dia["p"], dia.get("l")
        real = descuento(ref["valor"], precio)
        anunciado = descuento(tachado, precio) if tachado else None
        inflado = bool(tachado and tachado > ref["valor"] * c.EXCESO_TACHADO)
        promete = inflado and anunciado >= c.ANUNCIO_MINIMO
        if real < c.UMBRAL_PUBLICACION and not promete:
            conteo["bajo_umbral"] += 1
            continue
        perfume = p.get("perfume")
        ofertas.append({
            "id": pid, "titulo": p["titulo"], "categoria": p["categoria"], "url": p["url"],
            "imagen": p.get("imagen"),
            "tienda": {"id": t.id, "nombre": t.nombre},
            "vendedor": {"nombre": p.get("vendedor"), "oficial": p.get("oficial")},
            "precio": {"actual": precio, "medio": _medio(t, dia), "tarjeta": dia.get("n"), "tachado": tachado},
            "referencia": ref,
            "descuento_real": real, "descuento_anunciado": anunciado,
            "oferta_real": real >= c.UMBRAL_OFERTA_REAL,
            "posible_inflado": inflado,
            "exceso_tachado": round((tachado / ref["valor"] - 1) * 100) if inflado else None,
            "verificaciones": (_verificaciones(p, precio, ref, mercado, hoy)
                               if real >= c.UMBRAL_PUBLICACION else []),
            "perfume": perfume and {"ml": perfume["ml"], "concentracion": perfume["concentracion"],
                                    "tester": perfume["tester"], "estuche": perfume["estuche"],
                                    "precio_100ml": precio_100ml(precio, perfume["ml"])},
        })
    ofertas.sort(key=lambda o: (-o["descuento_real"], o["id"]))
    return {
        "version": 1, "demo": historial["demo"], "actualizado": historial["actualizado"],
        "resumen": {
            "revisados": revisados,
            "desde": min((p["obs"][0]["f"] for p in historial["productos"].values()), default=None),
            "ofertas_reales": sum(o["oferta_real"] for o in ofertas),
            "posibles_inflados": sum(o["posible_inflado"] for o in ofertas),
            "filtrados": {k: conteo[k] for k in MOTIVOS},
            "ejemplos_filtrados": _ejemplos(excluidos),
            "por_tienda": _por_tienda(historial, hoy, excluidos),
            "avisos": list(avisos or []),
        },
        "ofertas": ofertas,
    }


def categoria_real(o: Observacion) -> str | None:
    """En multitiendas la búsqueda es solo una pista: manda lo que dice el título."""
    rubros = c.TIENDAS[o.tienda].rubros
    if len(rubros) == 1:
        return rubros[0]
    if es_perfume(o.titulo):
        return c.PERFUMES
    return None if o.categoria == c.PERFUMES else o.categoria
