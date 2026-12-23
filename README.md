# YouTube Music Downloader

App em Python com interface gráfica para baixar o áudio do YouTube em
**MP3**, **M4A** ou **OPUS**, o **vídeo completo em MP4**, ou o áudio no
formato original, usando o
[yt-dlp](https://github.com/yt-dlp/yt-dlp).

> Use apenas para conteúdos que você tem o direito de baixar
> (vídeos próprios, domínio público, Creative Commons etc.).

## Como usar no Windows (jeito fácil)

1. Instale o [Python](https://www.python.org/downloads/) marcando a opção
   **"Add python.exe to PATH"**.
2. Abra o terminal na pasta do app e rode:

   ```bat
   python -m pip install -r requirements.txt
   python app.py
   ```

   A instalação das dependências só é necessária na primeira vez;
   depois, basta `python app.py`.
3. Cole o link do vídeo, escolha formato/qualidade e clique em
   **Baixar**. Os arquivos vão para `Downloads\YouTube Music`
   (dá para trocar a pasta na tela).

Para baixar o vídeo completo, selecione o formato **MP4 (vídeo)**: o app
baixa a melhor qualidade de vídeo disponível já com o áudio junto, num
arquivo `.mp4` pronto para abrir no Media Player. A qualidade em kbps só
vale para os formatos de áudio.

Para baixar uma playlist inteira, marque **"Baixar playlist inteira"** —
cada música é salva numerada dentro de uma pasta com o nome da playlist.

Se algum download antigo ficou salvo como **MP4**, clique em
**Converter MP4s**: com MP3/M4A/OPUS selecionado, o app converte os MP4
da pasta para áudio; com **MP4 (vídeo)** selecionado, ele corrige o
contêiner dos MP4 da pasta para eles tocarem no Media Player. Cada
arquivo só é apagado/substituído depois que a conversão dá certo.

## Como usar pelo terminal

```bash
python -m venv .venv
# Windows:  .venv\Scripts\activate
# Linux/macOS:  source .venv/bin/activate
pip install -r requirements.txt

python app.py                                    # interface gráfica
python app.py "https://www.youtube.com/watch?v=..."              # MP3 320 kbps
python app.py "URL" --format m4a --quality 256 --output ./musicas
python app.py "URL" --format mp4             # vídeo completo em MP4
python app.py "URL_DA_PLAYLIST" --playlist
python app.py --convert-existing --output ./musicas  # converte MP4s da pasta
python app.py "URL" --cookies-from-browser chrome   # usa o login do Chrome
```

## Detalhes

- A conversão para MP3/M4A/OPUS é feita pelo próprio app com o
  **ffmpeg**, logo depois do download: ele extrai só o áudio, confere se
  o arquivo final foi criado e só então apaga o arquivo baixado. Se o
  YouTube entregar um MP4, o resultado final continua sendo MP3/M4A/OPUS
  — e, se a conversão falhar, o app mostra o erro em vez de deixar o MP4
  como resultado. O ffmpeg vem embutido no pacote `imageio-ffmpeg`,
  então não precisa instalar nada além do `requirements.txt`.
- O formato **MP4 (vídeo)** baixa a melhor faixa de vídeo com a melhor
  faixa de áudio e sempre passa o resultado pelo ffmpeg para garantir um
  contêiner MP4 de verdade (H.264 + AAC). Isso corrige inclusive o caso
  em que o YouTube entrega MPEG-TS disfarçado de `.mp4`, que o Media
  Player não abre.
- O formato **Original** pula a conversão e salva o áudio como o YouTube
  entrega (geralmente `.webm` ou `.m4a`) — é o download mais rápido e sem
  perda adicional de qualidade.
- Título, artista e demais metadados disponíveis são gravados no arquivo.
- Dá para cancelar um download em andamento pelo botão **Cancelar**
  (no terminal, `Ctrl+C`).

## Gerar o instalador (Windows)

Para criar o instalador `YouTubeMusicDownloader-Setup.exe`, rode na
pasta do projeto:

```bat
python build_installer.py
```

O script monta o pacote com o Python atual (com Tkinter), baixa as
dependências para Windows 64 bits e compila o `installer.nsi` com o
NSIS — se o NSIS não estiver instalado, ele baixa a versão portátil
oficial automaticamente. Pré-requisitos: Windows 64 bits, Python
3.11+ do python.org e internet na primeira execução.

O instalador gerado instala por usuário (sem administrador), cria
atalhos na área de trabalho e no menu Iniciar e registra o
desinstalador. Quem recebe o instalador não precisa ter Python nem
rodar `pip install`.

## Arquivos

| Arquivo | Descrição |
|---|---|
| `app.py` | O app inteiro (interface gráfica + modo terminal) |
| `requirements.txt` | Dependências (`yt-dlp`, `yt-dlp-ejs`, `bgutil-ytdlp-pot-provider`, `imageio-ffmpeg`, `mutagen`) |
| `build_installer.py` | Script que gera o instalador Windows |
| `installer.nsi` | Script do NSIS usado pelo `build_installer.py` |
| `icon.ico` / `icon.png` | Ícone do app e do instalador |

## Erro "Sign in to confirm you're not a bot"

Às vezes o YouTube exige uma prova de que o pedido vem de um cliente de
verdade. **Você não precisa fazer login no navegador**: na opção **Método**,
o padrão é **Sem login**, e o app tenta, nesta ordem:

1. Cliente padrão do YouTube (com o runtime JavaScript detectado na máquina
   — Node, Deno ou Bun; sem ele, esse erro aparece mesmo sem bloqueio real).
2. Clientes alternativos que não exigem PO Token nem login:
   `android_vr`, `web_embedded` e `tv_downgraded`.
3. Gerador local de **PO Token** (`bgutil-ytdlp-pot-provider`): o app inicia
   sozinho o contêiner Docker `bgutil-provider` e o plugin gera os tokens
   durante o download. Para essa etapa, o **Docker Desktop precisa estar
   aberto**; na primeira vez, a imagem do componente é baixada
   automaticamente e pode levar alguns minutos.

Se mesmo assim o YouTube bloquear, o bloqueio costuma ser temporário: tente
de novo em alguns minutos. Como último recurso opcional, você pode selecionar
um navegador na opção **Método** para usar os cookies de login dele
(no terminal: `--cookies-from-browser chrome`).
