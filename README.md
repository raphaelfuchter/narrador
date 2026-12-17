# Narrador

Plugin do [Decky Loader](https://decky.xyz) (Bazzite / SteamOS, **Modo Jogo**) que lê a legenda
pt-BR do jogo e fala em voz alta, com **uma voz para cada personagem**. Opcionalmente **tira a
voz original** do jogo e mantém música e efeitos. Tudo roda na CPU, offline, sem GPU e sem API.

```
tela (gamescope/PipeWire) → faixa de baixo → tesseract (por) → "Nome: fala" → voz do personagem
→ Kokoro pt-BR → saída de áudio real

som do jogo → saída virtual "Narrador (jogo)" → (som − fala detectada pelo DeepFilterNet) → saída real
```

## Instalar

1. Decky Loader instalado (no Bazzite: `ujust setup-decky`).
2. Gere o zip (`pnpm install && pnpm zip`) ou baixe o `narrador.zip` da release.
3. Menu ••• → Decky → engrenagem → ative o **Modo Desenvolvedor** → aba Developer →
   **Install Plugin from ZIP** → `narrador.zip`.
4. Abra o Narrador no menu ••• e toque em **Instalar componentes**. Ele instala o tesseract pelo
   Homebrew, cria um venv com o `kokoro-onnx` e baixa os modelos (~150 MB, uma vez só).

## Usar

- No jogo: legenda em pt-BR e **nome de quem fala** ligado (no RDR2: Exibição → Nome do falante
  nas legendas). É o nome que define a voz de cada personagem.
- Ligue **Narrar legendas**. Personagens que aparecerem entram na lista com a última fala, para
  você reconhecer quem é e trocar a voz (ao trocar, ele toca uma amostra).
- **Tirar a voz original** (experimental): remove a fala do som do jogo. Se sobrar eco da voz,
  mexa no **Ajuste do removedor**. Se o jogo tiver controle de volume de diálogo, zerar lá
  dá resultado melhor.
- Perfis prontos de vozes por jogo ficam em `perfis/<nome-do-jogo>.json` (nome como aparece na
  Steam, em minúsculas e com hífens).

## Desenvolvimento

- Frontend: `src/index.tsx` (React + `@decky/ui`), build com `pnpm build`.
- Backend Decky: `main.py` (instalação, liga/desliga, config).
- Narrador: `backend/worker.py` (roda no venv; OCR, vozes, removedor). Testes:
  `cd backend && python3 -m unittest`.
- Log do worker: `~/homebrew/logs/Narrador/worker.log`.

## Ainda não tem

Voz por personagem em jogos que não mostram o nome de quem fala; Modo Desktop.
