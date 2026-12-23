"""Testes unitários do YouTube Music Downloader.

Rodar a partir da raiz do projeto:

    python -m unittest discover -s tests -v

Nenhum teste acessa a internet, o YouTube ou o Docker real:
rede, subprocess e yt-dlp são mockados. O único teste que usa
ferramenta real é a conversão MP4 -> MP3, pulada sem ffmpeg.
"""
