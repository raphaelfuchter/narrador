#!/usr/bin/env python3
"""Processo do SubVoice: lê a legenda (OCR), escolhe a voz do personagem e fala em pt-BR.
Roda no venv do plugin; conversa com o main.py por linhas JSON no stdout."""
import argparse
import difflib
import json
import os
import queue
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import wave
import zlib
from collections import deque

AQUI = os.path.dirname(os.path.abspath(__file__))
VOZES = json.load(open(os.path.join(AQUI, "vozes.json"), encoding="utf-8"))
LARGURA, ALTURA = 1280, 720
FALANTE = re.compile(r"^([A-Za-zÀ-ÿ][\wÀ-ÿ.'-]*(?: [\wÀ-ÿ.'-]+){0,2}):\s*(.+)$")


def emitir(**evento):
    print(json.dumps(evento, ensure_ascii=False), flush=True)


# ---------- texto ----------

def limpar(texto):
    t = re.sub(r"\s+", " ", texto).strip()
    return t if len(re.findall(r"[A-Za-zÀ-ÿ]", t)) >= 3 else ""


def separar_falante(texto):
    """'Arthur: Vamos.' -> ('Arthur', 'Vamos.'); sem nome -> ('', texto)."""
    m = FALANTE.match(texto)
    return (m.group(1), m.group(2)) if m else ("", texto)


def parecido(a, b, minimo):
    return bool(a and b) and difflib.SequenceMatcher(None, a, b).ratio() >= minimo


class Filtro:
    """Libera a legenda só quando ela se repete em 2 leituras seguidas (parou de rolar)
    e é diferente da última falada (OCR varia um pouco entre quadros)."""

    def __init__(self, minimo=0.85):
        self.minimo, self.anterior, self.falada = minimo, "", ""
        self.inicio = None  # quando a legenda atual surgiu (≈ quando a fala original começou)
        self.inicio_falada = None

    def novo(self, texto, agora=0.0):
        t = limpar(texto)
        if not t:
            self.inicio = None
        elif self.inicio is None and not parecido(t, self.falada, self.minimo):
            self.inicio = agora
        estavel = parecido(t, self.anterior, self.minimo)
        self.anterior = t
        if not estavel or parecido(t, self.falada, self.minimo):
            return None
        self.falada, self.inicio_falada, self.inicio = t, self.inicio, None
        return t


def escolher_voz(nome, conhecidos, padrao):
    """conhecidos: {nome: voz} (perfil do jogo + escolhas do usuário). OCR erra letras do nome,
    então casa por semelhança; nome novo ganha voz masculina fixa pelo hash (trocável na tela)."""
    if not nome:
        return "", padrao
    chaves = {k.casefold(): k for k in conhecidos}
    achado = difflib.get_close_matches(nome.casefold(), list(chaves), n=1, cutoff=0.8)
    if achado:
        nome = chaves[achado[0]]
        return nome, conhecidos[nome]
    homens = sorted(k for k in VOZES if k.startswith("M"))
    return nome, homens[zlib.crc32(nome.casefold().encode()) % len(homens)]


# ---------- tela ----------

def ocr(imagem, tessdata):
    r = subprocess.run(["tesseract", "stdin", "stdout", "--tessdata-dir", tessdata,
                        "-l", "por", "--psm", "6"], input=imagem, capture_output=True)
    return r.stdout.decode("utf-8", "ignore")


def quadros_gamescope(fps):
    """Quadros em cinza do Modo Jogo, pelo stream PipeWire que o gamescope publica."""
    cmd = ["gst-launch-1.0", "-q", "pipewiresrc", "target-object=gamescope", "do-timestamp=true",
           "!", "videorate", "!", "videoconvert", "!", "videoscale", "!",
           f"video/x-raw,format=GRAY8,width={LARGURA},height={ALTURA},framerate={fps}/1",
           "!", "fdsink", "fd=1"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    tamanho = LARGURA * ALTURA
    while len(quadro := proc.stdout.read(tamanho)) == tamanho:
        yield quadro
    raise SystemExit(f"captura da tela terminou (código {proc.wait()})")


def recorte_pgm(quadro, regiao, limiar):
    """Faixa de baixo da tela; legenda clara vira texto preto em fundo branco (melhor p/ OCR)."""
    topo = int(ALTURA * (1 - regiao))
    faixa = quadro[topo * LARGURA:]
    if limiar:
        faixa = faixa.translate(bytes(0 if i >= limiar else 255 for i in range(256)))
    return f"P5 {LARGURA} {ALTURA - topo} 255\n".encode() + faixa


# ---------- áudio ----------

def pw_dump():
    return json.loads(subprocess.run(["pw-dump"], capture_output=True, text=True, check=True).stdout)


def saida_padrao():
    for o in pw_dump():
        if (o.get("props") or {}).get("metadata.name") == "default":
            for item in o.get("metadata", []):
                if item.get("key") == "default.audio.sink":
                    v = item["value"]
                    return (v if isinstance(v, dict) else json.loads(v))["name"]
    raise SystemExit("saída de áudio padrão não encontrada")


def id_do_no(nome):
    for o in pw_dump():
        if ((o.get("info") or {}).get("props") or {}).get("node.name") == nome:
            return o["id"]
    return None


def conf_removedor(ladspa, saida_real, atraso):
    """Saída virtual 'SubVoice (jogo)': som do jogo menos a fala detectada pelo DeepFilterNet.
    Grafo mono (o filter-chain duplica por canal): copy → atraso → mixer(+1) e copy → DFN → mixer(-1)."""
    return f"""context.modules = [{{ name = libpipewire-module-filter-chain args = {{
  node.description = "SubVoice (jogo)"
  filter.graph = {{
    nodes = [
      {{ type = builtin name = copia label = copy }}
      {{ type = builtin name = atraso label = delay config = {{ "max-delay" = 1 }} control = {{ "Delay (s)" = {atraso} }} }}
      {{ type = ladspa name = fala plugin = "{ladspa}" label = deep_filter_mono control = {{ "Attenuation Limit (dB)" = 100 }} }}
      {{ type = builtin name = mix label = mixer control = {{ "Gain 1" = 1.0 "Gain 2" = -1.0 }} }}
    ]
    links = [
      {{ output = "copia:Out" input = "atraso:In" }}
      {{ output = "copia:Out" input = "fala:Audio In" }}
      {{ output = "atraso:Out" input = "mix:In 1" }}
      {{ output = "fala:Audio Out" input = "mix:In 2" }}
    ]
    inputs = [ "copia:In" ]
    outputs = [ "mix:Out" ]
  }}
  audio.rate = 48000
  audio.channels = 2
  audio.position = [ FL FR ]
  capture.props = {{ node.name = "subvoice_jogo" media.class = Audio/Sink }}
  playback.props = {{ node.name = "subvoice_jogo_saida" node.passive = true target.object = "{saida_real}" }}
}} }} ]
"""


class Removedor:
    """Vira a saída padrão para a saída virtual sem voz; devolve a original ao fechar."""

    def __init__(self, ladspa, atraso):
        self.saida_real = saida_padrao()
        self.id_real = id_do_no(self.saida_real)
        self.conf = tempfile.NamedTemporaryFile("w", suffix=".conf", delete=False)
        self.conf.write(conf_removedor(ladspa, self.saida_real, atraso))
        self.conf.close()
        self.proc = subprocess.Popen(["pipewire", "-c", self.conf.name])
        for _ in range(50):
            if (novo := id_do_no("subvoice_jogo")) is not None:
                subprocess.run(["wpctl", "set-default", str(novo)])
                return
            time.sleep(0.1)
        self.fechar()
        raise SystemExit("removedor de voz não subiu (falta o DeepFilterNet?)")

    def fechar(self):
        if self.id_real is not None:
            subprocess.run(["wpctl", "set-default", str(self.id_real)])
        self.proc.terminate()
        os.unlink(self.conf.name)


class Escuta:
    """Guarda os últimos 15 s do áudio do jogo (16 kHz mono) para reconhecer quem fala.
    Com o removedor, ouve só o jogo; sem ele, ouve a saída real e ignora a nossa narração."""

    BLOCO = 3200  # 0,1 s de s16 mono a 16 kHz

    def __init__(self, alvo, narrando):
        self.narrando, self.blocos = narrando, deque()
        cmd = ["pw-record", "--target", alvo, "-P", "{ stream.capture.sink = true }",
               "--rate", "16000", "--channels", "1", "--format", "s16", "-"]
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
        threading.Thread(target=self._ler, daemon=True).start()

    def _ler(self):
        while len(bloco := self.proc.stdout.read(self.BLOCO)) == self.BLOCO:
            agora = time.monotonic()
            self.blocos.append((agora, bloco))
            while self.blocos and self.blocos[0][0] < agora - 15:
                self.blocos.popleft()

    def trecho(self, t0, t1):
        import numpy as np
        dados = b"".join(b for t, b in list(self.blocos) if t0 < t <= t1 and not self.narrando(t))
        return np.frombuffer(dados, "<i2").astype(np.float32) / 32768


class Reconhecedor:
    """Impressão de voz (sherpa-onnx CAM++) + Falantes (quem é quem, salvo por jogo)."""

    def __init__(self, modelo, arquivo):
        import sherpa_onnx
        from falantes import Falantes
        self.ext = sherpa_onnx.SpeakerEmbeddingExtractor(
            sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=modelo, num_threads=2))
        os.makedirs(os.path.dirname(arquivo), exist_ok=True)
        self.falantes = Falantes(arquivo, list(VOZES))

    def quem(self, audio, limiar, nome=""):
        """(nome, voz sugerida) ou None se o trecho não tem voz suficiente."""
        import numpy as np
        from falantes import TAXA, tem_voz, tom
        if not tem_voz(audio):
            return None
        s = self.ext.create_stream()
        s.accept_waveform(TAXA, audio)
        s.input_finished()
        emb = np.array(self.ext.compute(s), dtype=np.float32)
        return self.falantes.quem(emb, tom(audio), limiar, nome)


class Voz:
    def __init__(self, modelos, saida):
        from kokoro_onnx import Kokoro  # pesado: só carrega no processo de verdade
        self.k = Kokoro(os.path.join(modelos, "kokoro-v1.0.int8.onnx"),
                        os.path.join(modelos, "voices-v1.0.bin"))
        self.estilos = {v: sum(self.k.get_voice_style(b) * p for b, p in d["mistura"].items())
                        for v, d in VOZES.items()}
        self.saida = saida  # fala vai direto p/ saída real, não passa pelo removedor
        self.tocando = deque(maxlen=20)  # (início, fim) das narrações, p/ a Escuta ignorar
        self.fila = queue.Queue()
        threading.Thread(target=self._falar, daemon=True).start()

    def gerar(self, texto, voz, velocidade, caminho):
        import numpy as np
        amostras, taxa = self.k.create(texto, voice=self.estilos[voz], speed=velocidade, lang="pt-br")
        with wave.open(caminho, "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(taxa)
            w.writeframes((np.clip(amostras, -1, 1) * 32767).astype("<i2").tobytes())

    def _falar(self):
        while True:
            texto, voz, velocidade = self.fila.get()
            with tempfile.NamedTemporaryFile(suffix=".wav") as f:
                self.gerar(texto, voz, velocidade, f.name)
                alvo = ["--target", self.saida] if self.saida else []
                inicio = time.monotonic()
                self.tocando.append((inicio, float("inf")))
                subprocess.run(["pw-play", *alvo, f.name])
                self.tocando[-1] = (inicio, time.monotonic() + 0.2)  # folga do buffer de áudio
            self.fila.task_done()

    def narrando(self, t):
        return any(a <= t <= b for a, b in list(self.tocando))

    def falar(self, texto, voz, velocidade):
        while not self.fila.empty():  # diálogo rápido: descarta o atrasado, fala o mais novo
            try:
                self.fila.get_nowait()
                self.fila.task_done()
            except queue.Empty:
                break
        self.fila.put((texto, voz, velocidade))


# ---------- principal ----------

class Config:
    """config.json é do main.py (tela); relê quando muda, sem reiniciar o processo."""

    def __init__(self, caminho):
        self.caminho, self.mtime, self.dados = caminho, None, {}

    def __call__(self):
        try:
            m = os.path.getmtime(self.caminho)
            if m != self.mtime:
                self.mtime, self.dados = m, json.load(open(self.caminho, encoding="utf-8"))
        except (OSError, ValueError):
            pass
        return self.dados


FALA_MINIMA = 1.5  # s de voz original para a impressão de voz ser confiável


def reconhecer(reconhecedor, escuta, inicio, nome, voz, conhecidos, limiar):
    """Nome da legenda manda (e ensina a voz dele); sem nome, quem decide é a voz original.
    A escolha do usuário/perfil vale mais que a sugestão automática."""
    agora = time.monotonic()
    inicio = inicio if inicio is not None else agora - FALA_MINIMA
    if (espera := inicio + FALA_MINIMA - agora) > 0:
        time.sleep(espera)
    achado = reconhecedor.quem(escuta.trecho(inicio - 0.3, time.monotonic()), limiar, nome)
    if not achado:
        return nome, voz
    quem, sugerida = achado
    return quem, conhecidos.get(quem, sugerida)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modelos", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--jogo", default="")
    ap.add_argument("--perfil", default="")
    ap.add_argument("--falantes", default="", help="arquivo das impressões de voz deste jogo")
    ap.add_argument("--testar-voz", help="só fala uma frase com essa voz e sai")
    a = ap.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # garante o finally (devolve o áudio)
    config = Config(a.config)
    perfil = json.load(open(a.perfil, encoding="utf-8")) if os.path.exists(a.perfil) else {}

    if a.testar_voz:
        voz = Voz(a.modelos, None)
        voz.falar("Olá, parceiro. Esta é a minha voz.", a.testar_voz, config().get("velocidade", 1.0))
        voz.fila.join()
        return

    c = config()
    removedor = None
    try:
        if c.get("remover_voz"):
            removedor = Removedor(os.path.join(a.modelos, "libdeep_filter_ladspa.so"),
                                  c.get("atraso_ms", 20) / 1000)
        voz = Voz(a.modelos, removedor.saida_real if removedor else None)
        escuta = reconhecedor = None
        if c.get("reconhecer_voz", True) and a.falantes:
            reconhecedor = Reconhecedor(os.path.join(a.modelos, "campplus.onnx"), a.falantes)
            escuta = Escuta("subvoice_jogo" if removedor else saida_padrao(), voz.narrando)
        filtro = Filtro()
        emitir(tipo="status", texto="narrando" + (" (voz original removida)" if removedor else ""))
        for quadro in quadros_gamescope(2):
            c = config()
            bruto = ocr(recorte_pgm(quadro, c.get("regiao", 0.25), c.get("limiar", 200)),
                        os.path.join(a.modelos, "tessdata"))
            if not (texto := filtro.novo(bruto, time.monotonic())):
                continue
            nome, fala = separar_falante(texto)
            conhecidos = {**perfil, **c.get("vozes", {}).get(a.jogo, {})}
            nome, v = escolher_voz(nome, conhecidos, c.get("voz_padrao", "M1"))
            if reconhecedor:
                nome, v = reconhecer(reconhecedor, escuta, filtro.inicio_falada, nome, v,
                                     conhecidos, c.get("limiar_voz", 0.5))
            emitir(tipo="fala", personagem=nome, voz=v, texto=fala)
            voz.falar(fala, v, c.get("velocidade", 1.0))
    finally:
        if removedor:
            removedor.fechar()


if __name__ == "__main__":
    main()
