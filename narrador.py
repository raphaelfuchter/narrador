#!/usr/bin/env python3
"""Narrador: lê a legenda da tela por OCR e fala em pt-BR com voz offline (Piper)."""
import argparse
import difflib
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import wave

LARGURA, ALTURA = 1280, 720
NOME_FALANTE = re.compile(r"^[\wÀ-ÿ .'-]{1,25}:\s+")  # "Arthur: texto" -> "texto"


def limpar(texto):
    t = re.sub(r"\s+", " ", texto).strip()
    t = NOME_FALANTE.sub("", t)
    return t if len(re.findall(r"[A-Za-zÀ-ÿ]", t)) >= 3 else ""


def parecido(a, b, minimo):
    return bool(a and b) and difflib.SequenceMatcher(None, a, b).ratio() >= minimo


class Filtro:
    """Libera a legenda só quando ela se repete em 2 leituras seguidas (texto parou de rolar)
    e é diferente da última falada (OCR varia um pouco entre quadros)."""

    def __init__(self, minimo=0.85):
        self.minimo, self.anterior, self.falada = minimo, "", ""

    def novo(self, texto):
        t = limpar(texto)
        estavel = parecido(t, self.anterior, self.minimo)
        self.anterior = t
        if not estavel or parecido(t, self.falada, self.minimo):
            return None
        self.falada = t
        return t


def ocr(imagem):
    r = subprocess.run(["tesseract", "stdin", "stdout", "-l", "por", "--psm", "6"],
                       input=imagem, capture_output=True)
    return r.stdout.decode("utf-8", "ignore")


def quadros_gamescope(fps):
    """Quadros em tons de cinza do Modo Jogo, pelo stream PipeWire que o gamescope publica."""
    cmd = ["gst-launch-1.0", "-q", "pipewiresrc", "target-object=gamescope", "do-timestamp=true",
           "!", "videorate", "!", "videoconvert", "!", "videoscale", "!",
           f"video/x-raw,format=GRAY8,width={LARGURA},height={ALTURA},framerate={fps}/1",
           "!", "fdsink", "fd=1"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    tamanho = LARGURA * ALTURA
    while len(quadro := proc.stdout.read(tamanho)) == tamanho:
        yield quadro
    sys.exit(f"captura terminou (código {proc.wait()}). Está no Modo Jogo?")


def recorte_pgm(quadro, regiao, limiar):
    """Faixa de baixo da tela; legenda clara vira texto preto em fundo branco (melhor p/ OCR)."""
    topo = int(ALTURA * (1 - regiao))
    faixa = quadro[topo * LARGURA:]
    if limiar:
        faixa = faixa.translate(bytes(0 if i >= limiar else 255 for i in range(256)))
    return f"P5 {LARGURA} {ALTURA - topo} 255\n".encode() + faixa


def iniciar_voz(caminho, velocidade):
    from piper import PiperVoice, SynthesisConfig
    voz = PiperVoice.load(caminho)
    config = SynthesisConfig(length_scale=velocidade)
    tocador = next((p for p in ("pw-play", "aplay", "afplay") if shutil.which(p)), None)
    if not tocador:
        sys.exit("nenhum tocador de áudio (pw-play/aplay/afplay)")
    fila = queue.Queue()

    def falar():
        while True:
            texto = fila.get()
            with tempfile.NamedTemporaryFile(suffix=".wav") as f:
                with wave.open(f.name, "wb") as w:
                    voz.synthesize_wav(texto, w, syn_config=config)
                subprocess.run([tocador, f.name])
            fila.task_done()

    threading.Thread(target=falar, daemon=True).start()

    def enfileirar(texto):
        while not fila.empty():  # diálogo rápido: descarta o atrasado, fala o mais novo
            try:
                fila.get_nowait()
                fila.task_done()
            except queue.Empty:
                break
        fila.put(texto)

    return fila, enfileirar


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--voz", required=True, help="modelo Piper .onnx (ex.: pt_BR-faber-medium.onnx)")
    ap.add_argument("--regiao", type=float, default=0.25, help="fração de baixo da tela lida (0.25)")
    ap.add_argument("--fps", type=int, default=2, help="leituras por segundo (2)")
    ap.add_argument("--limiar", type=int, default=200, help="brilho mínimo da legenda; 0 desliga (200)")
    ap.add_argument("--velocidade", type=float, default=0.9, help="<1 fala mais rápido (0.9)")
    ap.add_argument("--imagem", help="testa com um print em vez da tela do jogo")
    a = ap.parse_args()

    fila, falar = iniciar_voz(a.voz, a.velocidade)
    if a.imagem:
        texto = limpar(ocr(open(a.imagem, "rb").read()))
        print(texto or "(nada lido)")
        if texto:
            falar(texto)
            fila.join()
        return

    filtro = Filtro()
    for quadro in quadros_gamescope(a.fps):
        if texto := filtro.novo(ocr(recorte_pgm(quadro, a.regiao, a.limiar))):
            print(texto, flush=True)
            falar(texto)


if __name__ == "__main__":
    main()
