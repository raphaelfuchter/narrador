import unittest

from worker import (ALTURA, LARGURA, VOZES, Filtro, conf_removedor, escolher_voz, limpar,
                    recorte_pgm, separar_falante)


class TestWorker(unittest.TestCase):
    def test_limpar(self):
        self.assertEqual(limpar("  Vamos   embora. "), "Vamos embora.")
        self.assertEqual(limpar(" |, ~ "), "")

    def test_separar_falante(self):
        self.assertEqual(separar_falante("Arthur: Vamos embora."), ("Arthur", "Vamos embora."))
        self.assertEqual(separar_falante("Mary-Beth: Oi."), ("Mary-Beth", "Oi."))
        self.assertEqual(separar_falante("Sem nome aqui."), ("", "Sem nome aqui."))
        self.assertEqual(separar_falante("Isto é longo demais pra nome: texto"),
                         ("", "Isto é longo demais pra nome: texto"))

    def test_filtro_fala_so_estavel_e_uma_vez(self):
        f = Filtro()
        self.assertIsNone(f.novo("Vamos"))
        self.assertIsNone(f.novo("Vamos embora daqui, Dutch."))
        self.assertEqual(f.novo("Vamos embora daqui, Dutch."), "Vamos embora daqui, Dutch.")
        self.assertIsNone(f.novo("Vamos embora daqui, Dutch!"))  # variação de OCR
        self.assertIsNone(f.novo(""))
        self.assertIsNone(f.novo("Tenho um plano."))
        self.assertEqual(f.novo("Tenho um plano."), "Tenho um plano.")

    def test_filtro_marca_inicio_da_legenda(self):
        f = Filtro()
        f.novo("Vam", 1.0)
        f.novo("Vamos embora daqui.", 1.5)
        self.assertEqual(f.novo("Vamos embora daqui.", 2.0), "Vamos embora daqui.")
        self.assertEqual(f.inicio_falada, 1.0)  # quando a legenda surgiu, não quando estabilizou
        f.novo("", 3.0)
        f.novo("Outra fala.", 4.0)
        self.assertEqual(f.novo("Outra fala.", 4.5), "Outra fala.")
        self.assertEqual(f.inicio_falada, 4.0)

    def test_escolher_voz(self):
        conhecidos = {"Arthur": "M3", "Sadie": "F3"}
        self.assertEqual(escolher_voz("Arlhur", conhecidos, "M1"), ("Arthur", "M3"))  # erro de OCR
        self.assertEqual(escolher_voz("SADIE", conhecidos, "M1"), ("Sadie", "F3"))
        self.assertEqual(escolher_voz("", conhecidos, "M2"), ("", "M2"))
        nome, voz = escolher_voz("Estranho", conhecidos, "M1")
        self.assertEqual(nome, "Estranho")
        self.assertTrue(voz.startswith("M") and voz in VOZES)
        self.assertEqual(escolher_voz("Estranho", conhecidos, "M1")[1], voz)  # sempre a mesma

    def test_recorte_pgm(self):
        pgm = recorte_pgm(bytes([250]) * (LARGURA * ALTURA), 0.25, 200)
        cab = f"P5 {LARGURA} {ALTURA - int(ALTURA * 0.75)} 255\n".encode()
        self.assertTrue(pgm.startswith(cab))
        self.assertEqual(set(pgm[len(cab):]), {0})

    def test_conf_removedor(self):
        c = conf_removedor("/x/dfn.so", "alsa_output.pci", 0.02)
        self.assertIn('target.object = "alsa_output.pci"', c)  # saída real, senão vira loop
        self.assertIn('"Gain 2" = -1.0', c)
        self.assertEqual(c.count("{"), c.count("}"))


if __name__ == "__main__":
    unittest.main()
