#!/usr/bin/env python3
"""Processo do SubVoice: lê a legenda (OCR), escolhe a voz do personagem e fala em pt-BR.
Roda no venv do plugin; conversa com o main.py por linhas JSON no stdout."""
import argparse
import logging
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
THREADS = 2  # núcleos para a voz (config "nucleos"); o resto fica para o jogo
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
    if not imagem:
        return ""
    r = subprocess.run(["tesseract", "stdin", "stdout", "--tessdata-dir", tessdata,
                        "-l", "por", "--psm", "6"], input=imagem, capture_output=True,
                       env={**os.environ, "OMP_THREAD_LIMIT": "1"})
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


MIN_PIXELS_TEXTO = 80  # menos que isso não é legenda: nem chama o OCR (poupa CPU)


def recorte_pgm(quadro, regiao, limiar):
    """Faixa de baixo da tela; legenda clara vira texto preto em fundo branco (melhor p/ OCR),
    cortada só em volta do texto (OCR bem mais rápido). None se não há texto."""
    import numpy as np
    topo = int(ALTURA * (1 - regiao))
    faixa = np.frombuffer(quadro, np.uint8)[topo * LARGURA:].reshape(-1, LARGURA)
    if limiar:
        faixa = np.where(faixa >= limiar, 0, 255).astype(np.uint8)
    texto = faixa == 0
    if texto.sum() < MIN_PIXELS_TEXTO:
        return None
    linhas, colunas = np.flatnonzero(texto.any(1)), np.flatnonzero(texto.any(0))
    m = 8
    y0, y1 = max(linhas[0] - m, 0), min(linhas[-1] + m + 1, faixa.shape[0])
    x0, x1 = max(colunas[0] - m, 0), min(colunas[-1] + m + 1, LARGURA)
    corte = np.ascontiguousarray(faixa[y0:y1, x0:x1])
    return f"P5 {x1 - x0} {y1 - y0} 255\n".encode() + corte.tobytes()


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


def ganhos(centro, geral):
    """Ganhos do downmix 5.1 → estéreo. centro = quanto do canal central (diálogos) fica;
    geral = volume do jogo todo (abaixa enquanto o SubVoice narra)."""
    g = {}
    for lado in ("mixL", "mixR"):
        g |= {f"{lado}:Gain 1": geral, f"{lado}:Gain 2": round(0.707 * centro * geral, 4),
              f"{lado}:Gain 3": round(0.707 * geral, 4), f"{lado}:Gain 4": round(0.5 * geral, 4)}
    return g


def conf_removedor(saida_real, g):
    """Saída virtual 5.1 'SubVoice (jogo)'. Jogos põem os diálogos no canal central (FC);
    o resto (música, efeitos) fica nos outros. Junta em estéreo para a saída real com o
    central abaixado/cortado: FL/FR + 0,707·FC·centro + 0,707·SL/SR + 0,5·LFE."""
    def controle(lado):
        return " ".join(f'"{k.split(":")[1]}" = {v}' for k, v in g.items() if k.startswith(lado))

    # pipewire -c roda um processo novo: precisa dos módulos básicos (protocolo, nós), não só o filtro
    return f"""context.spa-libs = {{
  audio.convert.* = audioconvert/libspa-audioconvert
  support.*       = support/libspa-support
}}
context.modules = [
  {{ name = libpipewire-module-rt args = {{ nice.level = -11 }} flags = [ ifexists nofail ] }}
  {{ name = libpipewire-module-protocol-native }}
  {{ name = libpipewire-module-client-node }}
  {{ name = libpipewire-module-adapter }}
  {{ name = libpipewire-module-filter-chain args = {{
  node.description = "SubVoice (jogo)"
  filter.graph = {{
    nodes = [
      {{ type = builtin name = centro label = copy }}
      {{ type = builtin name = grave label = copy }}
      {{ type = builtin name = mixL label = mixer control = {{ {controle("mixL")} }} }}
      {{ type = builtin name = mixR label = mixer control = {{ {controle("mixR")} }} }}
    ]
    links = [
      {{ output = "centro:Out" input = "mixL:In 2" }}
      {{ output = "centro:Out" input = "mixR:In 2" }}
      {{ output = "grave:Out" input = "mixL:In 4" }}
      {{ output = "grave:Out" input = "mixR:In 4" }}
    ]
    inputs = [ "mixL:In 1" "mixR:In 1" "centro:In" "grave:In" "mixL:In 3" "mixR:In 3" ]
    outputs = [ "mixL:Out" "mixR:Out" ]
  }}
  capture.props = {{
    node.name = "subvoice_jogo" media.class = Audio/Sink
    audio.channels = 6 audio.position = [ FL FR FC LFE SL SR ]
  }}
  playback.props = {{
    node.name = "subvoice_jogo_saida" node.passive = true target.object = "{saida_real}"
    audio.channels = 2 audio.position = [ FL FR ]
  }}
}} }} ]
"""


def streams_de_saida(dump):
    """Ids dos sons tocando (jogo, Steam…), menos os do próprio SubVoice (voz e filtro)."""
    for o in dump:
        props = (o.get("info") or {}).get("props") or {}
        if props.get("media.class") == "Stream/Output/Audio" and \
                not str(props.get("node.name", "")).startswith("subvoice"):
            yield o["id"]


class Removedor:
    """Vira a saída padrão para a saída virtual 5.1 sem o canal central; devolve a original ao
    fechar. Também abaixa o jogo enquanto o SubVoice narra (ajustar)."""

    def __init__(self, config):
        self.config, self.falando = config, False
        self.saida_real = saida_padrao()
        self.id_real = id_do_no(self.saida_real)
        self.aplicado = ganhos(**self._niveis())
        self.conf = tempfile.NamedTemporaryFile("w", suffix=".conf", delete=False)
        self.conf.write(conf_removedor(self.saida_real, self.aplicado))
        self.conf.close()
        self.proc = subprocess.Popen(["pipewire", "-c", self.conf.name])
        self.movidos = set()
        for _ in range(50):
            if (novo := id_do_no("subvoice_jogo")) is not None:
                subprocess.run(["wpctl", "set-default", str(novo)])  # sons novos já nascem aqui
                self.mover()
                return
            time.sleep(0.1)
        self.fechar()
        raise SystemExit("removedor de voz não subiu (falta o DeepFilterNet?)")

    def _niveis(self):
        c = self.config()
        return {"centro": float(c.get("voz_centro", 0.0)),
                "geral": 1 - float(c.get("abaixar", 0.5)) if self.falando else 1.0}

    def ajustar(self, falando=None):
        """Aplica na hora (sem reiniciar o filtro) o volume do centro e o 'abaixar ao narrar'."""
        if falando is not None:
            self.falando = falando
        g = ganhos(**self._niveis())
        if g != self.aplicado and (no := id_do_no("subvoice_jogo")) is not None:
            params = " ".join(f'"{k}" {v}' for k, v in g.items())
            subprocess.run(["pw-cli", "set-param", str(no), "Props", f"{{ params = [ {params} ] }}"],
                           capture_output=True)
            self.aplicado = g

    def mover(self):
        """Sons que já tocavam (o jogo) não seguem a troca da saída padrão: move um por um.
        Chamado de tempos em tempos para pegar sons que surgirem depois. Devolve quantos movidos."""
        for i in streams_de_saida(pw_dump()):
            if i not in self.movidos:
                subprocess.run(["pw-metadata", str(i), "target.object", "subvoice_jogo"],
                               capture_output=True)
                self.movidos.add(i)
        return len(self.movidos)

    def fechar(self):
        for i in self.movidos:  # devolve cada som para seguir a saída padrão
            subprocess.run(["pw-metadata", "-d", str(i), "target.object"], capture_output=True)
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


def frases(texto):
    """Quebra em frases e vírgulas (mín. ~15 letras cada, p/ não picotar demais): o 1º pedaço
    fica pronto rápido e os outros são gerados enquanto ele toca."""
    partes, atual = [], ""
    for p in re.split(r"(?<=[.!?…,;:])\s+", texto.strip()):
        atual = f"{atual} {p}".strip()
        if len(atual) >= 15:
            partes.append(atual)
            atual = ""
    if atual:
        partes.append(atual) if not partes else partes.__setitem__(-1, f"{partes[-1]} {atual}")
    return partes


class Voz:
    def __init__(self, modelos, saida, nucleos=THREADS, ao_falar=None):
        self.ao_falar = ao_falar or (lambda falando: None)  # abaixa/volta o jogo
        import onnxruntime as ort  # pesado: só carrega no processo de verdade
        from kokoro_onnx import Kokoro
        opcoes = ort.SessionOptions()
        opcoes.intra_op_num_threads, opcoes.inter_op_num_threads = nucleos, 1  # sobra CPU p/ o jogo
        sessao = ort.InferenceSession(os.path.join(modelos, "kokoro-v1.0.int8.onnx"), opcoes,
                                      providers=["CPUExecutionProvider"])
        self.k = Kokoro.from_session(sessao, os.path.join(modelos, "voices-v1.0.bin"))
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
        alvo = ["--target", self.saida] if self.saida else []
        while True:
            texto, voz, velocidade = self.fila.get()
            inicio = time.monotonic()
            self.tocando.append((inicio, float("inf")))
            self.ao_falar(True)
            tocando, arquivos = None, []
            # frase a frase: a 1ª começa a tocar logo e a próxima é gerada enquanto ela toca
            for frase in frases(texto):
                arquivos.append(tempfile.NamedTemporaryFile(suffix=".wav"))
                self.gerar(frase, voz, velocidade, arquivos[-1].name)
                if tocando:
                    tocando.wait()
                tocando = subprocess.Popen(["pw-play", "-P", "{ node.name = subvoice_voz }", *alvo,
                                            arquivos[-1].name])
            if tocando:
                tocando.wait()
            for f in arquivos:
                f.close()
            self.tocando[-1] = (inicio, time.monotonic() + 0.2)  # folga do buffer de áudio
            if self.fila.empty():  # vem mais fala na fila? então nem sobe o volume no meio
                self.ao_falar(False)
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


TRAVA = threading.Lock()  # impressão de voz: uma por vez (thread de fundo × principal)
FALA_MINIMA = 1.0  # s de voz original para a impressão de voz ser confiável


def reconhecer(reconhecedor, escuta, inicio, nome, voz, conhecidos, limiar):
    """Nome da legenda manda (e ensina a voz dele); sem nome, quem decide é a voz original.
    A escolha do usuário/perfil vale mais que a sugestão automática."""
    inicio = inicio if inicio is not None else time.monotonic() - FALA_MINIMA

    def identificar():
        time.sleep(max(inicio + FALA_MINIMA - time.monotonic(), 0))
        with TRAVA:
            return reconhecedor.quem(escuta.trecho(inicio - 0.3, time.monotonic()), limiar, nome)

    aprendida = reconhecedor.falantes.p.get(nome, {}).get("voz") if nome else None
    if nome in conhecidos or aprendida:
        # já sabemos quem é: fala na hora e só reforça a impressão de voz em segundo plano
        threading.Thread(target=identificar, daemon=True).start()
        return nome, conhecidos.get(nome) or aprendida
    achado = identificar()  # sem nome (ou nome novo): precisa ouvir antes de escolher a voz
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
    os.nice(10)  # o jogo sempre tem prioridade de CPU sobre o SubVoice
    logging.getLogger("kokoro_onnx").setLevel(logging.WARNING)  # DEBUG a cada fala lota o log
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
            removedor = Removedor(config)
        voz = Voz(a.modelos, removedor.saida_real if removedor else None, int(c.get("nucleos", THREADS)),
                  ao_falar=removedor.ajustar if removedor else None)
        escuta = reconhecedor = None
        if c.get("reconhecer_voz", True) and a.falantes:
            reconhecedor = Reconhecedor(os.path.join(a.modelos, "campplus.onnx"), a.falantes)
            escuta = Escuta("subvoice_jogo" if removedor else saida_padrao(), voz.narrando)
        filtro = Filtro()
        def status():
            if removedor:
                removedor.ajustar()  # aplica mudanças do painel
            extra = f" (filtrando {removedor.mover()} som(ns) do jogo)" if removedor else ""
            emitir(tipo="status", texto="narrando" + extra)

        status()
        proximo_status = time.monotonic() + 5
        for quadro in quadros_gamescope(4):
            if time.monotonic() > proximo_status:  # pega sons que o jogo abrir depois
                status()
                proximo_status = time.monotonic() + 5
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
