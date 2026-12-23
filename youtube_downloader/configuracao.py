"""Configuração central do aplicativo."""

from __future__ import annotations


class Configuracao:
    """Constantes do aplicativo, agrupadas num só lugar."""

    FORMATOS = {
        "MP3": "mp3",
        "M4A": "m4a",
        "OPUS": "opus",
        "MP4 (vídeo)": "mp4",
        "Original": "original",
    }
    QUALIDADES = ["320", "256", "192", "128"]
    HOSTS_PERMITIDOS = ("youtube.com", "youtu.be", "youtube-nocookie.com")

    # Doação via Pix (popup exibido toda vez que o app abre).
    # Preencha PIX_CHAVE com a chave que recebe as doações (e-mail,
    # telefone, CPF/CNPJ ou aleatória) e o QR Code é gerado
    # automaticamente. Alternativa: coloque uma imagem
    # "qrcode-doacao.png" ao lado do app.py com o QR Code pronto;
    # ela é usada quando PIX_CHAVE estiver vazia.
    PIX_CHAVE = ""
    PIX_NOME = "WASHINGTON OLIVEIRA"  # nome do recebedor (máx. 25 caracteres)
    PIX_CIDADE = "SAO PAULO"          # cidade do recebedor (máx. 15 caracteres)
