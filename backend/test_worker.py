import unittest

from worker import (ALTURA, LARGURA, VOZES, Filtro, conf_removedor, escolher_voz, frases, ganhos, limpar,
                    streams_de_saida,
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
        import numpy as np
        quadro = np.zeros((ALTURA, LARGURA), np.uint8)
        self.assertIsNone(recorte_pgm(quadro.tobytes(), 0.25, 200))  # sem legenda: nem chama OCR
        quadro[650:670, 400:700] = 250  # "legenda" clara
        pgm = recorte_pgm(quadro.tobytes(), 0.25, 200)
        cab = f"P5 {300 + 16} {20 + 16} 255\n".encode()  # cortado em volta do texto (+8 px)
        self.assertTrue(pgm.startswith(cab))
        corpo = np.frombuffer(pgm[len(cab):], np.uint8).reshape(36, 316)
        self.assertEqual(corpo[8:28, 8:308].max(), 0)  # texto claro virou preto
        self.assertEqual(corpo[0].min(), 255)          # margem branca

    def test_frases(self):
        self.assertEqual(frases("Oi."), ["Oi."])
        self.assertEqual(frases("Vamos embora daqui agora. Eu tenho um plano muito bom, Dutch!"),
                         ["Vamos embora daqui agora.", "Eu tenho um plano muito bom, Dutch!"])
        self.assertEqual(frases("Sim. Não. Talvez seja melhor esperar a noite."),
                         ["Sim. Não. Talvez seja melhor esperar a noite."])
        self.assertEqual(frases("Escuta aqui, meu amigo, se você quer sair vivo dessa cidade, fique quieto."),
                         ["Escuta aqui, meu amigo,", "se você quer sair vivo dessa cidade, fique quieto."])

    def test_streams_de_saida(self):
        no = lambda i, classe, nome: {"id": i, "info": {"props": {"media.class": classe, "node.name": nome}}}
        dump = [no(1, "Stream/Output/Audio", "RDR2"), no(2, "Stream/Output/Audio", "subvoice_voz"),
                no(3, "Stream/Output/Audio", "subvoice_jogo_saida"), no(4, "Audio/Sink", "alsa_output"),
                no(5, "Stream/Input/Audio", "pw-record"), {"id": 6, "type": "Metadata"}]
        self.assertEqual(list(streams_de_saida(dump)), [1])  # nunca mexe na nossa voz nem no filtro

    def test_ganhos(self):
        g = ganhos(centro=0.0, geral=1.0)
        self.assertEqual(g["mixL:Gain 2"], 0.0)   # canal central (diálogos) cortado
        self.assertEqual(g["mixR:Gain 1"], 1.0)   # frente intacta
        g = ganhos(centro=1.0, geral=0.5)
        self.assertEqual(g["mixL:Gain 1"], 0.5)   # jogo todo abaixado enquanto narra
        self.assertEqual(g["mixR:Gain 2"], 0.3535)

    def test_conf_removedor(self):
        c = conf_removedor("alsa_output.pci", ganhos(0.0, 1.0))
        self.assertIn('target.object = "alsa_output.pci"', c)  # saída real, senão vira loop
        self.assertIn("audio.channels = 6 audio.position = [ FL FR FC LFE SL SR ]", c)
        self.assertIn('"Gain 2" = 0.0', c)
        self.assertIn("libpipewire-module-protocol-native", c)
        self.assertEqual(c.count("{"), c.count("}"))
        self.assertEqual(c.count("["), c.count("]"))

if __name__ == "__main__":
    unittest.main()
