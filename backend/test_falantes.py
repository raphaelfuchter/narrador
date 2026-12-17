import os
import tempfile
import unittest

import numpy as np

from falantes import Falantes, tem_voz, tom

VOZES = ["M1", "M2", "M3", "F1", "F2"]


def seno(f0, s=1.5, taxa=16000):
    t = np.arange(int(s * taxa)) / taxa
    return (0.3 * np.sin(2 * np.pi * f0 * t)).astype(np.float32)


class TestFalantes(unittest.TestCase):
    def setUp(self):
        self.arq = os.path.join(tempfile.mkdtemp(), "f.json")
        rng = np.random.default_rng(1)
        self.a, self.b = rng.normal(size=192).astype(np.float32), rng.normal(size=192).astype(np.float32)
        self.ruido = lambda: rng.normal(scale=0.3, size=192).astype(np.float32)

    def test_tom(self):
        self.assertAlmostEqual(tom(seno(120)), 120, delta=5)
        self.assertAlmostEqual(tom(seno(220)), 220, delta=8)
        self.assertEqual(tom(np.zeros(16000, np.float32)), 0.0)

    def test_tem_voz(self):
        self.assertTrue(tem_voz(seno(120)))
        self.assertFalse(tem_voz(np.zeros(16000, np.float32)))
        self.assertFalse(tem_voz(seno(120, s=0.5)))  # curto demais

    def test_mesma_voz_mesmo_personagem(self):
        f = Falantes(self.arq, VOZES)
        n1, v1 = f.quem(self.a, 110, 0.5)
        n2, v2 = f.quem(self.a + self.ruido(), 110, 0.5)
        n3, v3 = f.quem(self.b, 210, 0.5)
        self.assertEqual((n1, n2), ("Voz 1", "Voz 1"))
        self.assertEqual(v1, v2)
        self.assertEqual(n3, "Voz 2")
        self.assertTrue(v1.startswith("M") and v3.startswith("F"))  # pelo tom

    def test_vozes_diferentes_e_persistencia(self):
        f = Falantes(self.arq, VOZES)
        f.quem(self.a, 110, 0.5)
        _, v = f.quem(self.b, 110, 0.5)
        self.assertNotEqual(v, "M1")  # pega a menos usada do grupo
        f2 = Falantes(self.arq, VOZES)  # recarrega do disco
        self.assertEqual(f2.quem(self.b + self.ruido(), 110, 0.5)[0], "Voz 2")

    def test_nome_da_legenda_ensina_a_voz(self):
        f = Falantes(self.arq, VOZES)
        self.assertEqual(f.quem(self.a, 110, 0.5, nome="Arthur")[0], "Arthur")
        self.assertEqual(f.quem(self.a + self.ruido(), 110, 0.5)[0], "Arthur")  # depois, sem nome


if __name__ == "__main__":
    unittest.main()
