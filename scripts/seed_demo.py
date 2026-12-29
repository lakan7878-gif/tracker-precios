#!/usr/bin/env python3
"""Regenera los datos de prueba (precios inventados) pasando por el motor real.

La primera corrida de update_deals.py los descarta: van marcados con "demo": true."""
import random
import sys
from datetime import timedelta

from tracker.archivos import guardar_historial, guardar_ofertas
from tracker.config import ELECTRONICA, PERFUMES, ROPA, TIENDAS
from tracker.lectores import Observacion
from tracker.motor import evaluar, excluir, historial_vacio, registrar
from update_deals import ahora_chile

# tienda, título, categoría, precio hoy, con tarjeta, tachado, precio habitual, días de historial, otros
PRODUCTOS = [
    ("silk", "Giorgio Armani Acqua di Giò Profondo EDP 100 ml Hombre", PERFUMES, 52990, None, 129990, 109990, 30, {}),
    ("elite", "Lattafa Asad EDP 100 ml Hombre", PERFUMES, 16990, None, 42990, 36990, 30, {}),
    ("zona", "Nishane Hacivat Extrait de Parfum 100 ml", PERFUMES, 119990, 125990, 299990, 269990, 24, {}),
    ("perfumisimo", "Versace Eros EDT 100 ml Hombre Tester", PERFUMES, 29990, None, 69990, 61990, 18, {}),
    ("myshop", "SSD Kingston NV3 1 TB NVMe PCIe 4.0 SNV3S/1000G", ELECTRONICA, 34990, 36890, 79990, None, 0,
     {"solotodo": (900001, {"12": 71990, "4": 72990, "34": 76990})}),
    ("pcfactory", "Mouse Logitech G Pro X Superlight 2 Negro", ELECTRONICA, 69990, 72990, 129990, None, 0,
     {"solotodo": (900002, {"5144": 119990, "9": 134990, "18": 139990})}),
    ("bip", "Monitor LG 24MS500-B 24\" IPS Full HD 100 Hz", ELECTRONICA, 84990, 87630, 219990, 89990, 30, {}),
    ("kliper", "Polera Lacoste algodón pima TH6709 hombre", ROPA, 27990, None, 74990, 69990, 28, {}),
    ("surprice", "Parka Mammut Whitehorn IN Hooded mujer 1013-01080", ROPA, 89990, None, 249990, 229990, 30, {}),
    ("falabella", "Zapatilla urbana cuero blanca hombre", ROPA, 39990, None, 119990, 44990, 21,
     {"vendedor": "Vendedor externo de prueba", "oficial": False}),
]
EXCLUIDOS = [
    ("falabella", "Notebook Lenovo ThinkPad T480 i5 16 GB Reacondicionado Grado A", ELECTRONICA, 189990),
    ("zona", "Decant Nishane Hacivat Extrait 5 ml", PERFUMES, 14990),
]


def main() -> None:
    azar, ahora = random.Random(787), ahora_chile()
    hoy, historial, mercado = ahora.date(), historial_vacio(), {}
    historial.update(demo=True, actualizado=ahora.isoformat(timespec="minutes"))

    for id_tienda, titulo, categoria, precio, tarjeta, tachado, habitual, dias, otros in PRODUCTOS:
        comun = dict(tienda=id_tienda, ficha=titulo, titulo=titulo, categoria=categoria,
                     url=f"https://{TIENDAS[id_tienda].dominio}/", dual=bool(tarjeta),
                     vendedor=otros.get("vendedor", TIENDAS[id_tienda].nombre), oficial=otros.get("oficial", True))
        if "solotodo" in otros:
            comun["solotodo_id"], mercado[otros["solotodo"][0]] = otros["solotodo"]
        nivel = habitual
        for d in range(dias, 0, -1):
            if azar.random() < 0.18:       # las tiendas mueven el precio cada varios días, no todos
                nivel = round(habitual * azar.choice((0.92, 0.95, 1, 1, 1, 1.04)) / 1000) * 1000 - 10
            recargo = tarjeta and round(nivel * tarjeta / precio / 10) * 10
            registrar(historial, Observacion(precio=nivel, precio_tarjeta=recargo, tachado=None, **comun),
                      hoy - timedelta(days=d))
        registrar(historial, Observacion(precio=precio, precio_tarjeta=tarjeta, tachado=tachado, **comun), hoy)

    excluidos = []
    for id_tienda, titulo, categoria, precio in EXCLUIDOS:
        motivo, detalle = excluir(Observacion(tienda=id_tienda, ficha=titulo, url="", titulo=titulo,
                                              categoria=categoria, precio=precio))
        excluidos.append({"titulo": titulo, "tienda": TIENDAS[id_tienda].nombre, "motivo": motivo, "detalle": detalle})

    resultado = evaluar(historial, mercado, hoy, excluidos)
    guardar_historial(historial)
    guardar_ofertas(resultado)
    for o in resultado["ofertas"]:
        print(f"{o['descuento_real']:>5}%  real={o['oferta_real']!s:<5} inflado={o['posible_inflado']!s:<5} "
              f"{o['tienda']['nombre']:<14} {o['titulo'][:46]:<46} ref={o['referencia']} {o['verificaciones']}")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
