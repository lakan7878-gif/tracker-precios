"""Normalización de textos y exclusiones. Todo determinístico: solo regex y tablas."""
from __future__ import annotations

import html
import re
import unicodedata
from urllib.parse import unquote, urlsplit


def limpiar(texto: str | None) -> str:
    return re.sub(r"\s+", " ", html.unescape(texto or "")).strip()


def plano(texto: str | None) -> str:
    """minúsculas, sin tildes, con todo separador convertido en espacio."""
    t = unicodedata.normalize("NFKD", limpiar(texto)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9.,&]+", " ", t).strip()


def plano_url(url: str | None) -> str:
    p = urlsplit(url or "")
    return plano(unquote(f"{p.path} {p.query}"))


# --- 1. Reacondicionados y usados ------------------------------------------
_NO_NUEVO = re.compile(
    r"\b(re ?acondicionad[oa]s?|refurbished|refurb|open ?box|cajas? abiertas?|exhibicion(?:es)?|"
    r"usad[oa]s?|semi ?nuev[oa]s?|grado [ab]|segunda seleccion)\b")
_CONDICION_NO_NUEVA = re.compile(r"\b(refurbished|used|damaged)\b")


def motivo_no_nuevo(titulo="", url="", condicion="", descripcion="") -> str | None:
    """Término que delata un producto que no es nuevo, y en qué campo apareció."""
    condicion = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", condicion or "")  # UsedCondition → Used Condition
    for campo, valor in (("título", plano(titulo)), ("URL", plano_url(url)),
                         ("condición", plano(condicion)), ("descripción", plano(descripcion))):
        m = _NO_NUEVO.search(valor) or (campo == "condición" and _CONDICION_NO_NUEVA.search(valor))
        if m:
            return f"«{m.group(0)}» en {campo}"
    return None


# --- 2. Perfumes ------------------------------------------------------------
_FORMATO_EXCLUIDO = re.compile(
    r"\b(decants?|muestras?|miniaturas?|vial(?:es)?|body ?(?:mist|spray|splash)|desodorantes?|deodorant|"
    r"after ?shave|shower ?gel)\b")
_ESTUCHE = re.compile(r"\b(estuche|set|kit|cofre|pack|gift ?set|duo|2x|3x)\b")
ML_RE = re.compile(r"(\d{1,3}(?:[.,]\d)?) ?ml\b")
_CONCENTRACIONES = (  # el orden importa: "extrait de parfum" y "eau de parfum" antes que "parfum"
    ("Extrait", r"\bextrait(?: de parfum)?\b"),
    ("EDP", r"\bedp\b|\beau d[eu] parfum\b"),
    ("EDT", r"\bedt\b|\beau d[eu] toilette\b"),
    ("EDC", r"\bedc\b|\beau d[eu] cologne\b"),
    ("Parfum", r"\bparfum\b"),
)
_ALIAS = (
    (r"\bgiorgio armani\b", "armani"), (r"\bemporio armani\b", "armani"),
    (r"\bchristian dior\b", "dior"), (r"\byves saint laurent\b", "ysl"),
    (r"\bjean paul gaultier\b", "jpg"), (r"\bgaultier\b", "jpg"),
    (r"\bpaco rabanne\b", "rabanne"), (r"\bdolce (?:& |and |y )?gabbana\b|\bd ?& ?g\b", "dg"),
    (r"\bhugo boss\b", "boss"), (r"\bmaison francis kurkdjian\b", "mfk"),
    (r"\bone million\b", "1 million"), (r"\bcalvin klein\b", "ck"),
)
_MASCULINO = {"hombre", "hombres", "men", "man", "homme", "uomo", "masculino", "caballero", "him"}
_FEMENINO = {"mujer", "mujeres", "women", "woman", "femme", "donna", "femenino", "dama", "her"}
_VACIAS = {"perfume", "perfumes", "colonia", "fragancia", "de", "del", "la", "el", "los", "las", "le", "les",
           "by", "for", "para", "pour", "y", "and", "eau", "unisex", "ml", "original", "originales", "nuevo",
           "nueva", "spray", "vaporizador", "natural", "sellado", "botella", "tester", "con", "sin", "caja",
           "oferta", "the", "&", "edpi", "edti"}


def formato_perfume_excluido(titulo: str, url: str = "") -> str | None:
    m = _FORMATO_EXCLUIDO.search(plano(titulo)) or _FORMATO_EXCLUIDO.search(plano_url(url))
    return m.group(0) if m else None


def es_perfume(titulo: str) -> bool:
    t = plano(titulo)
    return bool(re.search(r"\b(perfumes?|colonia|fragancia)\b", t)
                or (concentracion(t) and ML_RE.search(t)))


def concentracion(texto: str) -> str | None:
    t = plano(texto)
    return next((n for n, patron in _CONCENTRACIONES if re.search(patron, t)), None)


def atributos_perfume(titulo: str, url: str = "") -> dict:
    """ml, concentración, tester, estuche y género a partir del título (y la URL como respaldo)."""
    t, u = plano(titulo), plano_url(url)
    volumenes = {float(v.replace(",", ".")) for v in ML_RE.findall(t)}
    if not volumenes:
        volumenes = {float(v.replace(",", ".")) for v in ML_RE.findall(u)}
    estuche = bool(_ESTUCHE.search(t) or _ESTUCHE.search(u)) or len(volumenes) > 1
    palabras = set(re.findall(r"[a-z0-9]+", t))
    m, f = palabras & _MASCULINO or "h" in palabras, bool(palabras & _FEMENINO)
    ml = None if estuche or not volumenes else volumenes.pop()
    return {
        "ml": int(ml) if ml and ml == int(ml) else ml,
        "concentracion": concentracion(t) or concentracion(u),
        "tester": bool(re.search(r"\btesters?\b", f"{t} {u}")),
        "estuche": estuche,
        "genero": "h" if m and not f else "m" if f and not m else None,
    }


def precio_100ml(precio: int, ml: float | None) -> int | None:
    return round(precio * 100 / ml) if ml else None


# --- Clave de comparación entre tiendas ------------------------------------
def clave_perfume(titulo: str, atr: dict) -> str | None:
    """Mismo perfume, misma concentración, mismo volumen y misma condición de tester.
    Si falta un dato no hay clave: es preferible no comparar que comparar mal."""
    if atr["estuche"] or not atr["ml"] or not atr["concentracion"]:
        return None
    t = plano(titulo).replace(",", " ").replace(".", " ")
    t = re.sub(r"\d{1,3}(?: \d)? ?ml\b", " ", t)
    for patron, alias in _ALIAS:
        t = re.sub(patron, alias, t)
    # Solo se quita la concentración ya identificada: «Le Male Le Parfum EDP» no es «Le Male EDP».
    t = re.sub(dict(_CONCENTRACIONES)[atr["concentracion"]], " ", t)
    palabras = {p for p in re.findall(r"[a-z0-9]+", t) if len(p) > 1 or p.isdigit()}
    palabras -= _VACIAS | _MASCULINO | _FEMENINO
    if not palabras:
        return None
    return "|".join(["perfume", " ".join(sorted(palabras)), atr["concentracion"], str(atr["ml"]),
                     "tester" if atr["tester"] else "sellado"])


def consulta_perfume(titulo: str) -> str:
    """Marca y nombre tal como los escribe la tienda, sin formato: sirve para buscar en SoloTodo."""
    t = ML_RE.sub(" ", plano(titulo))
    for _, patron in _CONCENTRACIONES:
        t = re.sub(patron, " ", t)
    palabras = [p for p in re.findall(r"[a-z0-9]+", t) if len(p) > 1 or p.isdigit()]
    return " ".join(dict.fromkeys(p for p in palabras if p not in _VACIAS | _MASCULINO | _FEMENINO))


def clave_general(titulo: str) -> str | None:
    palabras = {p for p in re.findall(r"[a-z0-9]+", plano(titulo)) if len(p) > 1} - _VACIAS
    # Sin un código de modelo (letras y números) el título no identifica un producto único.
    if not any(re.search(r"\d", p) and re.search(r"[a-z]", p) and len(p) >= 5 for p in palabras):
        return None
    return "producto|" + " ".join(sorted(palabras))
