"""Acceso a la red: Tavily, lectura directa de fichas y API pública de SoloTodo.

La lectura directa respeta robots.txt y se identifica como bot. Si una tienda responde 401, 403 o 429
no se insiste ni se simula un navegador: sus fichas pasan a leerse con Tavily Extract."""
from __future__ import annotations

import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

from .config import (CREDITOS_DIARIOS, HORAS_FRESCURA, SOLOTODO_API, SOLOTODO_PERFUMES, USER_AGENT, Tienda)


class SinPresupuesto(Exception):
    """Se alcanzó el tope diario de créditos o Tavily rechazó la cuenta."""


class ErrorTavily(Exception):
    pass


def _contexto() -> ssl.SSLContext:
    return ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or None)


def pedir(url: str, *, datos: dict | None = None, cabeceras: dict | None = None, espera: float = 20) -> str:
    cuerpo = json.dumps(datos).encode() if datos is not None else None
    cab = {"User-Agent": USER_AGENT, "Accept-Language": "es-CL,es;q=0.9", **(cabeceras or {})}
    if cuerpo:
        cab["Content-Type"] = "application/json"
    pet = urllib.request.Request(url, data=cuerpo, headers=cab)
    with urllib.request.urlopen(pet, timeout=espera, context=_contexto()) as r:
        return r.read(60_000_000).decode(r.headers.get_content_charset() or "utf-8", "replace")


class Tavily:
    URL = "https://api.tavily.com"

    def __init__(self, clave: str, tope: int = CREDITOS_DIARIOS, transporte=pedir):
        self._cab, self.tope, self._pedir = {"Authorization": f"Bearer {clave}"}, tope, transporte
        self.creditos = 0.0

    def _llamar(self, ruta: str, datos: dict, costo: float) -> dict:
        if self.creditos + costo > self.tope:
            raise SinPresupuesto(f"tope diario de {self.tope} créditos")
        try:
            r = json.loads(self._pedir(f"{self.URL}/{ruta}", datos=datos, cabeceras=self._cab, espera=90))
        except urllib.error.HTTPError as e:
            if e.code in (401, 432, 433):
                raise SinPresupuesto(f"Tavily respondió {e.code}: clave inválida o plan agotado") from e
            raise ErrorTavily(f"Tavily respondió {e.code}") from e
        except (OSError, ValueError) as e:
            raise ErrorTavily(f"Tavily no respondió: {e}") from e
        self.creditos += costo
        return r

    def buscar(self, consulta: str, dominio: str) -> tuple[list[dict], bool]:
        """Resultados con el texto completo de cada página, y si ese texto es reciente (HORAS_FRESCURA)."""
        datos = {"query": consulta, "include_domains": [dominio], "search_depth": "basic",
                 "max_results": 20, "include_raw_content": "markdown", "include_answer": False}
        try:
            return self._llamar("search", {**datos, "max_age_hours": HORAS_FRESCURA}, 1).get("results") or [], True
        except ErrorTavily as e:
            if "434" not in str(e):     # 434 = sin capacidad para lectura en vivo en el plan gratis
                raise
        return self._llamar("search", datos, 1).get("results") or [], False

    def extraer(self, urls: list[str]) -> list[dict]:
        r = self._llamar("extract", {"urls": urls, "extract_depth": "basic", "format": "markdown"}, len(urls) / 5)
        return r.get("results") or []


class LectorDirecto:
    """Un lector por tienda: pausa entre páginas, tope de tiempo y robots.txt."""

    def __init__(self, tienda: Tienda, transporte=pedir):
        self.tienda, self._pedir, self.bloqueada = tienda, transporte, tienda.lector == "tavily"
        self._robots: urllib.robotparser.RobotFileParser | None = None
        self._ultima = 0.0

    def _permitida(self, url: str) -> bool:
        if self._robots is None:
            self._robots = urllib.robotparser.RobotFileParser()
            p = urllib.parse.urlsplit(url)
            try:
                self._robots.parse(self._pedir(f"{p.scheme}://{p.netloc}/robots.txt").splitlines())
            except urllib.error.HTTPError as e:
                if e.code in (401, 403, 429) or e.code >= 500:
                    self._robots.disallow_all = True
                else:
                    self._robots.allow_all = True
            except OSError:
                self._robots.disallow_all = True
        return self._robots.can_fetch(USER_AGENT, url)

    def leer(self, url: str) -> str | None:
        if self.bloqueada:
            return None
        if self.tienda.lector == "vtex":
            p = urllib.parse.urlsplit(url)
            url = f"{p.scheme}://{p.netloc}/api/catalog_system/pub/products/search{p.path}"
        if not self._permitida(url):
            self.bloqueada = self._robots.disallow_all
            return None
        time.sleep(max(0.0, self.tienda.pausa - (time.monotonic() - self._ultima)))
        self._ultima = time.monotonic()
        try:
            return self._pedir(url)
        except urllib.error.HTTPError as e:
            self.bloqueada = e.code in (401, 403, 429)
        except (OSError, ValueError):
            pass
        return None


class SoloTodo:
    def __init__(self, transporte=pedir, pausa: float = 0.3, max_llamadas: int = 300):
        self._pedir, self._pausa, self.restantes = transporte, pausa, max_llamadas

    def _get(self, ruta: str, params: list[tuple[str, object]]):
        if self.restantes <= 0:
            return None
        self.restantes -= 1
        time.sleep(self._pausa)
        try:
            return json.loads(self._pedir(f"{SOLOTODO_API}/{ruta}?{urllib.parse.urlencode(params)}"))
        except (OSError, ValueError):      # incluye 404: producto sin equivalente en SoloTodo
            return None

    def por_url(self, url: str) -> int | None:
        r = self._get("entities/by_url/", [("url", url)])
        return ((r or {}).get("product") or {}).get("id") if isinstance(r, dict) else None

    def buscar_perfumes(self, consulta: str) -> list[dict]:
        r = self._get("products/", [("search", consulta), ("category", SOLOTODO_PERFUMES), ("page_size", 20)])
        filas = r.get("results") if isinstance(r, dict) else None
        return [f for f in filas or [] if f.get("category_id") == SOLOTODO_PERFUMES]

    def ofertas(self, ids: list[int]) -> list[dict]:
        salida = []
        for i in range(0, len(ids), 20):
            grupo = ids[i:i + 20]
            r = self._get("products/available_entities/", [("ids", x) for x in grupo])
            filas = r.get("results") if isinstance(r, dict) else None
            salida += [f for f in filas or [] if f["product"]["id"] in grupo]
        return salida
