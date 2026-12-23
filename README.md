# YouTube Music Downloader

App em Python com interface gráfica (Tkinter) para baixar do YouTube:

- **áudio** em **MP3**, **M4A** ou **OPUS** (128–320 kbps), ou no
  formato **Original** entregue pelo YouTube;
- **vídeo completo em MP4**, na melhor qualidade disponível, já com o
  áudio junto e pronto para abrir no Media Player;
- **playlists inteiras**, com os itens numerados numa pasta com o nome
  da playlist.

O download é **sempre sem login**: o app não usa o navegador nem a
conta do usuário em nenhum momento (veja
[Download sem login](#download-sem-login)). Por baixo, ele usa o
[yt-dlp](https://github.com/yt-dlp/yt-dlp) e o **ffmpeg** para
converter e conferir cada arquivo antes de apresentá-lo como pronto.

> Use apenas para conteúdos que você tem o direito de baixar
> (vídeos próprios, domínio público, Creative Commons etc.).

## Instalação

### Pelo instalador (Windows)

Se você tem o `YouTubeMusicDownloader-Setup.exe`, é só executá-lo. Ele
instala por usuário (sem pedir administrador), cria atalhos na área de
trabalho e no menu Iniciar e registra o desinstalador. Python e todas
as dependências vão embutidos — não precisa instalar nada antes.

Como o instalador não é assinado digitalmente, o Windows pode mostrar
a tela do SmartScreen ("O Windows protegeu o computador"). Nesse caso,
clique em **Mais informações** e depois em **Executar assim mesmo**.

### Pelo código-fonte

Requer Python 3.11+ com Tkinter (a instalação padrão do
[python.org](https://www.python.org/downloads/), marcando
**"Add python.exe to PATH"** no Windows).

```bat
cd %USERPROFILE%\Documents\youtube-music-downloader
python -m pip install -r requirements.txt
python app.py
```

A instalação das dependências só é necessária na primeira vez; depois,
basta `python app.py`. O ffmpeg vem embutido no pacote
`imageio-ffmpeg`, então não precisa instalar nada além do
`requirements.txt`.

## Como usar

1. Cole o link do vídeo ou da playlist (botão **Colar** ou `Ctrl+V`).
2. Escolha a pasta de destino (padrão: `Downloads\YouTube Music`).
3. Escolha o **formato** e, para áudio, a **qualidade** em kbps.
4. Clique em **Baixar** e aguarde aparecer **"Salvo em ..."** antes de
   abrir o arquivo.

| Formato | Resultado |
|---|---|
| **MP3 / M4A / OPUS** | Só o áudio, convertido com ffmpeg na qualidade escolhida |
| **MP4 (vídeo)** | Vídeo completo na melhor qualidade, com áudio, em MP4 (H.264 + AAC) |
| **Original** | Áudio como o YouTube entrega (geralmente `.webm` ou `.m4a`), sem conversão |

A qualidade em kbps só vale para os formatos de áudio; no MP4 (vídeo)
o app baixa a melhor qualidade de vídeo disponível.

Outros recursos da tela:

- **Baixar playlist inteira**: baixa todos os itens do link, numerados
  dentro de uma pasta com o nome da playlist.
- **Converter MP4s**: processa os MP4 que já estão na pasta escolhida
  (incluindo subpastas). Com MP3/M4A/OPUS selecionado, converte para
  áudio; com **MP4 (vídeo)** selecionado, corrige o contêiner dos MP4
  para eles tocarem no Media Player. Cada arquivo só é
  apagado/substituído depois que a conversão dele dá certo.
- **Cancelar**: interrompe o download ou a conversão em andamento.
- **Abrir pasta**: abre a pasta de destino no Explorer.

Durante a conversão, o arquivo temporário usa a extensão `.part` e a
barra mostra o progresso real — ele só vira o arquivo final quando a
conversão termina e é conferida. Se a conversão falhar, o app mostra o
erro e mantém o arquivo baixado, em vez de deixar um MP4 no lugar do
MP3.

## Como usar pelo terminal

```bash
python app.py                                    # interface gráfica
python app.py "https://www.youtube.com/watch?v=..."   # MP3 320 kbps
python app.py "URL" --format m4a --quality 256 --output ./musicas
python app.py "URL" --format mp4                 # vídeo completo em MP4
python app.py "URL_DA_PLAYLIST" --playlist
python app.py --convert-existing --output ./musicas   # converte MP4s da pasta
python app.py --convert-existing --format mp4 --output ./musicas  # corrige MP4s
```

| Opção | Descrição |
|---|---|
| `--format` | `mp3` (padrão), `m4a`, `opus`, `mp4` ou `original` |
| `--quality` | Qualidade do áudio em kbps: `320` (padrão), `256`, `192` ou `128` |
| `--output` | Pasta de destino (padrão: `Downloads\YouTube Music`) |
| `--playlist` | Baixa a playlist inteira do link |
| `--convert-existing` | Converte/corrige os MP4 da pasta de destino, sem baixar nada |

No terminal, `Ctrl+C` cancela o download.

## Download sem login

Às vezes o YouTube exige uma prova de que o pedido vem de um cliente
de verdade (o erro *"Sign in to confirm you're not a bot"*). O app
resolve isso sozinho, sem navegador e sem conta, tentando nesta ordem:

1. Cliente padrão do YouTube, com o runtime JavaScript detectado na
   máquina (Node, Deno ou Bun).
2. Clientes alternativos que não exigem PO Token nem login:
   `android_vr`, `web_embedded` e `tv_downgraded`.
3. Gerador local de **PO Token** (`bgutil-ytdlp-pot-provider`): o app
   inicia sozinho o contêiner Docker `bgutil-provider` e o plugin gera
   os tokens durante o download. Para essa etapa, o **Docker Desktop
   precisa estar aberto**; na primeira vez, a imagem do componente é
   baixada automaticamente e pode levar alguns minutos.

Se mesmo assim o YouTube bloquear, o bloqueio costuma ser temporário:
tente de novo em alguns minutos.

## Detalhes de conversão

- **Áudio (MP3/M4A/OPUS)**: a conversão é feita pelo próprio app com o
  ffmpeg logo depois do download. Ele extrai só o áudio, confere se o
  arquivo final foi criado e só então apaga o arquivo baixado — mesmo
  que o YouTube entregue um MP4, o resultado final é o formato
  escolhido.
- **MP4 (vídeo)**: o resultado sempre passa pelo ffmpeg para garantir
  um contêiner MP4 de verdade (H.264 + AAC). Se já for H.264 + AAC, ele
  só remuxa copiando as faixas, rápido e sem perda; se for outro
  codec, reencoda. Isso corrige inclusive o caso em que o YouTube
  entrega MPEG-TS disfarçado de `.mp4`, que o Media Player não abre.
- **Original**: pula a conversão e salva o áudio como o YouTube
  entrega — é o download mais rápido e sem perda adicional.
- Título, artista e demais metadados disponíveis são gravados no
  arquivo.

## Gerar o instalador (Windows)

Para criar o `YouTubeMusicDownloader-Setup.exe`, rode na pasta do
projeto:

```bat
python build_installer.py
```

O script monta o pacote com o Python atual (com Tkinter), baixa as
dependências para Windows 64 bits e compila o `installer.nsi` com o
NSIS. Se o NSIS não estiver instalado, ele baixa a versão portátil
oficial automaticamente (via `curl.exe`/PowerShell, com o winget como
alternativa). Pré-requisitos: Windows 64 bits, Python 3.11+ do
python.org e internet na primeira execução.

Quem recebe o instalador gerado não precisa ter Python nem rodar
`pip install`.

## Arquivos do projeto

| Arquivo | Descrição |
|---|---|
| `app.py` | Ponto de entrada: interpreta os argumentos e abre a interface gráfica ou o modo terminal |
| `youtube_downloader/` | Pacote com o código do app, um módulo por classe (veja [Arquitetura](#arquitetura)) |
| `requirements.txt` | Dependências (`yt-dlp`, `yt-dlp-ejs`, `bgutil-ytdlp-pot-provider`, `imageio-ffmpeg`, `mutagen`) |
| `build_installer.py` | Script que gera o instalador Windows |
| `installer.nsi` | Script do NSIS usado pelo `build_installer.py` |
| `icon.ico` / `icon.png` | Ícone do app e do instalador |

## Problemas comuns

- **"Sign in to confirm you're not a bot"**: veja
  [Download sem login](#download-sem-login). Confira se o Docker
  Desktop está aberto e tente de novo em alguns minutos.
- **O MP4 não toca no Media Player**: selecione **MP4 (vídeo)** e
  clique em **Converter MP4s** para corrigir os arquivos da pasta.
- **"Dependência faltando" ao abrir**: rode
  `python -m pip install -r requirements.txt` na pasta do app e abra
  de novo.

## Licença

Este projeto é distribuído sob a [licença MIT](LICENSE).

## Doação via Pix

Toda vez que o app abre, um popup pede uma doação via Pix com QR Code
e código copia e cola. Para configurar a chave que recebe as doações,
preencha `Configuracao.PIX_CHAVE` em `youtube_downloader/configuracao.py`
(e-mail, telefone, CPF/CNPJ
ou chave aleatória) — o QR Code é gerado automaticamente. Como
alternativa, coloque uma imagem `qrcode-doacao.png` ao lado do `app.py`
com o QR Code pronto; ela é usada quando `Configuracao.PIX_CHAVE` estiver vazia.

## Arquitetura

O código é orientado a objetos e dividido em módulos: o `app.py` é só
o ponto de entrada e cada classe vive no seu arquivo dentro do pacote
`youtube_downloader/`:

```
app.py                          # ponto de entrada (main)
youtube_downloader/
├── __init__.py                 # exporta as classes principais
├── configuracao.py             # Configuracao
├── doacao_pix.py               # DoacaoPix
├── ambiente.py                 # Ambiente
├── registro.py                 # RegistroYtDlp
├── provedor_po_token.py        # ProvedorPoToken
├── conversor_midia.py          # ConversorMidia
├── downloader.py               # Downloader
├── popup_doacao.py             # PopupDoacao
├── interface_grafica.py        # InterfaceGrafica
└── terminal.py                 # AplicativoTerminal
```

| Classe | Responsabilidade |
|---|---|
| `Configuracao` | Constantes: formatos, qualidades, hosts permitidos e Pix |
| `DoacaoPix` | Monta o código Pix copia e cola (BR Code + CRC16) |
| `Ambiente` | Valida URL, localiza o ffmpeg e detecta runtimes JS |
| `RegistroYtDlp` | Redireciona as mensagens do yt-dlp para a tela/terminal |
| `ProvedorPoToken` | Garante o gerador local de PO Token via Docker |
| `ConversorMidia` | Conversão e reparo explícitos com ffmpeg |
| `Downloader` | Download sem login; compõe conversor e provedor de PO Token |
| `PopupDoacao` | Popup de doação Pix exibido ao abrir a interface |
| `InterfaceGrafica` | Janela principal (Tkinter), estado e ações |
| `AplicativoTerminal` | Modo de linha de comando |

A função `main()` do `app.py` só interpreta os argumentos e despacha
para a interface gráfica ou para o modo terminal.

## Testes

A suíte de testes unitários usa só o `unittest` da biblioteca padrão
(sem dependência nova). Para rodar, na raiz do projeto:

```bat
python -m unittest discover -s tests -v
```

Os testes cobrem configuração, payload Pix (com CRC), validação de
URL, registro de log, provedor de PO Token, conversor de mídia,
downloader (opções do yt-dlp, detecção de bloqueio e retry de
clientes) e o modo terminal. Rede, Docker, subprocess e yt-dlp são
mockados — nenhum teste acessa a internet ou o YouTube. O único
teste com ferramenta real é a conversão MP4 → MP3 com ffmpeg, que é
pulada se o ffmpeg não estiver disponível; o smoke test da interface
também é pulado sem display.

## Makefile

As tarefas do projeto estão reunidas no `Makefile` (`make help` lista
todas). No Windows, instale o GNU Make com `winget install GnuWin32.Make`
ou `choco install make`.

```bash
make install     # instala as dependências
make run         # abre a interface gráfica
make test        # roda os testes unitários
make check       # checagem de sintaxe de todos os .py
make installer   # gera o instalador Windows
make download URL="https://www.youtube.com/watch?v=..." FORMAT=mp4
make convert OUTPUT=./musicas FORMAT=mp3
make site        # serve a página em http://localhost:8000/site/
make clean       # apaga caches do Python
```
