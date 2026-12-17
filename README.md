# narrador

Lê a legenda pt-BR do jogo na tela (OCR) e fala em voz alta com voz offline pt-BR.
Feito para o Bazzite no **Modo Jogo**, sem GPU: tudo roda na CPU, sem internet, sem API.

```
gamescope (PipeWire) → recorte da faixa de baixo → tesseract (por) → filtro → Piper pt_BR → pw-play
```

## Instalar (Bazzite)

O Bazzite é imutável, então tudo fica num container distrobox:

```sh
git clone git@github.com:raphaelfuchter/narrador.git ~/narrador
distrobox create --name narrador --image registry.fedoraproject.org/fedora:41
distrobox enter narrador -- sudo dnf install -y python3-pip tesseract tesseract-langpack-por \
  gstreamer1 gstreamer1-plugins-base gstreamer1-plugins-good pipewire-gstreamer pipewire-utils
distrobox enter narrador -- pip install --user -r ~/narrador/requirements.txt
mkdir -p ~/narrador/vozes && cd ~/narrador/vozes && \
  distrobox enter narrador -- python3 -m piper.download_voices pt_BR-faber-medium
```

## Usar

1. Testar no Modo Desktop com um print do jogo:
   `distrobox enter narrador -- python3 ~/narrador/narrador.py --voz ~/narrador/vozes/pt_BR-faber-medium.onnx --imagem print.png`
2. Ligar como serviço (vale para o Modo Jogo):
   ```sh
   mkdir -p ~/.config/systemd/user && cp ~/narrador/narrador.service ~/.config/systemd/user/
   systemctl --user daemon-reload
   systemctl --user start narrador     # stop para desligar; logs: journalctl --user -fu narrador
   ```
3. No jogo: legenda em pt-BR e volume de diálogo baixo (ou zero) nas opções de áudio.

Opções: `--regiao 0.25` (faixa de baixo lida), `--fps 2`, `--limiar 200` (brilho da legenda;
0 desliga), `--velocidade 0.9` (menor = mais rápido). `python3 narrador.py -h` lista tudo.

## Testes

`python3 -m unittest`

## Ainda não tem

Plugin Decky (botão no menu •••), abaixar o som do jogo ao falar, voz por personagem,
Modo Desktop (lá a captura é por portal, não gamescope).
