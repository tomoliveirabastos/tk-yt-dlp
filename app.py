#!/usr/bin/env python3
"""
YouTube Music Downloader
------------------------
App em Python (interface gráfica com Tkinter) para baixar o áudio
(MP3/M4A/OPUS) ou o vídeo completo em MP4 do YouTube usando o yt-dlp.

Uso:
    python app.py                      # abre a interface gráfica
    python app.py "URL_DO_VIDEO"       # baixa direto pelo terminal (MP3)
    python app.py "URL" --format m4a --quality 256 --output ./musicas
    python app.py "URL" --format mp4   # baixa o vídeo completo em MP4
    python app.py "URL_DA_PLAYLIST" --playlist

Use apenas para conteúdos que você tem o direito de baixar
(vídeos próprios, domínio público, Creative Commons etc.).
"""

from __future__ import annotations

import argparse
from pathlib import Path

from youtube_downloader.configuracao import Configuracao
from youtube_downloader.interface_grafica import InterfaceGrafica
from youtube_downloader.terminal import AplicativoTerminal


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Baixa o áudio (MP3/M4A/OPUS) ou o vídeo completo "
                    "em MP4 do YouTube."
    )
    parser.add_argument("url", nargs="?", help="Link do vídeo ou playlist. Sem link, abre a interface gráfica.")
    parser.add_argument(
        "--format",
        choices=["mp3", "m4a", "opus", "mp4", "original"],
        default="mp3",
        help="mp4 baixa o vídeo completo na melhor qualidade disponível.",
    )
    parser.add_argument("--quality", choices=Configuracao.QUALIDADES, default="320", help="Qualidade do áudio em kbps (não vale para MP4).")
    parser.add_argument(
        "--output",
        default=str(Path.home() / "Downloads" / "YouTube Music"),
        help="Pasta de destino.",
    )
    parser.add_argument("--playlist", action="store_true", help="Baixar a playlist inteira.")
    parser.add_argument(
        "--convert-existing", action="store_true",
        help="Converter os MP4 que já estão na pasta de destino "
             "(--output) para o formato escolhido, sem baixar nada.",
    )
    args = parser.parse_args()

    if args.url or args.convert_existing:
        return AplicativoTerminal(args).executar()
    return InterfaceGrafica().executar()


if __name__ == "__main__":
    raise SystemExit(main())
