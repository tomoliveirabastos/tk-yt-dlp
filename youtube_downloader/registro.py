"""Adaptador de log do yt-dlp para a interface/terminal."""

from __future__ import annotations

import re


class RegistroYtDlp:
    """Redireciona as mensagens do yt-dlp para a interface/terminal."""

    def __init__(self, callback):
        self._callback = callback

    @staticmethod
    def limpar(msg: str) -> str:
        # Remove códigos de cor ANSI que poluem o registro da interface.
        return re.sub(r"\x1b\[[0-9;]*m", "", str(msg))

    def debug(self, msg):
        if msg.startswith("[debug]"):
            return
        self._callback(self.limpar(msg))

    def info(self, msg):
        self._callback(self.limpar(msg))

    def warning(self, msg):
        self._callback(f"Aviso: {self.limpar(msg)}")

    def error(self, msg):
        self._callback(f"Erro: {self.limpar(msg)}")
