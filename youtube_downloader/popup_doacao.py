"""Popup de doação via Pix exibido ao abrir o app."""

from __future__ import annotations

from pathlib import Path

from .configuracao import Configuracao
from .doacao_pix import DoacaoPix


class PopupDoacao:
    """
    Popup de doação via Pix, exibido toda vez que a interface abre:
    QR Code gerado da chave Pix configurada, imagem
    qrcode-doacao.png como alternativa ou aviso de demonstração,
    com o código copia e cola quando há chave.
    """

    def __init__(self, janela_pai, tema: dict, icone: Path):
        self._janela_pai = janela_pai
        self._tema = tema
        self._icone = icone
        self._tk = None
        self._popup = None
        self._btn_copiar = None
        self._imagem_qr = None
        self._codigo_copia = ""

    def _copiar_codigo(self) -> None:
        self._popup.clipboard_clear()
        self._popup.clipboard_append(self._codigo_copia)
        self._btn_copiar.configure(text="Código copiado ✓")
        self._popup.after(2000, lambda: self._btn_copiar.configure(
            text="Copiar código Pix"))

    def mostrar(self) -> None:
        import tkinter as tk

        self._tk = tk
        popup = tk.Toplevel(self._janela_pai)
        self._popup = popup
        popup.title("Apoie o projeto 💛")
        popup.configure(bg=self._tema["FUNDO"])
        popup.resizable(False, False)
        popup.transient(self._janela_pai)
        if self._icone.is_file():
            try:
                popup.iconbitmap(str(self._icone))
            except tk.TclError:
                pass

        moldura = tk.Frame(popup, bg=self._tema["FUNDO"], padx=28, pady=24)
        moldura.pack(fill="both", expand=True)
        tk.Label(
            moldura, text="Gostou do app? Apoie com um Pix 💛",
            bg=self._tema["FUNDO"], fg=self._tema["TEXTO"], font=(self._tema["FONTE"], 15, "bold"),
        ).pack()
        tk.Label(
            moldura,
            text="Este aplicativo é gratuito. Se ele te ajudou, considere\n"
                 "fazer uma doação de qualquer valor pelo Pix.",
            bg=self._tema["FUNDO"], fg=self._tema["TEXTO_SUAVE"], font=(self._tema["FONTE"], 10), justify="center",
        ).pack(pady=(6, 16))

        caixa_qr = tk.Frame(moldura, bg="#ffffff", padx=14, pady=14)
        caixa_qr.pack()
        self._codigo_copia = ""
        self._imagem_qr = None
        arquivo_qr = Path(__file__).resolve().parent.parent / "qrcode-doacao.png"
        if Configuracao.PIX_CHAVE.strip():
            self._codigo_copia = DoacaoPix().payload()
            try:
                import segno

                qr = segno.make(self._codigo_copia, error="m")
                linhas = list(qr.matrix_iter(scale=1, border=2))
                tamanho = len(linhas)
                celula = max(4, 240 // tamanho)
                lado = tamanho * celula
                tela = tk.Canvas(
                    caixa_qr, width=lado, height=lado,
                    bg="#ffffff", highlightthickness=0,
                )
                tela.pack()
                for y, linha in enumerate(linhas):
                    for x, modulo in enumerate(linha):
                        if modulo:
                            tela.create_rectangle(
                                x * celula, y * celula,
                                (x + 1) * celula, (y + 1) * celula,
                                fill="#000000", outline="",
                            )
            except ImportError:
                tk.Label(
                    caixa_qr,
                    text="Use o código Pix copia e cola abaixo.",
                    bg="#ffffff", fg="#444444", font=(self._tema["FONTE"], 10),
                    padx=20, pady=40,
                ).pack()
        elif arquivo_qr.is_file():
            try:
                self._imagem_qr = tk.PhotoImage(file=str(arquivo_qr))
                maior = max(self._imagem_qr.width(), self._imagem_qr.height())
                if maior > 260:
                    self._imagem_qr = self._imagem_qr.subsample(-(-maior // 260))
                tk.Label(caixa_qr, image=self._imagem_qr, bg="#ffffff").pack()
                # self._imagem_qr fica no objeto: evita coleta de lixo
            except tk.TclError:
                self._imagem_qr = None
        if not Configuracao.PIX_CHAVE.strip() and self._imagem_qr is None:
            tk.Label(
                caixa_qr,
                text="QR Code de demonstração\n\n"
                     "Configure Configuracao.PIX_CHAVE no app.py ou coloque\n"
                     "uma imagem qrcode-doacao.png ao lado do app.",
                bg="#ffffff", fg="#666666", font=(self._tema["FONTE"], 10),
                justify="center", padx=24, pady=56,
            ).pack()

        if self._codigo_copia:
            tk.Label(
                moldura, text="Ou copie o código Pix:",
                bg=self._tema["FUNDO"], fg=self._tema["TEXTO_SUAVE"], font=(self._tema["FONTE"], 9),
            ).pack(pady=(16, 4))
            entrada = tk.Entry(
                moldura, bg=self._tema["CAMPO"], fg=self._tema["TEXTO_SUAVE"], relief="flat",
                font=(self._tema["FONTE"], 8), justify="center", width=52,
                highlightbackground=self._tema["BORDA"], highlightthickness=1,
            )
            entrada.insert(0, self._codigo_copia)
            entrada.configure(state="readonly")
            entrada.pack(fill="x")

            self._btn_copiar = tk.Button(
                moldura, text="Copiar código Pix", command=self._copiar_codigo,
                bg=self._tema["CAMPO"], fg=self._tema["TEXTO"], activebackground=self._tema["BORDA"],
                activeforeground=self._tema["TEXTO"], relief="flat", cursor="hand2",
                font=(self._tema["FONTE"], 10, "bold"), padx=18, pady=8,
            )
            self._btn_copiar.pack(pady=(10, 0))

        tk.Button(
            moldura, text="Agora não, obrigado", command=popup.destroy,
            bg=self._tema["ACENTO"], fg="#ffffff", activebackground=self._tema["ACENTO_HOVER"],
            activeforeground="#ffffff", relief="flat", cursor="hand2",
            font=(self._tema["FONTE"], 11, "bold"), padx=22, pady=10,
        ).pack(pady=(18, 0))

        popup.update_idletasks()
        x = self._janela_pai.winfo_rootx() + (self._janela_pai.winfo_width() - popup.winfo_width()) // 2
        y = self._janela_pai.winfo_rooty() + (self._janela_pai.winfo_height() - popup.winfo_height()) // 2
        popup.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        popup.grab_set()
        popup.focus_set()
