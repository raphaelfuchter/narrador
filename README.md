<div align="center">

# 🎙️ SubVoice

**Seus jogos com legenda em português, agora falados em português.**

Plugin do [Decky Loader](https://decky.xyz) que lê a legenda do jogo na tela e narra em voz alta,
com **uma voz diferente para cada personagem**, e que pode **tirar a voz original** do jogo
mantendo a música e os efeitos.

![Plataforma](https://img.shields.io/badge/plataforma-Bazzite%20%7C%20SteamOS-1a9fff)
![Decky](https://img.shields.io/badge/Decky%20Loader-plugin-7b42f5)
![Offline](https://img.shields.io/badge/roda-offline%20na%20CPU-2ea44f)
![Licença](https://img.shields.io/badge/licen%C3%A7a-MIT-yellow)
![Status](https://img.shields.io/badge/status-experimental-orange)

</div>

---

## ✨ O que ele faz

| | |
|---|---|
| 🗣️ **Narra a legenda** | Lê a legenda pt-BR direto da tela e fala em voz alta, em tempo real. |
| 🎭 **Voz por personagem** | Usa o nome de quem fala na legenda para dar a cada personagem a sua voz. 13 vozes pt-BR (8 masculinas e 5 femininas). |
| 👂 **Reconhece pela voz** | Em jogo sem nome na legenda, identifica o personagem pela **voz original** e sempre usa a mesma voz pt-BR para ele, masculina ou feminina conforme o tom. |
| 🔇 **Tira a voz original** | Remove a fala do áudio do jogo e mantém música, tiros, passos e ambiente *(experimental)*. |
| 📴 **100% offline** | OCR e voz rodam na CPU. Sem GPU, sem internet durante o jogo, sem chave de API, sem custo. |
| 🎮 **Feito para o Modo Jogo** | Tudo pelo menu **•••**, sem teclado: ligar, trocar vozes, ajustar velocidade. |
| 🧠 **Tolerante a erro** | Espera a legenda parar de "rolar" antes de falar, não repete falas e reconhece o personagem mesmo se o OCR errar uma letra do nome. |

> **Por que não traduzir?** Muitos jogos já têm legenda em pt-BR e só não têm dublagem.
> O SubVoice aproveita a tradução oficial do jogo: nada de IA na nuvem, nada de atraso de API.

---

## 🧩 Como funciona

```mermaid
flowchart LR
    subgraph Tela
      A[gamescope<br/>PipeWire] --> B[Faixa de baixo<br/>da tela]
      B --> C[Tesseract OCR<br/>português]
      C --> D{"Nome: fala"}
    end
    D --> E[Voz do<br/>personagem]
    E --> F[Kokoro TTS<br/>pt-BR]
    F --> S[(🔊 Alto-falante)]

    subgraph Áudio do jogo
      G[Jogo] --> H[Saída virtual<br/>SubVoice jogo]
      H --> I[5.1 → estéreo<br/>sem canal central]
    end
    I --> S
```

1. **Captura** a tela do Modo Jogo pelo stream PipeWire que o gamescope publica (2 quadros por segundo).
2. **Recorta** a faixa de baixo, onde ficam as legendas, e passa pelo **Tesseract** com o modelo de português.
3. **Filtra**: só fala quando a legenda aparece igual em duas leituras seguidas, e nunca repete a mesma fala.
4. **Descobre quem fala**:
   - pelo **nome na legenda** (`Arthur: Vamos embora.`), se o jogo mostrar;
   - senão, pela **voz original**: guarda os últimos 15 s do áudio do jogo, pega o trecho desde que a legenda surgiu e gera uma impressão de voz (CAM++, via sherpa-onnx). Voz parecida com uma conhecida é o mesmo personagem; voz nova vira "Voz 3", com uma voz pt-BR masculina ou feminina conforme o tom (F0) e a menos usada até então.
   - Quando há nome na legenda, ele também aprende a voz daquele personagem. Assim, nas falas sem nome, ele continua reconhecendo quem é.
5. **Gera** a fala com o **Kokoro** (modelo int8, CPU) e toca direto na saída de áudio real.
6. **Removedor de voz** (opcional): o jogo passa a tocar numa saída virtual **5.1** do PipeWire. Os jogos colocam os diálogos no **canal central**, e música e efeitos nos outros canais. O SubVoice junta tudo em estéreo para o seu alto-falante **sem o canal central**, e ainda abaixa o jogo enquanto narra, para a dublagem ficar clara.

**Tempo de resposta:** cerca de 1,5 a 2 s entre a legenda aparecer e a voz começar (OCR ≈ 0,9 s, voz ≈ 0,3 a 0,6 s numa CPU comum).

---

## 📦 Requisitos

- **Bazzite** ou **SteamOS**, no **Modo Jogo** (sessão gamescope)
- **[Decky Loader](https://decky.xyz)**
- **Homebrew**: já vem no Bazzite; é usado para instalar o Tesseract
- `python3`, `gst-launch-1.0`, PipeWire (`pw-play`, `pw-dump`, `wpctl`): já vêm no Bazzite
- ~200 MB livres para os modelos
- **Não precisa de GPU**

---

## 🚀 Instalação

### 1. Decky Loader

No Bazzite:

```sh
ujust setup-decky
```

Em outros sistemas, siga as instruções em [decky.xyz](https://decky.xyz).

### 2. Plugin

1. Baixe o **`subvoice.zip`** da [última release](../../releases/latest) ou gere você mesmo (veja [Desenvolvimento](#-desenvolvimento)).
2. No Modo Jogo: **•••** → **Decky** → ⚙️ → ative o **Modo Desenvolvedor**.
3. Aba **Developer** → **Install Plugin from ZIP** → escolha o `subvoice.zip`.

### 3. Componentes

Abra o **SubVoice** no menu **•••** e toque em **Instalar componentes**. Isso acontece uma vez só:

| Componente | Para quê | Tamanho |
|---|---|---|
| Tesseract (via Homebrew) | ler a legenda | ~30 MB |
| Modelo de português `por` (tessdata_fast) | OCR em português | 2 MB |
| venv Python com `kokoro-onnx` e `sherpa-onnx` | gerar as vozes e reconhecer quem fala | ~80 MB |
| CAM++ (3D-Speaker) | impressão de voz | 28 MB |
| Kokoro v1.0 int8 + vozes | modelo de voz | 115 MB |

---

## 🎮 Uso

1. **No jogo**, ative:
   - legendas em **Português (Brasil)**;
   - o **nome de quem fala** nas legendas, se o jogo tiver essa opção. É isso que permite uma voz por personagem.
2. Menu **•••** → **SubVoice** → ligue **Narrar legendas**.
3. Pronto. Cada personagem que falar entra na lista **Personagens**, junto com a última fala dele, para você saber quem é.

### Painel

| Opção | O que faz |
|---|---|
| **Narrar legendas** | Liga ou desliga. A descrição mostra o status. |
| **Tirar a voz original** | Ativa a saída 5.1 sem o canal central. **Ligue antes de abrir o jogo**, para ele já começar em 5.1. |
| **Voz original (canal central)** | 0% corta os diálogos. Suba um pouco se algum efeito importante sumir junto. |
| **Abaixar o jogo ao narrar** | Quanto o som do jogo baixa enquanto a dublagem fala (0 a 90%). |
| **Velocidade da fala** | 0,7× a 1,5×. Mais rápido ajuda em diálogos corridos. |
| **Área da legenda** | Quanto da parte de baixo da tela é lida (10% a 50%). |
| **Reconhecer pela voz** | Identifica o personagem pela voz original quando a legenda não tem nome. |
| **Rigor para separar vozes** | Suba se ele juntar personagens diferentes; desça se o mesmo personagem virar vários. |
| **Esquecer vozes deste jogo** | Apaga as "Voz N" aprendidas, para recomeçar do zero. |
| **Sem nome na legenda** | Voz usada quando não dá para saber quem fala. |
| **Personagens** | Escolha a voz de cada um. Ao trocar, toca uma amostra. |

### 🎭 Vozes

As vozes são misturas das vozes pt-BR do Kokoro com timbres de outras vozes do modelo, para dar variedade:

| ID | Voz | | ID | Voz |
|---|---|---|---|---|
| M1 | Masculina 1 | | F1 | Feminina 1 |
| M2 | Masculina 2 | | F2 | Feminina 2 (suave) |
| M3 | Masculina 3 (grave) | | F3 | Feminina 3 (firme) |
| M4 | Masculina 4 (madura) | | F4 | Feminina 4 (madura) |
| M5 | Masculina 5 (rouca) | | F5 | Feminina 5 (jovem) |
| M6 | Masculina 6 (aguda) | | | |
| M7 | Masculina 7 (idosa) | | | |
| M8 | Masculina 8 (firme) | | | |

Quer outra? Adicione uma entrada em [`backend/vozes.json`](backend/vozes.json) misturando as [vozes do Kokoro](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md).

### 📚 Perfis de jogos

Um perfil define as vozes dos personagens principais de um jogo, para já começar com tudo certo.
Fica em `perfis/<nome-do-jogo>.json`, com o nome **como aparece na Steam**, em minúsculas e com hífens:

```json
{
  "Arthur": "M3",
  "Sadie": "F3"
}
```

Perfis incluídos:

- `red-dead-redemption-2.json`: 13 personagens principais. Ative em *Configurações → Exibição → Legendas e Nome do falante*.

Personagens fora do perfil recebem uma voz masculina automática, sempre a mesma para o mesmo nome. A escolha que você faz no painel vale mais que o perfil.

**Contribua com perfis!** Abra um PR com o arquivo do seu jogo.

---

## 🛠️ Solução de problemas

| Sintoma | O que fazer |
|---|---|
| Status **"parou (código …)"** | Veja o log em `~/homebrew/logs/SubVoice/worker.log`. |
| Não fala nada | Confirme que está no **Modo Jogo** e que a legenda está dentro da **Área da legenda**. |
| Lê lixo ou letras erradas | Legendas escuras ou com fundo claro atrapalham. Ative o fundo da legenda no jogo, se houver. |
| Personagem com voz errada | Troque no painel. Se for um nome lido errado, ele some quando o OCR acertar. |
| Muitas "Voz N" para o mesmo personagem | Desça o **Rigor para separar vozes** e toque em **Esquecer vozes deste jogo**. |
| Personagens diferentes com a mesma "Voz N" | Suba o **Rigor para separar vozes**. |
| A voz original continua com o removedor ligado | O jogo está saindo em estéreo. Feche o jogo, ligue **Tirar a voz original** e abra o jogo de novo. Nas opções de áudio do jogo, escolha saída **5.1/surround** se houver. Enquanto isso, o **Abaixar o jogo ao narrar** ajuda. |
| Ficou sem som do jogo | Desligue o SubVoice (ele devolve a saída de áudio) ou escolha a saída de áudio de novo na Steam. |
| "faltam no sistema: …" | Instale os programas listados (no Bazzite, normalmente já vêm). |

---

## ⚠️ Limitações

- Precisa que o jogo **tenha legenda em pt-BR**. O SubVoice não traduz.
- O **reconhecimento pela voz** é estatístico: música alta, gritos ou falas muito curtas (< 1 s) podem confundir. Falas sem voz suficiente saem na voz padrão. Sem nome na legenda, os personagens aparecem como "Voz 1", "Voz 2"…, e você reconhece quem é pela última fala.
- O **removedor de voz** depende de o jogo sair em 5.1 com os diálogos no canal central (a maioria dos jogos grandes faz assim). Em jogos só estéreo, ele não consegue separar a voz; aí só o **Abaixar o jogo ao narrar** ajuda. Efeitos que também estejam no centro baixam junto.
- A narração chega **1,5 a 2 s depois** da legenda. Em diálogos muito rápidos, falas atrasadas são puladas para não acumular.
- Só funciona no **Modo Jogo** por enquanto. O Modo Desktop usa outro tipo de captura de tela.
- As vozes são sintéticas, não as dos atores originais.

## 🗺️ Próximos passos

- [x] Identificar o personagem pela voz original, para jogos sem nome na legenda
- [ ] Renomear "Voz N" pelo painel
- [ ] Mais perfis de jogos
- [ ] Modo Desktop (captura via portal)
- [ ] Separação de voz por IA para jogos só estéreo
- [ ] Ler legendas em outras posições da tela (caixas de diálogo de RPG)

---

## 👩‍💻 Desenvolvimento

```
subvoice/
├── src/index.tsx          # painel no menu ••• (React + @decky/ui)
├── main.py                # backend Decky: instalação, liga/desliga, config
├── backend/
│   ├── worker.py          # OCR, vozes, removedor (roda no venv do plugin)
│   ├── falantes.py        # reconhece quem fala pela voz original
│   ├── vozes.json         # catálogo de vozes
│   └── test_worker.py     # testes
├── perfis/                # vozes por personagem, por jogo
└── scripts/empacotar.sh   # gera o subvoice.zip
```

```sh
pnpm install
pnpm build                              # compila o painel em dist/
pnpm zip                                # build + subvoice.zip pronto para o Decky
cd backend && python3 -m unittest -v    # testes
```

O worker conversa com o `main.py` por linhas JSON no stdout (`{"tipo": "fala", "personagem": …}`) e relê o `config.json` sozinho, sem precisar reiniciar.

---

## 🙏 Créditos

O SubVoice só existe graças a estes projetos:

- [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader): plataforma de plugins (GPL-2.0)
- [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) (Apache-2.0) e [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) (MIT): síntese de voz
- [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) e [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) (Apache-2.0): leitura da legenda
- [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) (Apache-2.0) e [3D-Speaker CAM++](https://github.com/modelscope/3D-Speaker) (Apache-2.0): reconhecimento de quem fala
- [PipeWire](https://pipewire.org) e [gamescope](https://github.com/ValveSoftware/gamescope): captura de tela e roteamento de áudio

Os modelos são baixados dos repositórios oficiais na instalação e não fazem parte deste repositório.

## 📄 Licença

[MIT](LICENSE) © Raphael Fuchter

Projeto independente, sem ligação com a Valve, com os desenvolvedores do Decky ou com as empresas dos jogos citados. Nomes de jogos e personagens pertencem aos seus donos.
