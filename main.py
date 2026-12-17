"""Backend Decky do SubVoice: instala componentes, liga/desliga o worker e guarda a config."""
import asyncio
import json
import os
import re
import shutil
import sys

import decky

PLUGIN = decky.DECKY_PLUGIN_DIR
DADOS = decky.DECKY_PLUGIN_RUNTIME_DIR
MODELOS = os.path.join(DADOS, "modelos")
VENV_PY = os.path.join(DADOS, "venv", "bin", "python3")
CONFIG = os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, "config.json")
LOG = os.path.join(decky.DECKY_PLUGIN_LOG_DIR, "worker.log")
BREW = "/home/linuxbrew/.linuxbrew/bin/brew"
DOWNLOADS = {
    "kokoro-v1.0.int8.onnx": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.int8.onnx",
    "voices-v1.0.bin": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin",
    "tessdata/por.traineddata": "https://github.com/tesseract-ocr/tessdata_fast/raw/main/por.traineddata",
    "campplus.onnx": "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx",
    "libdeep_filter_ladspa.so": "https://github.com/Rikorose/DeepFilterNet/releases/download/v0.5.6/libdeep_filter_ladspa-0.5.6-x86_64-unknown-linux-gnu.so",
}
PADRAO = {"velocidade": 1.0, "regiao": 0.25, "limiar": 200, "remover_voz": False,
          "atraso_ms": 20, "voz_padrao": "M1", "vozes": {}, "reconhecer_voz": True, "limiar_voz": 0.5, "nucleos": 2}
REINICIA = {"remover_voz", "atraso_ms", "reconhecer_voz", "nucleos"}  # o resto o worker relê sozinho
PROGRAMAS = ["gst-launch-1.0", "pw-play", "pw-dump", "wpctl", "pipewire"]


def ambiente():
    env = dict(os.environ)
    env.pop("LD_LIBRARY_PATH", None)  # o Python empacotado do Decky quebra os binários do sistema
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    env["PATH"] = "/home/linuxbrew/.linuxbrew/bin:/usr/bin:/bin:" + env.get("PATH", "")
    return env


def achar(programa):
    return shutil.which(programa, path=ambiente()["PATH"])


def ler_config():
    try:
        return {**PADRAO, **json.load(open(CONFIG, encoding="utf-8"))}
    except (OSError, ValueError):
        return dict(PADRAO)


def gravar_config(c):
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    tmp = CONFIG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False, indent=1)
    os.replace(tmp, CONFIG)  # o worker nunca lê arquivo pela metade


def slug(jogo):
    return re.sub(r"[^a-z0-9]+", "-", jogo.casefold()).strip("-")


def arquivo_falantes(jogo):
    return os.path.join(DADOS, "falantes", (slug(jogo) or "sem-jogo") + ".json")


def ler_falantes(jogo):
    try:
        return json.load(open(arquivo_falantes(jogo), encoding="utf-8"))
    except (OSError, ValueError):
        return {}


PYTHON = "3.12"


def venv_certo(venv):
    try:
        with open(os.path.join(venv, "pyvenv.cfg"), encoding="utf-8") as f:
            return re.search(rf"^version(_info)?\s*=\s*{re.escape(PYTHON)}(\.|\s*$)", f.read(), re.M) is not None
    except OSError:
        return False


def fim_do_log(linhas=4):
    """Últimas linhas do log do worker, para o erro aparecer direto no painel."""
    try:
        with open(LOG, encoding="utf-8", errors="ignore") as f:
            fim = [l.strip() for l in f.readlines()[-40:] if l.strip()]
        return " | ".join(fim[-linhas:])[-400:] or LOG
    except OSError:
        return LOG


def instalado():
    return venv_certo(os.path.join(DADOS, "venv")) and achar("tesseract") and all(
        os.path.exists(os.path.join(MODELOS, n)) for n in DOWNLOADS)


async def rodar(*cmd):
    p = await asyncio.create_subprocess_exec(*cmd, env=ambiente(), stdout=asyncio.subprocess.PIPE,
                                             stderr=asyncio.subprocess.STDOUT)
    saida = (await p.communicate())[0].decode(errors="ignore")
    if p.returncode:
        raise RuntimeError(f"{os.path.basename(cmd[0])} falhou: {saida[-300:]}")


class Plugin:
    proc = None
    jogo = ""
    status = ""
    ultima = None
    falas = {}  # jogo -> {personagem: última fala}, para reconhecer quem é na lista

    async def _main(self):
        self.status = "pronto" if instalado() else "precisa instalar os componentes"

    async def _unload(self):
        await self.desligar()

    def ligado(self):
        return self.proc is not None and self.proc.returncode is None

    async def estado(self):
        c = ler_config()
        perfil = self._perfil(self.jogo)
        aprendidos = ler_falantes(self.jogo)
        nomes = {**{n: "" for n in perfil}, **{n: "" for n in aprendidos}, **self.falas.get(self.jogo, {})}
        escolhidas = c["vozes"].get(self.jogo, {})
        vozes = json.load(open(os.path.join(PLUGIN, "backend", "vozes.json"), encoding="utf-8"))
        return {
            "instalado": bool(instalado()), "ligado": self.ligado(), "status": self.status,
            "jogo": self.jogo, "ultima": self.ultima, "config": c,
            "vozes": [{"id": k, "nome": v["nome"]} for k, v in vozes.items()],
            "personagens": [{"nome": n, "fala": f, "voz": escolhidas.get(n) or perfil.get(n) or aprendidos.get(n, {}).get("voz", "")}
                            for n, f in nomes.items()],
        }

    def _perfil(self, jogo):
        caminho = os.path.join(PLUGIN, "perfis", slug(jogo) + ".json")
        return json.load(open(caminho, encoding="utf-8")) if jogo and os.path.exists(caminho) else {}

    async def instalar(self):
        if not getattr(self, "_instalando", False):
            self._instalando = True
            asyncio.get_event_loop().create_task(self._instalar())

    async def _instalar(self):
        try:
            faltam = [p for p in PROGRAMAS if not achar(p)]
            if faltam:
                raise RuntimeError("faltam no sistema: " + ", ".join(faltam))
            for programa in ("tesseract", "uv"):
                if not achar(programa):
                    if not os.path.exists(BREW):
                        raise RuntimeError(f"falta o {programa} e o Homebrew para instalá-lo")
                    self.status = f"instalando {programa} (brew)…"
                    await rodar(BREW, "install", programa)
            venv = os.path.join(DADOS, "venv")
            if not venv_certo(venv):
                # Python do sistema pode ser novo demais p/ kokoro/onnxruntime; o uv baixa um 3.12 próprio
                self.status = "criando ambiente Python 3.12…"
                shutil.rmtree(venv, ignore_errors=True)
                await rodar(achar("uv"), "venv", "--python", PYTHON, venv)
            self.status = "instalando kokoro-onnx e sherpa-onnx…"
            await rodar(achar("uv"), "pip", "install", "--python", VENV_PY,
                        "kokoro-onnx==0.6.1", "sherpa-onnx==2.0.4")
            for nome, url in DOWNLOADS.items():
                destino = os.path.join(MODELOS, nome)
                if not os.path.exists(destino):
                    self.status = f"baixando {os.path.basename(nome)}…"
                    os.makedirs(os.path.dirname(destino), exist_ok=True)
                    await rodar("curl", "-fsSL", "-o", destino + ".part", url)
                    os.replace(destino + ".part", destino)
            self.status = "pronto"
        except Exception as e:
            decky.logger.exception("instalação")
            self.status = f"erro: {e}"
        finally:
            self._instalando = False

    async def ligar(self, jogo=""):
        await self.desligar()
        self.jogo = jogo
        args = ["--modelos", MODELOS, "--config", CONFIG, "--jogo", jogo,
                "--perfil", os.path.join(PLUGIN, "perfis", slug(jogo) + ".json"),
                "--falantes", arquivo_falantes(jogo)]
        log = open(LOG, "a")
        self.proc = await asyncio.create_subprocess_exec(
            VENV_PY, os.path.join(PLUGIN, "backend", "worker.py"), *args,
            env=ambiente(), stdout=asyncio.subprocess.PIPE, stderr=log)
        self.status = "iniciando…"
        asyncio.get_event_loop().create_task(self._ler(self.proc))

    async def _ler(self, proc):
        async for linha in proc.stdout:
            try:
                e = json.loads(linha)
            except ValueError:
                continue
            if e["tipo"] == "status":
                self.status = e["texto"]
            elif e["tipo"] == "fala":
                self.ultima = e
                if e["personagem"]:
                    self.falas.setdefault(self.jogo, {})[e["personagem"]] = e["texto"]
        codigo = await proc.wait()
        if proc is self.proc and codigo not in (0, -15):
            self.status = f"parou (código {codigo}): {fim_do_log()}"

    async def desligar(self):
        if self.ligado():
            self.proc.terminate()  # worker devolve a saída de áudio original no SIGTERM
            try:
                await asyncio.wait_for(self.proc.wait(), 5)
            except asyncio.TimeoutError:
                self.proc.kill()
        self.proc = None
        if not self.status.startswith(("erro", "parou")):
            self.status = "desligado"

    async def salvar(self, mudancas):
        c = {**ler_config(), **mudancas}
        gravar_config(c)
        if self.ligado() and REINICIA & set(mudancas):
            await self.ligar(self.jogo)

    async def definir_voz(self, personagem, voz):
        c = ler_config()
        c["vozes"].setdefault(self.jogo, {})[personagem] = voz
        gravar_config(c)

    async def ler_log(self, linhas=300):
        """Fim do log do worker, mais recente primeiro (o que importa fica no topo, sem rolar)."""
        try:
            with open(LOG, encoding="utf-8", errors="ignore") as f:
                fim = f.readlines()[-linhas:]
        except OSError:
            return f"Ainda não há log em {LOG}."
        return "".join(reversed(fim)) or "Log vazio."

    async def esquecer_vozes(self):
        """Apaga as impressões de voz do jogo atual (e as escolhas feitas para elas)."""
        aprendidos = ler_falantes(self.jogo)
        c = ler_config()
        escolhidas = c["vozes"].get(self.jogo, {})
        for n in aprendidos:
            escolhidas.pop(n, None)
        gravar_config(c)
        self.falas.pop(self.jogo, None)
        estava = self.ligado()
        await self.desligar()  # o worker tem as impressões em memória
        try:
            os.remove(arquivo_falantes(self.jogo))
        except OSError:
            pass
        if estava:
            await self.ligar(self.jogo)

    async def testar_voz(self, voz):
        p = await asyncio.create_subprocess_exec(
            VENV_PY, os.path.join(PLUGIN, "backend", "worker.py"), "--modelos", MODELOS,
            "--config", CONFIG, "--testar-voz", voz, env=ambiente())
        await p.wait()
