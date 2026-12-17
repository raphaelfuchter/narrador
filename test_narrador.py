import unittest

from narrador import Filtro, limpar, recorte_pgm, LARGURA, ALTURA


class TestNarrador(unittest.TestCase):
    def test_limpar_tira_falante_e_lixo(self):
        self.assertEqual(limpar("Arthur:  Vamos   embora."), "Vamos embora.")
        self.assertEqual(limpar(" |, ~ "), "")

    def test_filtro_fala_so_estavel_e_uma_vez(self):
        f = Filtro()
        self.assertIsNone(f.novo("Vamos"))                      # ainda rolando
        self.assertIsNone(f.novo("Vamos embora daqui, Dutch."))  # mudou: espera repetir
        self.assertEqual(f.novo("Vamos embora daqui, Dutch."), "Vamos embora daqui, Dutch.")
        self.assertIsNone(f.novo("Vamos embora daqui, Dutch!"))  # variação de OCR
        self.assertIsNone(f.novo(""))
        self.assertIsNone(f.novo("Tenho um plano."))
        self.assertEqual(f.novo("Tenho um plano."), "Tenho um plano.")

    def test_recorte_pgm(self):
        quadro = bytes([250]) * (LARGURA * ALTURA)
        pgm = recorte_pgm(quadro, 0.25, 200)
        cab = f"P5 {LARGURA} {ALTURA - int(ALTURA * 0.75)} 255\n".encode()
        self.assertTrue(pgm.startswith(cab))
        self.assertEqual(set(pgm[len(cab):]), {0})  # legenda clara vira preto


if __name__ == "__main__":
    unittest.main()
