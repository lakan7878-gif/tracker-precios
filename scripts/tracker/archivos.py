"""Lectura y escritura de data/*.json. Un producto por línea para que los commits diarios sean livianos."""
from __future__ import annotations

import json
from pathlib import Path

from .motor import historial_vacio

RAIZ = Path(__file__).resolve().parents[2]
HISTORIAL, OFERTAS = RAIZ / "data" / "history.json", RAIZ / "data" / "deals.json"


def _json(x) -> str:
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"))


def cargar_historial(ruta: Path = HISTORIAL) -> dict:
    if not ruta.exists():
        return historial_vacio()
    h = json.loads(ruta.read_text(encoding="utf-8"))
    # Los datos de prueba nunca se mezclan con precios reales: contaminarían las medianas.
    return historial_vacio() if h.get("demo") else h


def _guardar(ruta: Path, texto: str) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(texto, encoding="utf-8", newline="\n")
    tmp.replace(ruta)


def guardar_historial(h: dict, ruta: Path = HISTORIAL) -> None:
    filas = ",\n".join(f"{_json(pid)}:{_json(p)}" for pid, p in sorted(h["productos"].items()))
    cabeza = _json({k: v for k, v in h.items() if k != "productos"})[:-1]
    _guardar(ruta, f'{cabeza},"productos":{{\n{filas}\n}}}}\n')


def guardar_ofertas(d: dict, ruta: Path = OFERTAS) -> None:
    filas = ",\n".join(_json(o) for o in d["ofertas"])
    cabeza = json.dumps({k: v for k, v in d.items() if k != "ofertas"}, ensure_ascii=False, indent=1)[:-2]
    _guardar(ruta, f'{cabeza},\n "ofertas": [\n{filas}\n]}}\n')
