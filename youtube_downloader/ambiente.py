"""Detecção do ambiente: URL, ffmpeg e runtimes JS."""

from __future__ import annotations

import platform
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlparse

from .configuracao import Configuracao


class Ambiente:
    """Consultas ao ambiente: URL, ffmpeg, runtimes JS e janela oculta."""

    @staticmethod
    def validar_url(url: str) -> bool:
        """Confere se a URL é mesmo do YouTube."""
        try:
            partes = urlparse(url.strip())
        except ValueError:
            return False
        host = (partes.hostname or "").lower()
        return partes.scheme in ("http", "https") and any(
            host == h or host.endswith("." + h) for h in Configuracao.HOSTS_PERMITIDOS
        )

    @staticmethod
    def localizar_ffmpeg() -> str | None:
        """
        Acha um ffmpeg utilizável para converter o áudio.

        Prefere o binário que vem com o pacote imageio-ffmpeg: ele é uma
        versão conhecida, com os codificadores de MP3/M4A/OPUS, e evita
        atalhos/shims do sistema (como os do Chocolatey no Windows) que podem
        fazer a conversão falhar silenciosamente. Se o pacote não estiver
        instalado, usa o ffmpeg do sistema.
        """
        try:
            import imageio_ffmpeg

            caminho = imageio_ffmpeg.get_ffmpeg_exe()
            if caminho and Path(caminho).is_file():
                return caminho
        except Exception:
            pass
        return shutil.which("ffmpeg")

    @staticmethod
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

    @staticmethod
    def opcoes_sem_janela() -> dict:
        """Evita abrir uma janela de console no Windows ao rodar comandos."""
        if platform.system() == "Windows":
            return {"creationflags": subprocess.CREATE_NO_WINDOW}
        return {}
