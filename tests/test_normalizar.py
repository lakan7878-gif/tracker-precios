import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from tracker.normalizar import (atributos_perfume, clave_general, clave_perfume, formato_perfume_excluido,  # noqa: E402
                                motivo_no_nuevo, precio_100ml)


def clave(titulo):
    return clave_perfume(titulo, atributos_perfume(titulo))


class Reacondicionados(unittest.TestCase):
    def test_todos_los_terminos_en_cualquier_campo(self):
        for termino in ("Reacondicionado", "reacondicionada", "REFURBISHED", "Open Box", "open-box", "caja abierta",
                        "Exhibición", "usado", "Seminuevo", "semi nuevo", "Grado A", "grado b", "Segunda Selección"):
            with self.subTest(termino):
                self.assertTrue(motivo_no_nuevo(titulo=f"Notebook Lenovo {termino} 16GB"))
                self.assertTrue(motivo_no_nuevo(descripcion=f"Equipo {termino}, garantía 6 meses"))
                self.assertTrue(motivo_no_nuevo(condicion=termino))
        self.assertTrue(motivo_no_nuevo(url="https://x.cl/producto/notebook-dell-open-box-p1"))
        self.assertTrue(motivo_no_nuevo(url="https://x.cl/iphone-13-grado-a"))

    def test_condicion_schema_org(self):
        for mala in ("RefurbishedCondition", "UsedCondition", "DamagedCondition"):
            self.assertTrue(motivo_no_nuevo(condicion=f"https://schema.org/{mala}"))
        self.assertIsNone(motivo_no_nuevo(condicion="https://schema.org/NewCondition"))

    def test_no_confunde_palabras_que_los_contienen(self):
        for ok in ("Parlante integrado a pared", "Efecto causado por luz", "Refrigerador nuevo", "Monitor LG 24"):
            self.assertIsNone(motivo_no_nuevo(titulo=ok), ok)


class Perfumes(unittest.TestCase):
    def test_atributos(self):
        casos = {
            "Armani Code Eau de Toilette 50 ml – Giorgio Armani": (50, "EDT", False),
            "LATTAFA Asad Hombre EDP 100 ML (H)": (100, "EDP", False),
            "Nishane Hacivat Extrait de Parfum 100ml": (100, "Extrait", False),
            "Versace Eros EDT 200ml TESTER": (200, "EDT", True),
            "Dior Sauvage Parfum 60 ml": (60, "Parfum", False),
            "Giorgio Armani Code Eau de Toilette (Eau de Toilette (EDT) / 125 mL)": (125, "EDT", False),
            "Dolce Light Blue EDT 7.5 ml": (7.5, "EDT", False),
        }
        for titulo, esperado in casos.items():
            a = atributos_perfume(titulo)
            self.assertEqual((a["ml"], a["concentracion"], a["tester"]), esperado, titulo)

    def test_volumen_desde_la_url(self):
        a = atributos_perfume("Yara Lattafa", "https://silkperfumes.cl/products/lattafa-yara-edp-100-ml")
        self.assertEqual((a["ml"], a["concentracion"]), (100, "EDP"))

    def test_estuche_no_tiene_volumen_comparable(self):
        a = atributos_perfume("Armaf Tag Her Estuche EDP 100 ml + Loción 100 ml")
        self.assertTrue(a["estuche"])
        self.assertIsNone(a["ml"])
        self.assertTrue(atributos_perfume("CH La Bomba EDP 30 ml + EDP 11 ml")["estuche"])

    def test_formatos_excluidos(self):
        for t in ("Decant Creed Aventus 5 ml", "Muestra Dior", "Miniatura Eros 5ml", "Vial 2 ml", "Body Mist Yara",
                  "Desodorante Invictus", "After Shave Boss", "Aftershave Boss", "Shower Gel CK"):
            self.assertTrue(formato_perfume_excluido(t), t)
        self.assertIsNone(formato_perfume_excluido("Versace Eros EDT 100 ml"))

    def test_precio_por_100ml(self):
        self.assertEqual(precio_100ml(30000, 50), 60000)
        self.assertEqual(precio_100ml(60000, 200), 30000)
        self.assertIsNone(precio_100ml(60000, None))


class Claves(unittest.TestCase):
    def test_mismo_perfume_escrito_distinto(self):
        iguales = ["Armani Code Eau de Toilette 50 ml – Giorgio Armani", "Giorgio Armani Code EDT 50ML Hombre",
                   "Giorgio Armani Code Eau de Toilette (Eau de Toilette (EDT) / 50 mL)"]
        self.assertEqual(len({clave(t) for t in iguales}), 1)
        self.assertEqual(clave("Paco Rabanne One Million EDT 100 ml"), clave("Rabanne 1 Million Eau de Toilette 100ml"))

    def test_perfumes_distintos_no_se_mezclan(self):
        base = "Armani Code EDT 50 ml"
        for otro in ("Armani Code EDP 50 ml", "Armani Code EDT 100 ml", "Armani Code EDT 50 ml Tester",
                     "Armani Code Absolu EDT 50 ml", "Le Male Le Parfum EDP 50 ml"):
            self.assertNotEqual(clave(base), clave(otro), otro)
        self.assertNotEqual(clave("JPG Le Male EDP 125 ml"), clave("JPG Le Male Le Parfum EDP 125 ml"))

    def test_sin_datos_no_hay_clave(self):
        self.assertIsNone(clave("Armani Code"))
        self.assertIsNone(clave("Estuche Armani Code EDT 50 ml"))
        self.assertIsNone(clave_general("Polera algodón hombre negra"))
        self.assertTrue(clave_general("SSD Kingston NV3 SNV3S/1000G 1TB"))


if __name__ == "__main__":
    unittest.main()
