"""Gerador local de PO Token via contêiner Docker."""

from __future__ import annotations

import shutil
import subprocess
import threading
import urllib.request

from .ambiente import Ambiente


class ProvedorPoToken:
    """
    Garante o gerador local de PO Token (bgutil-ytdlp-pot-provider)
    rodando via Docker, para baixar sem login quando o YouTube exige
    a prova de cliente real. O plugin de mesmo nome, instalado pelo
    requirements.txt, conversa com ele durante o download.
    """

    def __init__(self, on_log=None):
        self._on_log = on_log or (lambda msg: None)

    def disponivel(self) -> bool:
        """Confere se o gerador local de PO Token está respondendo."""
        try:
            with urllib.request.urlopen(
                "http://127.0.0.1:4416/ping", timeout=2
            ) as resposta:
                return resposta.status == 200
        except Exception:
            return False

    def garantir(self) -> bool:
        """
        Garante o gerador de PO Token rodando, sem precisar de login.

        O PO Token é a prova que o YouTube pede para aceitar pedidos de
        clientes que não são um navegador logado. Quem gera é o serviço
        bgutil-ytdlp-pot-provider, que roda localmente via Docker; o plugin
        de mesmo nome (instalado pelo requirements.txt) conversa com ele
        automaticamente durante o download.
        """
        if self.disponivel():
            return True

        docker = shutil.which("docker")
        if not docker:
            self._on_log(
                "Gerador de PO Token indisponível (Docker não encontrado)."
            )
            return False

        if not self._rodar_docker(docker, "info", timeout=10):
            self._on_log(
                "Gerador de PO Token indisponível: o Docker Desktop não "
                "parece estar rodando. Abra o Docker Desktop e tente de novo "
                "para baixar sem login."
            )
            return False

        self._on_log("Iniciando o gerador local de PO Token (sem login)...")
        if not self._rodar_docker(docker, "start", "bgutil-provider"):
            # Primeira vez: cria o contêiner (baixa a imagem, pode demorar).
            self._on_log(
                "Primeira vez: baixando o componente do PO Token, "
                "isso pode levar alguns minutos..."
            )
            if not self._rodar_docker(docker, 
                "run", "-d", "--name", "bgutil-provider", "--init",
                "--restart", "unless-stopped",
                "-p", "127.0.0.1:4416:4416",
                "brainicism/bgutil-ytdlp-pot-provider",
                timeout=600,
            ):
                self._on_log("Não consegui iniciar o gerador de PO Token.")
                return False

        for _ in range(30):
            if self.disponivel():
                self._on_log("Gerador de PO Token pronto.")
                return True
            threading.Event().wait(1)
        self._on_log("O gerador de PO Token não respondeu a tempo.")
        return False

    def _rodar_docker(self, docker: str, *args: str, timeout: int = 30) -> bool:
        try:
            resultado = subprocess.run(
                [docker, *args],
                capture_output=True, text=True, timeout=timeout,
                **Ambiente.opcoes_sem_janela(),
            )
            return resultado.returncode == 0
        except Exception:
            return False
