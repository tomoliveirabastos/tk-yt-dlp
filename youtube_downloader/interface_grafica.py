"""Interface gráfica (Tkinter) do aplicativo."""

from __future__ import annotations

import os
import platform
import queue
import subprocess
import threading
from pathlib import Path

from .ambiente import Ambiente
from .configuracao import Configuracao
from .downloader import Downloader
from .popup_doacao import PopupDoacao

try:
    import yt_dlp
    from yt_dlp.utils import DownloadCancelled, DownloadError
except ImportError:  # dependência ainda não instalada
    yt_dlp = None
    DownloadCancelled = DownloadError = Exception


class InterfaceGrafica:
    """
    Interface gráfica (Tkinter): janela principal com link, pasta,
    formato/qualidade, playlist, botões de ação, progresso e
    registro. O estado fica em atributos e cada ação é um método.
    """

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

    def __init__(self):
        self._tk = None
        self._filedialog = None
        self._messagebox = None
        self._ttk = None
        self._eventos: queue.Queue = queue.Queue()
        self._downloader = Downloader(
            on_progress=lambda pct, texto: self._eventos.put(
                ("progresso", pct, texto)),
            on_log=lambda msg: self._eventos.put(("log", msg)),
        )
        self._janela = None
        self._icone = Path(__file__).resolve().parent.parent / "icon.ico"
        self._raiz = None
        self._cartao = None
        self._var_url = None
        self._entrada_url = None
        self._var_pasta = None
        self._var_formato = None
        self._botoes_qualidade = []
        self._var_qualidade = None
        self._var_playlist = None
        self._btn_baixar = None
        self._btn_cancelar = None
        self._btn_converter = None
        self._barra = None
        self._var_pct = None
        self._var_status = None
        self._lbl_status = None
        self._log = None

    @classmethod
    def _tema(cls) -> dict:
        return {
            nome: getattr(cls, nome)
            for nome in ("FUNDO", "CARTAO", "CAMPO", "BORDA", "TEXTO",
                         "TEXTO_SUAVE", "ACENTO", "ACENTO_HOVER",
                         "VERDE", "FONTE")
        }

    def executar(self) -> int:
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk

        self._tk = tk
        self._filedialog = filedialog
        self._messagebox = messagebox
        self._ttk = ttk

        self._janela = self._tk.Tk()
        self._janela.title("YouTube Music Downloader")
        self._icone = Path(__file__).resolve().parent.parent / "icon.ico"
        if self._icone.is_file():
            try:
                self._janela.iconbitmap(str(self._icone))
            except self._tk.TclError:
                pass
        self._janela.geometry("760x700")
        self._janela.minsize(640, 600)
        self._janela.configure(bg=self.FUNDO)

        estilo = self._ttk.Style(self._janela)
        if "clam" in estilo.theme_names():
            estilo.theme_use("clam")
        estilo.configure(
            "Progresso.Horizontal.TProgressbar",
            troughcolor=self.CAMPO,
            background=self.ACENTO,
            bordercolor=self.FUNDO,
            lightcolor=self.ACENTO,
            darkcolor=self.ACENTO,
            thickness=10,
        )

        self._raiz = self._tk.Frame(self._janela, bg=self.FUNDO, padx=24, pady=20)
        self._raiz.pack(fill="both", expand=True)

        # ---- Cabeçalho -------------------------------------------------------- #
        self._tk.Label(
            self._raiz, text="🎵  YouTube Music Downloader", bg=self.FUNDO, fg=self.TEXTO,
            font=(self.FONTE, 20, "bold"), anchor="w",
        ).pack(fill="x")
        self._tk.Label(
            self._raiz,
            text="Cole o link e baixe o áudio em MP3, M4A ou OPUS — ou o vídeo completo em MP4.",
            bg=self.FUNDO, fg=self.TEXTO_SUAVE, font=(self.FONTE, 10), anchor="w",
        ).pack(fill="x", pady=(2, 16))

        # ---- Cartão principal -------------------------------------------------- #
        cartao = self._tk.Frame(self._raiz, bg=self.CARTAO, padx=18, pady=16,
                          highlightbackground=self.BORDA, highlightthickness=1)
        cartao.pack(fill="x")
        cartao.columnconfigure(0, weight=1)

        self._cartao = cartao
        self._criar_campos()
        self._criar_botoes_acao()
        self._criar_progresso_e_log()
        self._btn_baixar.configure(command=self._iniciar_download)
        self._btn_converter.configure(command=self._iniciar_conversao)
        self._entrada_url.bind(
            "<Return>", lambda _e: self._iniciar_download())

        if yt_dlp is None:
            self._var_status.set(
                "Dependência faltando: rode 'pip install -r requirements.txt' "
                "na pasta do app e abra de novo."
            )
            self._btn_baixar.configure(state="disabled", bg=self.BORDA)

        # Popup de doação toda vez que o app abre.
        popup = PopupDoacao(self._janela, self._tema(), self._icone)
        self._janela.after(400, popup.mostrar)
        self._janela.after(120, self._processar_eventos)
        self._janela.mainloop()
        return 0

    def _criar_campos(self) -> None:
        # Link
        self._rotulo(self._cartao, "LINK DO VÍDEO OU PLAYLIST", 0)
        self._var_url = self._tk.StringVar()
        self._entrada_url = self._campo(self._cartao, self._var_url, 1)
        self._entrada_url.focus_set()


        self._botao(self._cartao, "Colar", self._colar).grid(row=1, column=1, sticky="ew")

        # Pasta de destino
        self._rotulo(self._cartao, "SALVAR EM", 2)
        # espaçamento entre os blocos
        self._cartao.grid_rowconfigure(2, pad=14)
        pasta_padrao = Path.home() / "Downloads" / "YouTube Music"
        self._var_pasta = self._tk.StringVar(value=str(pasta_padrao))
        self._campo(self._cartao, self._var_pasta, 3)


        self._botao(self._cartao, "Escolher...", self._escolher_pasta).grid(row=3, column=1, sticky="ew")

        # Formato (botões tipo "pílula")
        linha_opcoes = self._tk.Frame(self._cartao, bg=self.CARTAO)
        linha_opcoes.grid(row=4, column=0, columnspan=2, sticky="w", pady=(16, 0))

        self._tk.Label(linha_opcoes, text="Formato:", bg=self.CARTAO, fg=self.TEXTO_SUAVE,
                 font=(self.FONTE, 10)).pack(side="left", padx=(0, 8))

        self._var_formato = self._tk.StringVar(value="MP3")
        self._botoes_qualidade = []


        for nome in Configuracao.FORMATOS:
            self._pilula(linha_opcoes, nome, self._var_formato, nome, self._ao_mudar_formato)

        # Qualidade + playlist
        linha_qualidade = self._tk.Frame(self._cartao, bg=self.CARTAO)
        linha_qualidade.grid(row=5, column=0, columnspan=2, sticky="w", pady=(12, 0))

        self._tk.Label(linha_qualidade, text="Qualidade:", bg=self.CARTAO, fg=self.TEXTO_SUAVE,
                 font=(self.FONTE, 10)).pack(side="left", padx=(0, 8))

        self._var_qualidade = self._tk.StringVar(value="320")
        for qualidade in Configuracao.QUALIDADES:
            self._botoes_qualidade.append(
                self._pilula(linha_qualidade, f"{qualidade} kbps", self._var_qualidade, qualidade)
            )

        self._var_playlist = self._tk.BooleanVar(value=False)
        self._tk.Checkbutton(
            linha_qualidade, text="Baixar playlist inteira", variable=self._var_playlist,
            bg=self.CARTAO, fg=self.TEXTO, selectcolor=self.CAMPO, activebackground=self.CARTAO,
            activeforeground=self.TEXTO, font=(self.FONTE, 10), cursor="hand2",
            highlightthickness=0, bd=0,
        ).pack(side="left", padx=(14, 0))

    def _criar_botoes_acao(self) -> None:
        # ---- Botões de ação ---------------------------------------------------- #
        botoes = self._tk.Frame(self._raiz, bg=self.FUNDO)
        botoes.pack(fill="x", pady=(16, 0))

        self._btn_baixar = self._botao(botoes, "⬇  Baixar", None, primario=True)
        self._btn_baixar.configure(font=(self.FONTE, 12, "bold"), padx=22, pady=10)
        self._btn_baixar.pack(side="left")

        self._btn_cancelar = self._botao(botoes, "Cancelar", self._downloader.cancelar)
        self._btn_cancelar.configure(state="disabled", pady=10)
        self._btn_cancelar.pack(side="left", padx=(10, 0))


        btn_abrir = self._botao(botoes, "Abrir pasta", self._abrir_pasta)
        btn_abrir.configure(pady=10)
        btn_abrir.pack(side="left", padx=(10, 0))

        self._btn_converter = self._botao(botoes, "Converter MP4s", None)
        self._btn_converter.configure(pady=10)
        self._btn_converter.pack(side="left", padx=(10, 0))

    def _criar_progresso_e_log(self) -> None:
        # ---- Progresso, status e registro -------------------------------------- #
        linha_progresso = self._tk.Frame(self._raiz, bg=self.FUNDO)
        linha_progresso.pack(fill="x", pady=(18, 4))
        self._barra = self._ttk.Progressbar(
            linha_progresso, mode="determinate", maximum=100,
            style="Progresso.Horizontal.TProgressbar",
        )
        self._barra.pack(side="left", fill="x", expand=True)
        self._var_pct = self._tk.StringVar(value="0%")
        self._tk.Label(linha_progresso, textvariable=self._var_pct, bg=self.FUNDO, fg=self.TEXTO_SUAVE,
                 font=(self.FONTE, 10, "bold"), width=5, anchor="e").pack(side="left")

        self._var_status = self._tk.StringVar(value="Cole o link e clique em 'Baixar'.")
        self._lbl_status = self._tk.Label(
            self._raiz, textvariable=self._var_status, bg=self.FUNDO, fg=self.TEXTO_SUAVE,
            font=(self.FONTE, 10), anchor="w", wraplength=700, justify="left",
        )
        self._lbl_status.pack(fill="x")

        self._tk.Label(
            self._raiz,
            text="Use apenas para conteúdos que você tem o direito de baixar.",
            bg=self.FUNDO, fg="#666666", font=(self.FONTE, 8), anchor="w",
        ).pack(side="bottom", fill="x", pady=(10, 0))

        quadro_log = self._tk.Frame(self._raiz, bg=self.CARTAO, highlightbackground=self.BORDA,
                              highlightthickness=1)
        quadro_log.pack(fill="both", expand=True, pady=(12, 0))
        self._log = self._tk.Text(
            quadro_log, height=8, state="disabled", wrap="word",
            bg=self.CARTAO, fg=self.TEXTO_SUAVE, relief="flat", font=("Consolas", 9),
            padx=10, pady=8,
        )
        rolagem = self._ttk.Scrollbar(quadro_log, command=self._log.yview)
        self._log.configure(yscrollcommand=rolagem.set)
        self._log.pack(side="left", fill="both", expand=True)
        rolagem.pack(side="right", fill="y")


    def _rotulo(self, pai, texto, linha):
        self._tk.Label(
            pai, text=texto, bg=self.CARTAO, fg=self.TEXTO_SUAVE,
            font=(self.FONTE, 9, "bold"), anchor="w",
        ).grid(row=linha, column=0, sticky="w", pady=(0, 5))

    def _campo(self, pai, variavel, linha):
        entrada = self._tk.Entry(
            pai, textvariable=variavel, bg=self.CAMPO, fg=self.TEXTO,
            insertbackground=self.TEXTO, relief="flat", font=(self.FONTE, 11),
            highlightbackground=self.BORDA, highlightthickness=1,
            highlightcolor=self.ACENTO,
        )
        entrada.grid(row=linha, column=0, sticky="ew", ipady=7, padx=(0, 8))
        return entrada

    def _botao(self, pai, texto, comando, primario=False):
        btn = self._tk.Button(
            pai, text=texto, command=comando, relief="flat", cursor="hand2",
            font=(self.FONTE, 10, "bold" if primario else "normal"),
            bg=self.ACENTO if primario else self.CAMPO,
            fg="white" if primario else self.TEXTO,
            activebackground=self.ACENTO_HOVER if primario else self.BORDA,
            activeforeground="white",
            padx=16, pady=7,
            disabledforeground=self.TEXTO_SUAVE,
        )
        return btn

    def _colar(self):
        try:
            self._var_url.set(self._janela.clipboard_get().strip())
            self._entrada_url.icursor("end")
        except self._tk.TclError:
            pass

    def _escolher_pasta(self):
        pasta = self._filedialog.askdirectory(initialdir=self._var_pasta.get() or str(Path.home()))
        if pasta:
            self._var_pasta.set(pasta)

    def _pilula(self, pai, texto, variavel, valor, comando=None):
        rb = self._tk.Radiobutton(
            pai, text=texto, variable=variavel, value=valor,
            indicatoron=0, relief="flat", cursor="hand2",
            font=(self.FONTE, 10), padx=12, pady=5,
            bg=self.CAMPO, fg=self.TEXTO, selectcolor=self.ACENTO,
            activebackground=self.BORDA, activeforeground=self.TEXTO,
            disabledforeground="#666666",
            command=comando,
        )
        rb.pack(side="left", padx=(0, 6))
        return rb

    def _ao_mudar_formato(self):
        # A qualidade em kbps só vale para o áudio. No MP4 (vídeo) o
        # app baixa a melhor qualidade de vídeo disponível, e no
        # Original salva como o YouTube entrega.
        sem_qualidade = Configuracao.FORMATOS[self._var_formato.get()] in ("original", "mp4")
        for btn in self._botoes_qualidade:
            btn.configure(state="disabled" if sem_qualidade else "normal")

    def _abrir_pasta(self):
        pasta = Path(self._var_pasta.get()).expanduser()
        pasta.mkdir(parents=True, exist_ok=True)
        sistema = platform.system()
        if sistema == "Windows":
            os.startfile(pasta)  # noqa: S606 - abrir a pasta escolhida pelo usuário
        elif sistema == "Darwin":
            subprocess.Popen(["open", str(pasta)])
        else:
            subprocess.Popen(["xdg-open", str(pasta)])

    def _registrar(self, msg: str) -> None:
        self._log.configure(state="normal")
        self._log.insert("end", msg + "\n")
        self._log.see("end")
        self._log.configure(state="disabled")

    def _definir_botoes(self, baixando: bool) -> None:
        self._btn_baixar.configure(
            state="disabled" if baixando else "normal",
            bg=self.BORDA if baixando else self.ACENTO,
        )
        self._btn_cancelar.configure(state="normal" if baixando else "disabled")
        self._btn_converter.configure(state="disabled" if baixando else "normal")

    def _trabalho(self, url, pasta, formato, qualidade, playlist):
        try:
            destino = self._downloader.baixar(
                url, pasta, formato, qualidade, playlist
            )
            self._eventos.put(("sucesso", str(destino)))
        except DownloadCancelled:
            self._eventos.put(("cancelado", None))
        except Exception as exc:  # mostra o erro sem derrubar a interface
            self._eventos.put(("erro", str(exc)))

    def _trabalho_conversao(self, pasta, formato, qualidade):
        try:
            destino = self._downloader.converter_existentes(pasta, formato, qualidade)
            self._eventos.put(("sucesso", str(destino)))
        except DownloadCancelled:
            self._eventos.put(("cancelado", None))
        except Exception as exc:  # mostra o erro sem derrubar a interface
            self._eventos.put(("erro", str(exc)))

    def _iniciar_conversao(self):
        formato = Configuracao.FORMATOS[self._var_formato.get()]
        if formato == "original":
            self._messagebox.showwarning(
                "Escolha um formato",
                "Selecione MP3, M4A ou OPUS para converter os MP4 da "
                "pasta para áudio, ou MP4 (vídeo) para corrigir os MP4 "
                "da pasta e eles tocarem no Media Player.",
            )
            return
        pasta = self._var_pasta.get()
        if formato == "mp4":
            texto_confirmacao = (
                f"Corrigir todos os arquivos MP4 de:\n{pasta}\n"
                "(incluindo subpastas) para tocarem no Media Player?\n\n"
                "Cada arquivo só é substituído depois que a correção "
                "dele termina com sucesso."
            )
        else:
            texto_confirmacao = (
                f"Converter todos os arquivos MP4 de:\n{pasta}\n"
                f"(incluindo subpastas) para {formato.upper()}?\n\n"
                "Cada MP4 original só é apagado depois que a conversão "
                "dele termina com sucesso."
            )
        confirmar = self._messagebox.askyesno(
            "Converter MP4s da pasta", texto_confirmacao
        )
        if not confirmar:
            return
        self._definir_botoes(True)
        self._barra.configure(value=0)
        self._var_pct.set("0%")
        self._lbl_status.configure(fg=self.TEXTO_SUAVE)
        self._var_status.set("Convertendo os MP4 da pasta...")
        self._registrar(f"Convertendo MP4s existentes em: {pasta}")
        threading.Thread(
            target=self._trabalho_conversao,
            args=(pasta, formato, self._var_qualidade.get()),
            daemon=True,
        ).start()

    def _iniciar_download(self):
        url = self._var_url.get().strip()
        if not Ambiente.validar_url(url):
            self._messagebox.showwarning(
                "Link inválido",
                "Cole um link válido do YouTube (youtube.com ou youtu.be).",
            )
            return
        self._definir_botoes(True)
        self._barra.configure(value=0)
        self._var_pct.set("0%")
        self._lbl_status.configure(fg=self.TEXTO_SUAVE)
        self._var_status.set("Preparando...")
        self._registrar(f"Iniciando: {url}")
        threading.Thread(
            target=self._trabalho,
            args=(
                url,
                self._var_pasta.get(),
                Configuracao.FORMATOS[self._var_formato.get()],
                self._var_qualidade.get(),
                self._var_playlist.get(),
            ),
            daemon=True,
        ).start()

    def _processar_eventos(self):
        try:
            while True:
                evento = self._eventos.get_nowait()
                tipo = evento[0]
                if tipo == "progresso":
                    self._barra.configure(value=evento[1])
                    self._var_pct.set(f"{evento[1]:.0f}%")
                    self._var_status.set(evento[2])
                elif tipo == "self._log":
                    self._registrar(evento[1])
                elif tipo == "sucesso":
                    self._definir_botoes(False)
                    self._barra.configure(value=100)
                    self._var_pct.set("100%")
                    self._lbl_status.configure(fg=self.VERDE)
                    self._var_status.set(f"✔ Pronto! Arquivos salvos em: {evento[1]}")
                    self._registrar("Finalizado com sucesso.")
                elif tipo == "cancelado":
                    self._definir_botoes(False)
                    self._lbl_status.configure(fg=self.TEXTO_SUAVE)
                    self._var_status.set("Cancelado.")
                    self._registrar("Cancelado pelo usuário.")
                elif tipo == "erro":
                    self._definir_botoes(False)
                    self._lbl_status.configure(fg=self.ACENTO_HOVER)
                    self._var_status.set("Algo deu errado. Veja o registro abaixo.")
                    self._registrar(f"Erro: {evento[1]}")
                    self._messagebox.showerror("Erro no download", evento[1])
        except queue.Empty:
            pass
        self._janela.after(120, self._processar_eventos)
