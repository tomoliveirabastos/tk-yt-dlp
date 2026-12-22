#!/usr/bin/env python3
"""
YouTube Music Downloader
------------------------
App em Python (interface gráfica com Tkinter) para baixar o áudio de vídeos
do YouTube usando o yt-dlp.

Uso:
    python app.py                      # abre a interface gráfica
    python app.py "URL_DO_VIDEO"       # baixa direto pelo terminal (MP3)
    python app.py "URL" --format m4a --quality 256 --output ./musicas
    python app.py "URL_DA_PLAYLIST" --playlist

Use apenas para conteúdos que você tem o direito de baixar
(vídeos próprios, domínio público, Creative Commons etc.).
"""

from __future__ import annotations

import argparse
import os
import platform
import queue
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import urlparse
import urllib.request

try:
    import yt_dlp
    from yt_dlp.utils import DownloadCancelled, DownloadError
except ImportError:  # dependência ainda não instalada
    yt_dlp = None
    DownloadCancelled = DownloadError = Exception


FORMATOS = {
    "MP3": "mp3",
    "M4A": "m4a",
    "OPUS": "opus",
    "Original (sem converter)": "original",
}
QUALIDADES = ["320", "256", "192", "128"]
HOSTS_PERMITIDOS = ("youtube.com", "youtu.be", "youtube-nocookie.com")


# --------------------------------------------------------------------------- #
# Núcleo de download
# --------------------------------------------------------------------------- #
def validar_url(url: str) -> bool:
    """Confere se a URL é mesmo do YouTube."""
    try:
        partes = urlparse(url.strip())
    except ValueError:
        return False
    host = (partes.hostname or "").lower()
    return partes.scheme in ("http", "https") and any(
        host == h or host.endswith("." + h) for h in HOSTS_PERMITIDOS
    )


def localizar_ffmpeg() -> str | None:
    """Acha o ffmpeg no sistema ou usa o que vem com o pacote imageio-ffmpeg."""
    caminho = shutil.which("ffmpeg")
    if caminho:
        return caminho
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def detectar_js_runtimes() -> dict:
    """
    Acha um runtime JavaScript (deno/node/bun) para o yt-dlp resolver os
    desafios do YouTube. Sem isso, o YouTube costuma responder com o erro
    de "confirme que você não é um robô" mesmo sem nenhum bloqueio real.
    O yt-dlp só habilita o deno sozinho; aqui habilitamos o que existir.
    """
    runtimes = {}
    for nome in ("deno", "node", "bun"):
        caminho = shutil.which(nome)
        if caminho:
            runtimes[nome] = {"path": caminho}
    return runtimes


class Logger:
    """Redireciona as mensagens do yt-dlp para a interface/terminal."""

    def __init__(self, callback):
        self.callback = callback

    def debug(self, msg):
        if msg.startswith("[debug]"):
            return
        self.callback(msg)

    def info(self, msg):
        self.callback(msg)

    def warning(self, msg):
        self.callback(f"Aviso: {msg}")

    def error(self, msg):
        self.callback(f"Erro: {msg}")


class Downloader:
    """Baixa o áudio de um vídeo ou playlist do YouTube."""

    def __init__(self, on_progress=None, on_log=None):
        self.on_progress = on_progress or (lambda pct, texto: None)
        self.on_log = on_log or (lambda msg: None)
        self._cancelado = threading.Event()

    def cancelar(self) -> None:
        self._cancelado.set()

    # -- hooks do yt-dlp ---------------------------------------------------- #
    def _hook_progresso(self, dados: dict) -> None:
        if self._cancelado.is_set():
            raise DownloadCancelled("Download cancelado pelo usuário.")

        status = dados.get("status")
        titulo = (dados.get("info_dict") or {}).get("title", "")

        if status == "downloading":
            total = dados.get("total_bytes") or dados.get("total_bytes_estimate")
            baixado = dados.get("downloaded_bytes") or 0
            pct = (baixado / total * 100) if total else 0
            velocidade = dados.get("speed")
            eta = dados.get("eta")
            texto = f"Baixando: {titulo}"
            if velocidade:
                texto += f"  •  {velocidade / 1024 / 1024:.1f} MB/s"
            if eta:
                texto += f"  •  faltam ~{eta}s"
            self.on_progress(pct, texto)
        elif status == "finished":
            self.on_progress(100, f"Download concluído, convertendo: {titulo}")

    def _hook_pos_processamento(self, dados: dict) -> None:
        if dados.get("status") == "started":
            self.on_progress(100, "Convertendo o áudio...")

    # -- opções -------------------------------------------------------------- #
    def _opcoes(
        self, destino: Path, formato: str, qualidade: str, playlist: bool,
        navegador: str | None = None,
        clientes: list[str] | None = None,
    ) -> dict:
        seletor = {
            "mp3": "bestaudio/best",
            "m4a": "bestaudio[ext=m4a]/bestaudio/best",
            "opus": "bestaudio[ext=webm]/bestaudio/best",
            "original": "bestaudio/best",
        }[formato]

        modelo_nome = (
            "%(playlist_title)s/%(playlist_index)02d - %(title)s.%(ext)s"
            if playlist
            else "%(title)s.%(ext)s"
        )

        opcoes = {
            "format": seletor,
            "outtmpl": str(destino / modelo_nome),
            "noplaylist": not playlist,
            "ignoreerrors": playlist,  # numa playlist, pula vídeos com erro
            "windowsfilenames": True,
            "retries": 3,
            "fragment_retries": 3,
            "concurrent_fragment_downloads": 4,
            "quiet": True,
            "no_warnings": True,
            "logger": Logger(self.on_log),
            "progress_hooks": [self._hook_progresso],
            "postprocessor_hooks": [self._hook_pos_processamento],
        }

        if navegador:
            # Usa os cookies do navegador (onde o usuário já está logado
            # no YouTube) para passar na verificação "não sou um robô".
            opcoes["cookiesfrombrowser"] = (navegador,)

        runtimes = detectar_js_runtimes()
        if runtimes:
            opcoes["js_runtimes"] = runtimes

        if clientes:
            # Clientes alternativos do YouTube que não exigem PO Token
            # nem login (android_vr, web_embedded, tv_downgraded).
            opcoes["extractor_args"] = {
                "youtube": {"player_client": clientes}
            }

        if formato != "original":
            ffmpeg = localizar_ffmpeg()
            if not ffmpeg:
                raise RuntimeError(
                    "ffmpeg não encontrado, e ele é necessário para converter "
                    "para MP3/M4A/OPUS. Instale as dependências com "
                    "'pip install -r requirements.txt' ou escolha o formato "
                    "'Original (sem converter)'."
                )
            opcoes["ffmpeg_location"] = ffmpeg
            opcoes["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": formato,
                    "preferredquality": qualidade,
                },
                {"key": "FFmpegMetadata", "add_metadata": True},
            ]

        return opcoes

    # -- execução ------------------------------------------------------------ #
    @staticmethod
    def _erro_de_bloqueio(mensagem: str) -> bool:
        """Detecta bloqueio de robô/login e erros que outro cliente resolve."""
        texto = mensagem.lower()
        marcadores = (
            "sign in to confirm",
            "not a bot",
            "cookies-from-browser",
            "could not copy",
            "cookie database",
            "failed to decrypt",
            "unable to extract cookies",
            "http error 403",
            "po token",
            "requested format is not available",
        )
        return any(m in texto for m in marcadores)

    def _pot_provider_disponivel(self) -> bool:
        """Confere se o gerador local de PO Token está respondendo."""
        try:
            with urllib.request.urlopen(
                "http://127.0.0.1:4416/ping", timeout=2
            ) as resposta:
                return resposta.status == 200
        except Exception:
            return False

    def _garantir_pot_provider(self) -> bool:
        """
        Garante o gerador de PO Token rodando, sem precisar de login.

        O PO Token é a prova que o YouTube pede para aceitar pedidos de
        clientes que não são um navegador logado. Quem gera é o serviço
        bgutil-ytdlp-pot-provider, que roda localmente via Docker; o plugin
        de mesmo nome (instalado pelo requirements.txt) conversa com ele
        automaticamente durante o download.
        """
        if self._pot_provider_disponivel():
            return True

        docker = shutil.which("docker")
        if not docker:
            self.on_log(
                "Gerador de PO Token indisponível (Docker não encontrado)."
            )
            return False

        sem_janela = (
            {"creationflags": subprocess.CREATE_NO_WINDOW}
            if platform.system() == "Windows"
            else {}
        )

        def rodar(*args: str, timeout: int = 30) -> bool:
            try:
                resultado = subprocess.run(
                    [docker, *args],
                    capture_output=True, text=True, timeout=timeout,
                    **sem_janela,
                )
                return resultado.returncode == 0
            except Exception:
                return False

        if not rodar("info", timeout=10):
            self.on_log(
                "Gerador de PO Token indisponível: o Docker Desktop não "
                "parece estar rodando. Abra o Docker Desktop e tente de novo "
                "para baixar sem login."
            )
            return False

        self.on_log("Iniciando o gerador local de PO Token (sem login)...")
        if not rodar("start", "bgutil-provider"):
            # Primeira vez: cria o contêiner (baixa a imagem, pode demorar).
            self.on_log(
                "Primeira vez: baixando o componente do PO Token, "
                "isso pode levar alguns minutos..."
            )
            if not rodar(
                "run", "-d", "--name", "bgutil-provider", "--init",
                "--restart", "unless-stopped",
                "-p", "127.0.0.1:4416:4416",
                "brainicism/bgutil-ytdlp-pot-provider",
                timeout=600,
            ):
                self.on_log("Não consegui iniciar o gerador de PO Token.")
                return False

        for _ in range(30):
            if self._pot_provider_disponivel():
                self.on_log("Gerador de PO Token pronto.")
                return True
            threading.Event().wait(1)
        self.on_log("O gerador de PO Token não respondeu a tempo.")
        return False

    def baixar(
        self,
        url: str,
        destino: str | Path,
        formato: str = "mp3",
        qualidade: str = "320",
        playlist: bool = False,
        cookies: str = "auto",
    ) -> Path:
        """
        Baixa o áudio.

        `cookies` controla o método de acesso ao YouTube:
        - "auto" (padrão, SEM login): tenta o cliente padrão e, se o
          YouTube bloquear pedindo login, repete com clientes alternativos
          que não exigem PO Token (android_vr, web_embedded, tv_downgraded)
          e por fim com o gerador local de PO Token. Não usa o navegador
          nem a conta do usuário em nenhum momento.
        - "none": só o cliente padrão, sem nenhuma tentativa extra.
        - nome do navegador ("edge", "chrome", ...): usa os cookies de
          login desse navegador (opcional, só se o usuário escolher).
        """
        if yt_dlp is None:
            raise RuntimeError(
                "O pacote yt-dlp não está instalado. Rode: "
                "pip install -r requirements.txt"
            )
        if not validar_url(url):
            raise ValueError("URL inválida. Cole um link do YouTube (youtube.com ou youtu.be).")

        destino = Path(destino).expanduser()
        destino.mkdir(parents=True, exist_ok=True)
        self._cancelado.clear()

        # Cada tentativa: (descrição, navegador p/ cookies, clientes, PO token)
        if cookies == "auto":
            tentativas = [
                ("cliente padrão", None, None, False),
                ("cliente android_vr", None, ["android_vr"], False),
                ("cliente web_embedded", None, ["web_embedded"], False),
                ("cliente tv_downgraded", None, ["tv_downgraded"], False),
                ("PO Token local", None, None, True),
            ]
        elif cookies in (None, "", "none"):
            tentativas = [("cliente padrão", None, None, False)]
        else:
            tentativas = [(f"cookies do {cookies}", cookies, None, False)]

        ultimo_erro: Exception | None = None
        for indice, (descricao, navegador, clientes, usar_pot) in enumerate(tentativas):
            if usar_pot and not self._garantir_pot_provider():
                continue

            # Numa playlist os erros por vídeo não levantam exceção
            # (ignoreerrors), então observamos o registro em busca do
            # bloqueio para decidir se vale repetir a tentativa.
            bloqueio = []

            def registrar(msg: str) -> None:
                if self._erro_de_bloqueio(msg):
                    bloqueio.append(msg)
                self.on_log(msg)

            opcoes = self._opcoes(
                destino, formato, qualidade, playlist, navegador, clientes
            )
            opcoes["logger"] = Logger(registrar)
            try:
                with yt_dlp.YoutubeDL(opcoes) as ydl:
                    codigo = ydl.download([url.strip()])
            except DownloadCancelled:
                raise
            except Exception as exc:
                if not self._erro_de_bloqueio(str(exc)):
                    raise
                ultimo_erro = exc
                codigo = 1
                bloqueio.append(str(exc))

            if not bloqueio:
                if codigo:
                    self.on_log(
                        "Aviso: alguns itens não puderam ser baixados "
                        "(veja as mensagens acima)."
                    )
                return destino

            if indice + 1 < len(tentativas):
                proxima = tentativas[indice + 1][0]
                self.on_log(
                    f"O YouTube bloqueou a tentativa ({descricao}). "
                    f"Tentando de novo com {proxima}, sem login..."
                )
                continue

        raise RuntimeError(
            "O YouTube bloqueou o download pedindo login, mesmo tentando os "
            "clientes alternativos e o gerador local de PO Token. Confira se "
            "o Docker Desktop está aberto (ele roda o gerador de PO Token) e "
            "tente de novo em alguns minutos — às vezes o bloqueio é "
            "temporário. Se preferir, você também pode selecionar um "
            "navegador na opção 'Método' para usar os cookies de login dele."
        ) from ultimo_erro


# --------------------------------------------------------------------------- #
# Interface gráfica (Tkinter)
# --------------------------------------------------------------------------- #
def abrir_interface() -> int:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    # Paleta (tema escuro com vermelho estilo YouTube)
    FUNDO = "#121212"
    CARTAO = "#1e1e1e"
    CAMPO = "#2a2a2a"
    BORDA = "#3a3a3a"
    TEXTO = "#f1f1f1"
    TEXTO_SUAVE = "#aaaaaa"
    ACENTO = "#e62117"
    ACENTO_HOVER = "#ff3b30"
    VERDE = "#2ecc71"
    FONTE = "Segoe UI"

    eventos: queue.Queue = queue.Queue()
    downloader = Downloader(
        on_progress=lambda pct, texto: eventos.put(("progresso", pct, texto)),
        on_log=lambda msg: eventos.put(("log", msg)),
    )

    janela = tk.Tk()
    janela.title("YouTube Music Downloader")
    janela.geometry("760x700")
    janela.minsize(640, 600)
    janela.configure(bg=FUNDO)

    estilo = ttk.Style(janela)
    if "clam" in estilo.theme_names():
        estilo.theme_use("clam")
    estilo.configure(
        "Progresso.Horizontal.TProgressbar",
        troughcolor=CAMPO,
        background=ACENTO,
        bordercolor=FUNDO,
        lightcolor=ACENTO,
        darkcolor=ACENTO,
        thickness=10,
    )

    raiz = tk.Frame(janela, bg=FUNDO, padx=24, pady=20)
    raiz.pack(fill="both", expand=True)

    # ---- Cabeçalho -------------------------------------------------------- #
    tk.Label(
        raiz, text="🎵  YouTube Music Downloader", bg=FUNDO, fg=TEXTO,
        font=(FONTE, 20, "bold"), anchor="w",
    ).pack(fill="x")
    tk.Label(
        raiz,
        text="Cole o link do vídeo ou da playlist e baixe o áudio em MP3, M4A ou OPUS.",
        bg=FUNDO, fg=TEXTO_SUAVE, font=(FONTE, 10), anchor="w",
    ).pack(fill="x", pady=(2, 16))

    # ---- Cartão principal -------------------------------------------------- #
    cartao = tk.Frame(raiz, bg=CARTAO, padx=18, pady=16,
                      highlightbackground=BORDA, highlightthickness=1)
    cartao.pack(fill="x")
    cartao.columnconfigure(0, weight=1)

    def rotulo(pai, texto, linha):
        tk.Label(
            pai, text=texto, bg=CARTAO, fg=TEXTO_SUAVE,
            font=(FONTE, 9, "bold"), anchor="w",
        ).grid(row=linha, column=0, sticky="w", pady=(0, 5))

    def campo(pai, variavel, linha):
        entrada = tk.Entry(
            pai, textvariable=variavel, bg=CAMPO, fg=TEXTO,
            insertbackground=TEXTO, relief="flat", font=(FONTE, 11),
            highlightbackground=BORDA, highlightthickness=1,
            highlightcolor=ACENTO,
        )
        entrada.grid(row=linha, column=0, sticky="ew", ipady=7, padx=(0, 8))
        return entrada

    def botao(pai, texto, comando, primario=False):
        btn = tk.Button(
            pai, text=texto, command=comando, relief="flat", cursor="hand2",
            font=(FONTE, 10, "bold" if primario else "normal"),
            bg=ACENTO if primario else CAMPO,
            fg="white" if primario else TEXTO,
            activebackground=ACENTO_HOVER if primario else BORDA,
            activeforeground="white",
            padx=16, pady=7,
            disabledforeground=TEXTO_SUAVE,
        )
        return btn

    # Link
    rotulo(cartao, "LINK DO VÍDEO OU PLAYLIST", 0)
    var_url = tk.StringVar()
    entrada_url = campo(cartao, var_url, 1)
    entrada_url.focus_set()

    def colar():
        try:
            var_url.set(janela.clipboard_get().strip())
            entrada_url.icursor("end")
        except tk.TclError:
            pass

    botao(cartao, "Colar", colar).grid(row=1, column=1, sticky="ew")

    # Pasta de destino
    rotulo(cartao, "SALVAR EM", 2)
    # espaçamento entre os blocos
    cartao.grid_rowconfigure(2, pad=14)
    pasta_padrao = Path.home() / "Downloads" / "YouTube Music"
    var_pasta = tk.StringVar(value=str(pasta_padrao))
    campo(cartao, var_pasta, 3)

    def escolher_pasta():
        pasta = filedialog.askdirectory(initialdir=var_pasta.get() or str(Path.home()))
        if pasta:
            var_pasta.set(pasta)

    botao(cartao, "Escolher...", escolher_pasta).grid(row=3, column=1, sticky="ew")

    # Formato (botões tipo "pílula")
    linha_opcoes = tk.Frame(cartao, bg=CARTAO)
    linha_opcoes.grid(row=4, column=0, columnspan=2, sticky="w", pady=(16, 0))

    tk.Label(linha_opcoes, text="Formato:", bg=CARTAO, fg=TEXTO_SUAVE,
             font=(FONTE, 10)).pack(side="left", padx=(0, 8))

    var_formato = tk.StringVar(value="MP3")
    botoes_qualidade = []

    def pilula(pai, texto, variavel, valor, comando=None):
        rb = tk.Radiobutton(
            pai, text=texto, variable=variavel, value=valor,
            indicatoron=0, relief="flat", cursor="hand2",
            font=(FONTE, 10), padx=12, pady=5,
            bg=CAMPO, fg=TEXTO, selectcolor=ACENTO,
            activebackground=BORDA, activeforeground=TEXTO,
            disabledforeground="#666666",
            command=comando,
        )
        rb.pack(side="left", padx=(0, 6))
        return rb

    def ao_mudar_formato():
        original = FORMATOS[var_formato.get()] == "original"
        for btn in botoes_qualidade:
            btn.configure(state="disabled" if original else "normal")

    for nome in FORMATOS:
        pilula(linha_opcoes, nome, var_formato, nome, ao_mudar_formato)

    # Qualidade + playlist
    linha_qualidade = tk.Frame(cartao, bg=CARTAO)
    linha_qualidade.grid(row=5, column=0, columnspan=2, sticky="w", pady=(12, 0))

    tk.Label(linha_qualidade, text="Qualidade:", bg=CARTAO, fg=TEXTO_SUAVE,
             font=(FONTE, 10)).pack(side="left", padx=(0, 8))

    var_qualidade = tk.StringVar(value="320")
    for qualidade in QUALIDADES:
        botoes_qualidade.append(
            pilula(linha_qualidade, f"{qualidade} kbps", var_qualidade, qualidade)
        )

    var_playlist = tk.BooleanVar(value=False)
    tk.Checkbutton(
        linha_qualidade, text="Baixar playlist inteira", variable=var_playlist,
        bg=CARTAO, fg=TEXTO, selectcolor=CAMPO, activebackground=CARTAO,
        activeforeground=TEXTO, font=(FONTE, 10), cursor="hand2",
        highlightthickness=0, bd=0,
    ).pack(side="left", padx=(14, 0))

    # Método de acesso: "Sem login" usa clientes alternativos + PO Token
    # local; os navegadores usam os cookies de login (opcional).
    linha_cookies = tk.Frame(cartao, bg=CARTAO)
    linha_cookies.grid(row=6, column=0, columnspan=2, sticky="w", pady=(12, 0))

    tk.Label(linha_cookies, text="Método:", bg=CARTAO, fg=TEXTO_SUAVE,
             font=(FONTE, 10)).pack(side="left", padx=(0, 8))

    var_cookies = tk.StringVar(value="auto")
    for rotulo_cookies, valor_cookies in [
        ("Sem login", "auto"),
        ("Edge", "edge"),
        ("Chrome", "chrome"),
        ("Firefox", "firefox"),
        ("Brave", "brave"),
    ]:
        pilula(linha_cookies, rotulo_cookies, var_cookies, valor_cookies)

    # ---- Botões de ação ---------------------------------------------------- #
    botoes = tk.Frame(raiz, bg=FUNDO)
    botoes.pack(fill="x", pady=(16, 0))

    btn_baixar = botao(botoes, "⬇  Baixar música", None, primario=True)
    btn_baixar.configure(font=(FONTE, 12, "bold"), padx=22, pady=10)
    btn_baixar.pack(side="left")

    btn_cancelar = botao(botoes, "Cancelar", downloader.cancelar)
    btn_cancelar.configure(state="disabled", pady=10)
    btn_cancelar.pack(side="left", padx=(10, 0))

    def abrir_pasta():
        pasta = Path(var_pasta.get()).expanduser()
        pasta.mkdir(parents=True, exist_ok=True)
        sistema = platform.system()
        if sistema == "Windows":
            os.startfile(pasta)  # noqa: S606 - abrir a pasta escolhida pelo usuário
        elif sistema == "Darwin":
            subprocess.Popen(["open", str(pasta)])
        else:
            subprocess.Popen(["xdg-open", str(pasta)])

    btn_abrir = botao(botoes, "Abrir pasta", abrir_pasta)
    btn_abrir.configure(pady=10)
    btn_abrir.pack(side="left", padx=(10, 0))

    # ---- Progresso, status e registro -------------------------------------- #
    linha_progresso = tk.Frame(raiz, bg=FUNDO)
    linha_progresso.pack(fill="x", pady=(18, 4))
    barra = ttk.Progressbar(
        linha_progresso, mode="determinate", maximum=100,
        style="Progresso.Horizontal.TProgressbar",
    )
    barra.pack(side="left", fill="x", expand=True)
    var_pct = tk.StringVar(value="0%")
    tk.Label(linha_progresso, textvariable=var_pct, bg=FUNDO, fg=TEXTO_SUAVE,
             font=(FONTE, 10, "bold"), width=5, anchor="e").pack(side="left")

    var_status = tk.StringVar(value="Cole o link e clique em 'Baixar música'.")
    lbl_status = tk.Label(
        raiz, textvariable=var_status, bg=FUNDO, fg=TEXTO_SUAVE,
        font=(FONTE, 10), anchor="w", wraplength=700, justify="left",
    )
    lbl_status.pack(fill="x")

    tk.Label(
        raiz,
        text="Use apenas para conteúdos que você tem o direito de baixar.",
        bg=FUNDO, fg="#666666", font=(FONTE, 8), anchor="w",
    ).pack(side="bottom", fill="x", pady=(10, 0))

    quadro_log = tk.Frame(raiz, bg=CARTAO, highlightbackground=BORDA,
                          highlightthickness=1)
    quadro_log.pack(fill="both", expand=True, pady=(12, 0))
    log = tk.Text(
        quadro_log, height=8, state="disabled", wrap="word",
        bg=CARTAO, fg=TEXTO_SUAVE, relief="flat", font=("Consolas", 9),
        padx=10, pady=8,
    )
    rolagem = ttk.Scrollbar(quadro_log, command=log.yview)
    log.configure(yscrollcommand=rolagem.set)
    log.pack(side="left", fill="both", expand=True)
    rolagem.pack(side="right", fill="y")

    # ---- Lógica ------------------------------------------------------------ #
    def registrar(msg: str) -> None:
        log.configure(state="normal")
        log.insert("end", msg + "\n")
        log.see("end")
        log.configure(state="disabled")

    def definir_botoes(baixando: bool) -> None:
        btn_baixar.configure(
            state="disabled" if baixando else "normal",
            bg=BORDA if baixando else ACENTO,
        )
        btn_cancelar.configure(state="normal" if baixando else "disabled")

    def trabalho(url, pasta, formato, qualidade, playlist, cookies):
        try:
            destino = downloader.baixar(
                url, pasta, formato, qualidade, playlist, cookies
            )
            eventos.put(("sucesso", str(destino)))
        except DownloadCancelled:
            eventos.put(("cancelado", None))
        except Exception as exc:  # mostra o erro sem derrubar a interface
            eventos.put(("erro", str(exc)))

    def iniciar_download():
        url = var_url.get().strip()
        if not validar_url(url):
            messagebox.showwarning(
                "Link inválido",
                "Cole um link válido do YouTube (youtube.com ou youtu.be).",
            )
            return
        definir_botoes(True)
        barra.configure(value=0)
        var_pct.set("0%")
        lbl_status.configure(fg=TEXTO_SUAVE)
        var_status.set("Preparando...")
        registrar(f"Iniciando: {url}")
        threading.Thread(
            target=trabalho,
            args=(
                url,
                var_pasta.get(),
                FORMATOS[var_formato.get()],
                var_qualidade.get(),
                var_playlist.get(),
                var_cookies.get(),
            ),
            daemon=True,
        ).start()

    btn_baixar.configure(command=iniciar_download)
    entrada_url.bind("<Return>", lambda _e: iniciar_download())

    def processar_eventos():
        try:
            while True:
                evento = eventos.get_nowait()
                tipo = evento[0]
                if tipo == "progresso":
                    barra.configure(value=evento[1])
                    var_pct.set(f"{evento[1]:.0f}%")
                    var_status.set(evento[2])
                elif tipo == "log":
                    registrar(evento[1])
                elif tipo == "sucesso":
                    definir_botoes(False)
                    barra.configure(value=100)
                    var_pct.set("100%")
                    lbl_status.configure(fg=VERDE)
                    var_status.set(f"✔ Pronto! Arquivos salvos em: {evento[1]}")
                    registrar("Download finalizado com sucesso.")
                elif tipo == "cancelado":
                    definir_botoes(False)
                    lbl_status.configure(fg=TEXTO_SUAVE)
                    var_status.set("Download cancelado.")
                    registrar("Download cancelado pelo usuário.")
                elif tipo == "erro":
                    definir_botoes(False)
                    lbl_status.configure(fg=ACENTO_HOVER)
                    var_status.set("Algo deu errado. Veja o registro abaixo.")
                    registrar(f"Erro: {evento[1]}")
                    messagebox.showerror("Erro no download", evento[1])
        except queue.Empty:
            pass
        janela.after(120, processar_eventos)

    if yt_dlp is None:
        var_status.set(
            "Dependência faltando: rode 'pip install -r requirements.txt' "
            "na pasta do app e abra de novo."
        )
        btn_baixar.configure(state="disabled", bg=BORDA)

    janela.after(120, processar_eventos)
    janela.mainloop()
    return 0


# --------------------------------------------------------------------------- #
# Modo terminal
# --------------------------------------------------------------------------- #
def baixar_pelo_terminal(args: argparse.Namespace) -> int:
    ultimo_pct = -1

    def progresso(pct: float, texto: str) -> None:
        nonlocal ultimo_pct
        if int(pct) != ultimo_pct:
            ultimo_pct = int(pct)
            print(f"\r{texto}  ({pct:.0f}%)", end="", flush=True)

    downloader = Downloader(on_progress=progresso, on_log=print)
    try:
        destino = downloader.baixar(
            args.url, args.output, args.format, args.quality,
            args.playlist, args.cookies,
        )
    except (ValueError, RuntimeError, DownloadError) as exc:
        print(f"\nErro: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelado.")
        return 130

    print(f"\nPronto! Arquivos salvos em: {destino}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Baixa o áudio de vídeos do YouTube (MP3/M4A/OPUS)."
    )
    parser.add_argument("url", nargs="?", help="Link do vídeo ou playlist. Sem link, abre a interface gráfica.")
    parser.add_argument("--format", choices=["mp3", "m4a", "opus", "original"], default="mp3")
    parser.add_argument("--quality", choices=QUALIDADES, default="320", help="Qualidade em kbps.")
    parser.add_argument(
        "--output",
        default=str(Path.home() / "Downloads" / "YouTube Music"),
        help="Pasta de destino.",
    )
    parser.add_argument("--playlist", action="store_true", help="Baixar a playlist inteira.")
    parser.add_argument(
        "--cookies-from-browser", dest="cookies", default="auto",
        choices=["auto", "none", "edge", "chrome", "firefox", "brave", "opera", "vivaldi"],
        help="Método de acesso ao YouTube (auto = sem login: clientes "
             "alternativos + PO Token local; ou o navegador de onde "
             "pegar os cookies de login).",
    )
    args = parser.parse_args()

    if args.url:
        return baixar_pelo_terminal(args)
    return abrir_interface()


if __name__ == "__main__":
    raise SystemExit(main())
