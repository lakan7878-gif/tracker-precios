#!/usr/bin/env python3
"""Actualización diaria de Tracker Precios Chile. Solo biblioteca estándar, sin LLM.

  python scripts/update_deals.py                corrida normal (requiere TAVILY_API_KEY)
  python scripts/update_deals.py --sin-tavily   solo relee productos conocidos y SoloTodo
  python scripts/update_deals.py --simular      no escribe archivos
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

from tracker import config as c
from tracker.archivos import cargar_historial, guardar_historial, guardar_ofertas
from tracker.fuentes import ErrorTavily, LectorDirecto, SinPresupuesto, SoloTodo, Tavily, pedir
from tracker.lectores import (Observacion, enlaces_a_fichas, leer_html, leer_markdown, leer_solotodo, leer_vtex, muestra,
                              tienda_de_url)
from tracker.motor import categoria_real, evaluar, excluir, id_producto, podar, registrar
from tracker.normalizar import atributos_perfume, clave_perfume, consulta_perfume

DIAS_REINTENTO_SOLOTODO = 7


def ahora_chile() -> datetime:
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/Santiago"))
    except Exception:      # Windows sin tzdata
        return datetime.now(timezone(timedelta(hours=-3)))


def plan_busquedas(hoy: date) -> list[tuple[str, str, str]]:
    """Búsquedas de hoy: las fijas y un tramo de las rotativas. Cambian de término cada vez que se usan."""
    n, cupos = hoy.toordinal(), c.BUSQUEDAS_DIARIAS - len(c.BUSQUEDAS_FIJAS)
    ciclo = max(1, -(-len(c.BUSQUEDAS_ROTATIVAS) // cupos))
    tramo = c.BUSQUEDAS_ROTATIVAS[(n % ciclo) * cupos:][:cupos]
    return ([(t, cat, q[n % len(q)]) for t, cat, q in c.BUSQUEDAS_FIJAS]
            + [(t, cat, q[(n // ciclo) % len(q)]) for t, cat, q in tramo])


class Corrida:
    def __init__(self, historial: dict, hoy: date, tavily: Tavily | None, solotodo: SoloTodo, transporte=pedir):
        self.h, self.hoy, self.tavily, self.st, self.transporte = historial, hoy, tavily, solotodo, transporte
        self.pendientes: dict[str, dict[str, tuple[str, str]]] = {}   # tienda → ficha → (url, categoría)
        self.respaldo: dict[tuple[str, str], Observacion] = {}        # lo que Tavily leyó al buscar
        self.conocidos: dict[tuple[str, str], int] = {}               # (tienda, ficha) → turno de lectura
        self.solotodo_ids: dict[int, None] = {}
        self.excluidos: dict[tuple[str, str], dict] = {}
        self.vistos_hoy: set[str] = set()
        self.de_tavily: set[str] = set()      # leídos de una copia, que puede tener horas
        self.muestras: dict[tuple[str, str], str] = {}
        self.avisos: list[str] = []

    # 1. Descubrir ----------------------------------------------------------
    def buscar(self) -> None:
        for id_tienda, categoria, consulta in plan_busquedas(self.hoy) if self.tavily else []:
            try:
                resultados, fresco = self.tavily.buscar(consulta, c.dominio_busqueda(id_tienda))
            except SinPresupuesto as e:
                self.avisos.append(f"Búsquedas detenidas: {e}")
                return
            except ErrorTavily as e:
                self.avisos.append(f"{id_tienda} «{consulta}»: {e}")
                continue
            print(f"  {id_tienda:<12} «{consulta}»: {len(resultados)} resultados")
            for r in resultados:
                self._resultado(r, categoria, fresco)

    def _resultado(self, r: dict, categoria: str, fresco: bool) -> None:
        url, texto = r.get("url") or "", r.get("raw_content") or ""
        if c.SOLOTODO_DOMINIO in url:
            for i in re.findall(r"solotodo\.cl/products/(\d+)", f"{url} {texto}")[:40]:
                self.solotodo_ids[int(i)] = None
            return
        t = tienda_de_url(url)
        if not t:
            return
        ficha = t.identificar(url)
        if not ficha:
            for enlace in enlaces_a_fichas(t, url, texto)[:30]:
                self._anotar(t, enlace, categoria)
            return
        self._anotar(t, url if "product_id=" in url else url.split("?")[0], categoria)
        if fresco:      # un texto viejo sirve para descubrir la ficha, no para informar su precio
            for o in leer_markdown(t, url, r.get("title") or "", texto, categoria):
                self.respaldo[(t.id, ficha)] = o
                self.muestras[(o.tienda, o.ficha)] = muestra(texto, o.titulo)

    def _anotar(self, t: c.Tienda, url: str, categoria: str) -> None:
        self.pendientes.setdefault(t.id, {}).setdefault(t.identificar(url), (url, categoria))

    def agregar_conocidos(self) -> None:
        """Relee lo ya seguido: sin esto no habría 30 días de precios del mismo producto.
        Primero perfumes y, dentro de cada rubro, lo que lleva más tiempo sin leerse."""
        orden = sorted(self.h["productos"].values(),
                       key=lambda p: (p["categoria"] != c.PERFUMES, p["obs"][-1]["f"]))
        for p in orden:
            if p.get("solotodo_id"):
                self.solotodo_ids[p["solotodo_id"]] = None
            t = c.TIENDAS[p["tienda"]]
            self._anotar(t, p["url"], p["categoria"])
            self.conocidos.setdefault((t.id, t.identificar(p["url"])), len(self.conocidos))

    def _cola(self, t: c.Tienda) -> list[tuple[str, tuple[str, str]]]:
        """Reparte el cupo de la tienda para que lo nuevo no desplace a lo seguido, ni al revés."""
        turno = lambda ficha: self.conocidos.get((t.id, ficha))  # noqa: E731
        fichas = self.pendientes[t.id].items()
        viejas = sorted((f for f in fichas if turno(f[0]) is not None), key=lambda f: turno(f[0]))
        nuevas = [f for f in fichas if turno(f[0]) is None]
        cupo = min(c.MAX_FICHAS_POR_TIENDA, int(c.SEGUNDOS_POR_TIENDA / max(t.pausa, 0.5)))
        reserva = int(cupo * c.PARTE_CONOCIDOS)
        return viejas[:reserva] + nuevas + viejas[reserva:]

    # 2. Leer precios -------------------------------------------------------
    def leer(self) -> None:
        with ThreadPoolExecutor(max_workers=12) as hilos:
            por_tienda = list(hilos.map(lambda i: self._leer_tienda(c.TIENDAS[i]), self.pendientes))
        faltantes: list[tuple[c.Tienda, str, str]] = []
        for observaciones, sin_leer in por_tienda:
            self._registrar(observaciones)
            for t, ficha, url, categoria in sin_leer:
                if (t.id, ficha) in self.respaldo:
                    self._registrar([self.respaldo[(t.id, ficha)]], tavily=True)
                else:
                    faltantes.append((t, url, categoria))
        self._extraer(faltantes)

    def _leer_tienda(self, t: c.Tienda):
        lector, limite = LectorDirecto(t, self.transporte), time.monotonic() + c.SEGUNDOS_POR_TIENDA
        observaciones, sin_leer = [], []
        for n, (ficha, (url, categoria)) in enumerate(self._cola(t)):
            pagina = None
            if n < c.MAX_FICHAS_POR_TIENDA and time.monotonic() < limite:
                pagina = lector.leer(url)
            leidas = (leer_vtex if t.lector == "vtex" else leer_html)(t, url, pagina, categoria) if pagina else []
            observaciones += leidas
            if not leidas:
                sin_leer.append((t, ficha, url, categoria))
        if lector.bloqueada and t.lector != "tavily":
            self.avisos.append(f"{t.nombre} no acepta lectura directa hoy; se usa Tavily")
        return observaciones, sin_leer

    def _extraer(self, faltantes: list[tuple[c.Tienda, str, str]]) -> None:
        if not self.tavily:
            return
        ultimo = len(self.conocidos)
        faltantes.sort(key=lambda f: (f[2] != c.PERFUMES,
                                      self.conocidos.get((f[0].id, f[0].identificar(f[1])), ultimo)))
        while faltantes:
            cupo = min(20, int((self.tavily.tope - self.tavily.creditos) * 5))
            if cupo < 1:
                self.avisos.append(f"{len(faltantes)} fichas quedaron para mañana por el tope de créditos")
                return
            lote, faltantes = faltantes[:cupo], faltantes[cupo:]
            categorias = {url: cat for _, url, cat in lote}
            try:
                paginas = self.tavily.extraer(list(categorias))
            except (SinPresupuesto, ErrorTavily) as e:
                self.avisos.append(f"Extracción detenida: {e}")
                return
            for r in paginas:
                t = tienda_de_url(r.get("url") or "")
                if not t:
                    continue
                texto = r.get("raw_content") or ""
                leidas = leer_markdown(t, r["url"], "", texto, categorias.get(r["url"], t.rubros[0]))
                for o in leidas:
                    o.sin_fecha = True
                    self.muestras[(o.tienda, o.ficha)] = muestra(texto, o.titulo)
                self._registrar(leidas, tavily=True)
                if not leidas:
                    self.excluidos[(t.id, t.identificar(r["url"]) or r["url"])] = {
                        "titulo": r["url"].split("?")[0].rstrip("/").split("/")[-1], "tienda": t.nombre,
                        "motivo": "ilegible", "detalle": "no se reconoció el precio", "muestra": muestra(texto, "")}

    def _registrar(self, observaciones: list[Observacion], tavily: bool = False, corrige: bool = False) -> None:
        """`corrige`: SoloTodo lee las tiendas varias veces al día, así que manda sobre una copia de Tavily."""
        for o in observaciones:
            categoria = categoria_real(o)
            pid = id_producto(o)
            corregir = corrige and pid in self.de_tavily
            if not categoria or (pid in self.vistos_hoy and not corregir):
                continue
            if corregir and self.h["productos"][pid]["obs"][-1]["p"] == o.precio and not excluir(o):
                self.h["productos"][pid]["obs"][-1].pop("c", None)
                continue        # coinciden: precio confirmado, y se conserva el tachado de la ficha
            o.categoria = categoria
            motivo = excluir(o)
            if motivo:
                self.excluidos[(o.tienda, o.ficha)] = {
                    "titulo": o.titulo, "tienda": c.TIENDAS[o.tienda].nombre,
                    "motivo": motivo[0], "detalle": motivo[1], "muestra": self.muestras.get((o.tienda, o.ficha))}
                if corregir:
                    self.vistos_hoy.discard(pid)
                    del self.h["productos"][pid]
                continue
            registrar(self.h, o, self.hoy)
            self.vistos_hoy.add(pid)
            self.excluidos.pop((o.tienda, o.ficha), None)
            (self.de_tavily.add if tavily else self.de_tavily.discard)(pid)

    # 3. Referencia de mercado ----------------------------------------------
    def consultar_solotodo(self) -> dict[int, dict[str, int]]:
        for pid in sorted(self.vistos_hoy, key=lambda i: self.h["productos"][i]["categoria"] != c.PERFUMES):
            self._emparejar(self.h["productos"][pid])
        mercado: dict[int, dict[str, int]] = {}
        for registro in self.st.ofertas(list(self.solotodo_ids)):
            prod = registro["product"]
            categoria = (c.PERFUMES if prod["category_id"] == c.SOLOTODO_PERFUMES else
                         c.ELECTRONICA if prod["category_id"] in c.SOLOTODO_ELECTRONICA else None)
            if categoria:
                observaciones, minimos = leer_solotodo(registro, categoria)
                mercado[prod["id"]] = minimos
                self._registrar(observaciones, corrige=True)
        return mercado

    def _emparejar(self, p: dict) -> None:
        """Busca el equivalente exacto en SoloTodo: por URL en electrónica, por clave en perfumes."""
        if p["categoria"] == c.ROPA:
            return
        if not p.get("solotodo_id"):
            intento = p.get("solotodo_intento")
            if intento and (self.hoy - date.fromisoformat(intento)).days < DIAS_REINTENTO_SOLOTODO:
                return
            encontrado = None
            if p["categoria"] == c.ELECTRONICA:
                encontrado = self.st.por_url(p["url"])
            elif p.get("clave") and not p["perfume"]["tester"]:
                iguales = [f for f in self.st.buscar_perfumes(consulta_perfume(p["titulo"]))
                           if self._misma_clave(p, f["name"])]
                encontrado = iguales[0]["id"] if len(iguales) == 1 else None
            if not encontrado:
                p["solotodo_intento"] = self.hoy.isoformat()
                return
            p["solotodo_id"] = encontrado
        self.solotodo_ids[p["solotodo_id"]] = None

    @staticmethod
    def _misma_clave(p: dict, nombre: str) -> bool:
        atr = atributos_perfume(nombre)
        generos = {atr["genero"], p["perfume"]["genero"]} - {None}
        return clave_perfume(nombre, atr) == p["clave"] and len(generos) < 2


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sin-tavily", action="store_true")
    ap.add_argument("--simular", action="store_true")
    args = ap.parse_args()

    clave = os.environ.get("TAVILY_API_KEY", "").strip()
    if not clave and not args.sin_tavily:
        print("Falta TAVILY_API_KEY. En GitHub: Settings → Secrets and variables → Actions.", file=sys.stderr)
        return 2

    ahora = ahora_chile()
    hoy, historial = ahora.date(), cargar_historial()
    tope = int(os.environ.get("TAVILY_MAX_CREDITOS") or c.CREDITOS_DIARIOS)
    tavily = None if args.sin_tavily else Tavily(clave, tope)
    corrida = Corrida(historial, hoy, tavily, SoloTodo())

    print(f"Tracker Precios Chile, {hoy.isoformat()}")
    corrida.buscar()
    corrida.agregar_conocidos()
    corrida.leer()
    mercado = corrida.consultar_solotodo()
    for aviso in corrida.avisos:
        print(f"  aviso: {aviso}")
    if tavily:
        print(f"  créditos Tavily usados: {tavily.creditos:.1f} de {tavily.tope}")
    if not corrida.vistos_hoy:
        print("No se leyó ningún precio hoy. Se conservan los datos anteriores.", file=sys.stderr)
        return 1

    podar(historial, hoy)
    historial["actualizado"] = ahora.isoformat(timespec="minutes")
    resultado = evaluar(historial, mercado, hoy, list(corrida.excluidos.values()), corrida.avisos)
    r = resultado["resumen"]
    print(f"  {r['revisados']} revisados, {r['ofertas_reales']} ofertas reales ≥50%, "
          f"{r['posibles_inflados']} posibles inflados, filtrados: {r['filtrados']}")
    for tienda, cuenta in r["por_tienda"].items():
        print(f"    {tienda:<16} {cuenta}")
    if not args.simular:
        guardar_historial(historial)
        guardar_ofertas(resultado)
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
