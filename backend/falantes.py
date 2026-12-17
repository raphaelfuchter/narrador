"""Reconhece quem fala pela voz original do jogo, para jogos sem nome na legenda.

Cada personagem vira uma "impressão de voz" (média de embeddings). Fala nova é comparada por
cosseno: parecida o bastante → mesmo personagem; senão → personagem novo ("Voz 3"), com voz pt-BR
masculina ou feminina conforme o tom (F0) e a menos usada do grupo."""
import json
import os

import numpy as np

TAXA = 16000
F0_FEMININO = 165.0  # Hz; vozes masculinas ficam ~85–155, femininas ~165–255
MAX_N = 20  # depois disso a média muda devagar, sem "esquecer" o personagem


def tom(amostras, taxa=TAXA):
    """F0 mediano por autocorrelação em janelas de 40 ms com energia; 0 se não achar voz."""
    janela, f0s = int(0.04 * taxa), []
    lo, hi = int(taxa / 300), int(taxa / 70)
    for i in range(0, len(amostras) - janela, janela):
        x = amostras[i:i + janela] - amostras[i:i + janela].mean()
        if np.sqrt(np.mean(x ** 2)) < 0.01:
            continue
        ac = np.correlate(x, x, "full")[janela - 1:]
        atraso = lo + int(np.argmax(ac[lo:hi]))
        if ac[atraso] > 0.3 * ac[0]:
            f0s.append(taxa / atraso)
    return float(np.median(f0s)) if len(f0s) >= 3 else 0.0


def tem_voz(amostras):
    return len(amostras) >= TAXA and np.sqrt(np.mean(amostras ** 2)) > 0.01


class Falantes:
    def __init__(self, caminho, vozes):
        self.caminho, self.vozes = caminho, vozes  # vozes: ids do catálogo (M1.., F1..)
        try:
            with open(caminho, encoding="utf-8") as f:
                dados = json.load(f)
        except (OSError, ValueError):
            dados = {}
        self.p = {n: {**d, "emb": np.array(d["emb"], dtype=np.float32)} for n, d in dados.items()}

    def _salvar(self):
        tmp = self.caminho + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({n: {**d, "emb": d["emb"].round(5).tolist()} for n, d in self.p.items()}, f)
        os.replace(tmp, self.caminho)

    def _melhor(self, emb):
        e = emb / np.linalg.norm(emb)
        notas = {n: float(e @ d["emb"] / np.linalg.norm(d["emb"])) for n, d in self.p.items()}
        return max(notas.items(), key=lambda x: x[1]) if notas else ("", -1.0)

    def _aprender(self, nome, emb):
        d = self.p[nome]
        d["emb"] = (d["emb"] * d["n"] + emb) / (d["n"] + 1)
        d["n"] = min(d["n"] + 1, MAX_N)

    def _voz_livre(self, feminina):
        grupo = sorted(v for v in self.vozes if v.startswith("F" if feminina else "M"))
        usadas = [d["voz"] for d in self.p.values()]
        return min(grupo, key=lambda v: (usadas.count(v), grupo.index(v)))

    def quem(self, emb, f0, limiar, nome=""):
        """Devolve (nome, voz_sugerida). Com nome (veio da legenda) só aprende a voz dele."""
        if nome:
            if nome in self.p:
                self._aprender(nome, emb)
            else:
                self.p[nome] = {"emb": emb, "n": 1, "voz": self._voz_livre(f0 > F0_FEMININO)}
            self._salvar()
            return nome, self.p[nome]["voz"]
        achado, nota = self._melhor(emb)
        if nota >= limiar:
            self._aprender(achado, emb)
        else:
            achado = f"Voz {len([n for n in self.p if n.startswith('Voz ')]) + 1}"
            self.p[achado] = {"emb": emb, "n": 1, "voz": self._voz_livre(f0 > F0_FEMININO)}
        self._salvar()
        return achado, self.p[achado]["voz"]
