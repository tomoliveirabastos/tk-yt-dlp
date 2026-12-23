#!/usr/bin/env python3
"""
Gera o instalador Windows do YouTube Music Downloader.

Uso (no Windows, na pasta do projeto):

    python build_installer.py

O que ele faz, sozinho:

1. Monta a pasta ``build/installer-staging/app`` com:
   - o runtime do Python atual (python.exe, pythonw.exe, DLLs, Lib,
     tcl/tk), copiado da instalação que está rodando este script;
   - as dependências do ``requirements.txt`` instaladas para Windows
     64 bits (yt-dlp, ffmpeg etc.);
   - os arquivos do app (app.py, pacote youtube_downloader/, README, ícone).
2. Localiza o NSIS (``makensis``). Se não estiver instalado, baixa o
   NSIS portátil oficial para ``build/nsis`` (só na primeira vez).
3. Compila o ``installer.nsi`` e gera
   ``YouTubeMusicDownloader-Setup.exe`` na pasta do projeto.

Pré-requisitos: Windows 64 bits, Python 3.11+ instalado com Tkinter
(a opção padrão do instalador do python.org) e internet na primeira
execução (para baixar as dependências e, se preciso, o NSIS).

O instalador gerado instala por usuário (sem administrador), cria
atalhos na área de trabalho e no menu Iniciar e registra o
desinstalador. Quem recebe o instalador não precisa ter Python.
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
BUILD = RAIZ / "build"
STAGING = BUILD / "installer-staging" / "app"
SAIDA = RAIZ / "YouTubeMusicDownloader-Setup.exe"

NSIS_VERSAO = "3.11"
# O SourceForge responde 403 para o urllib do Python, então o
# download tenta primeiro o curl.exe do Windows e o PowerShell.
NSIS_URLS = [
    "https://downloads.sourceforge.net/project/nsis/"
    f"NSIS%203/{NSIS_VERSAO}/nsis-{NSIS_VERSAO}.zip",
    "https://sourceforge.net/projects/nsis/files/"
    f"NSIS%203/{NSIS_VERSAO}/nsis-{NSIS_VERSAO}.zip/download",
]

ARQUIVOS_APP = ["app.py", "README.md", "requirements.txt",
                "icon.ico", "icon.png"]

# Pacotes Python do app, copiados inteiros para o instalador.
PASTAS_APP = ["youtube_downloader"]

# Pastas da Lib que o app não usa e só pesam no instalador.
LIB_IGNORAR = {
    "site-packages", "test", "idlelib", "ensurepip", "venv",
    "__pycache__", "turtledemo",
}


def log(texto: str) -> None:
    print(f"[build] {texto}", flush=True)


def erro(texto: str) -> "SystemExit":
    return SystemExit(f"\nERRO: {texto}")


def verificar_ambiente() -> Path:
    """Confere Windows/Python/Tkinter e devolve a pasta do Python."""
    if platform.system() != "Windows":
        raise erro(
            "este script gera o instalador no Windows. "
            "Rode-o no seu PC com: python build_installer.py"
        )
    if sys.version_info < (3, 11):
        raise erro("use Python 3.11 ou mais novo para gerar o instalador.")
    if platform.machine().lower() not in ("amd64", "x86_64"):
        raise erro("este script espera um Python 64 bits (amd64).")
    try:
        import tkinter  # noqa: F401
    except ImportError:
        raise erro(
            "o Python atual não tem Tkinter. Reinstale o Python do "
            "python.org mantendo a opção 'tcl/tk and IDLE' marcada."
        )
    base = Path(sys.base_prefix)
    for nome in ("python.exe", "pythonw.exe", "DLLs", "Lib", "tcl"):
        if not (base / nome).exists():
            raise erro(
                f"não achei '{nome}' em {base}. Rode com o Python "
                "instalado do python.org (não o da Microsoft Store)."
            )
    return base


def copiar_arvore(origem: Path, destino: Path,
                  ignorar: set[str] | None = None) -> None:
    def _ignorar(_pasta: str, nomes: list[str]) -> list[str]:
        bloqueados = {"__pycache__"}
        if ignorar:
            bloqueados |= ignorar
        return [n for n in nomes if n in bloqueados]

    shutil.copytree(origem, destino, ignore=_ignorar)


def montar_staging(base_python: Path) -> None:
    log("Montando a pasta do pacote...")
    if STAGING.parent.exists():
        shutil.rmtree(STAGING.parent)
    STAGING.mkdir(parents=True)

    # Runtime do Python atual.
    for nome in ("python.exe", "pythonw.exe", "python3.dll",
                 f"python{sys.version_info.major}"
                 f"{sys.version_info.minor}.dll"):
        origem = base_python / nome
        if origem.exists():
            shutil.copy2(origem, STAGING / nome)
    for dll in base_python.glob("vcruntime*.dll"):
        shutil.copy2(dll, STAGING / dll.name)
    copiar_arvore(base_python / "DLLs", STAGING / "DLLs")
    copiar_arvore(base_python / "Lib", STAGING / "Lib",
                  ignorar=LIB_IGNORAR)
    copiar_arvore(base_python / "tcl", STAGING / "tcl",
                  ignorar={"nmake"})
    for sobra in (STAGING / "tcl").glob("*.lib"):
        sobra.unlink()
    for sobra in (STAGING / "tcl").glob("*.sh"):
        sobra.unlink()
    licenca = base_python / "LICENSE.txt"
    if licenca.exists():
        shutil.copy2(licenca, STAGING / "LICENSE.txt")

    # Arquivos do app.
    for nome in ARQUIVOS_APP:
        origem = RAIZ / nome
        if not origem.exists():
            raise erro(f"arquivo do projeto não encontrado: {nome}")
        shutil.copy2(origem, STAGING / nome)
    for nome in PASTAS_APP:
        origem = RAIZ / nome
        if not origem.is_dir():
            raise erro(f"pasta do projeto não encontrada: {nome}")
        copiar_arvore(origem, STAGING / nome)


def instalar_dependencias() -> None:
    log("Instalando as dependências para Windows 64 bits...")
    destino = STAGING / "Lib" / "site-packages"
    destino.mkdir(parents=True, exist_ok=True)
    versao = f"{sys.version_info.major}.{sys.version_info.minor}"
    abi = f"cp{sys.version_info.major}{sys.version_info.minor}"
    comando = [
        sys.executable, "-m", "pip", "install",
        "--target", str(destino),
        "--platform", "win_amd64",
        "--python-version", versao,
        "--implementation", "cp",
        "--abi", abi,
        "--only-binary=:all:",
        "--upgrade",
        "-r", str(RAIZ / "requirements.txt"),
    ]
    resultado = subprocess.run(comando)
    if resultado.returncode != 0:
        raise erro("o pip falhou ao baixar as dependências "
                   "(verifique a internet e tente de novo).")

    # Limpeza do que não precisa ir no instalador.
    for nome in ("bin", "share"):
        shutil.rmtree(destino / nome, ignore_errors=True)
    for cache in destino.rglob("__pycache__"):
        shutil.rmtree(cache, ignore_errors=True)


def _makensis_instalado() -> Path | None:
    achado = shutil.which("makensis")
    if achado:
        return Path(achado)
    for pasta in (os.environ.get("ProgramFiles(x86)"),
                  os.environ.get("ProgramFiles")):
        if pasta:
            candidato = Path(pasta) / "NSIS" / "makensis.exe"
            if candidato.exists():
                return candidato
    return None


def _baixar_arquivo(url: str, destino: Path) -> bool:
    """Baixa uma URL tentando curl.exe, PowerShell e urllib.

    O SourceForge bloqueia o urllib do Python com HTTP 403, mas
    aceita o curl.exe que já vem no Windows.
    """
    tentativas: list[list[str]] = []
    curl = shutil.which("curl.exe") or shutil.which("curl")
    if curl:
        tentativas.append(
            [curl, "-L", "--fail", "--silent", "--show-error",
             "-o", str(destino), url]
        )
    powershell = shutil.which("powershell.exe") or shutil.which("powershell")
    if powershell:
        tentativas.append([
            powershell, "-NoProfile", "-Command",
            "$ProgressPreference='SilentlyContinue'; "
            f"Invoke-WebRequest -Uri '{url}' -OutFile '{destino}'",
        ])
    for comando in tentativas:
        destino.unlink(missing_ok=True)
        resultado = subprocess.run(comando, capture_output=True, text=True)
        if resultado.returncode == 0 and _zip_valido(destino):
            return True
    try:
        requisicao = urllib.request.Request(
            url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0 Safari/537.36"
                ),
                "Accept": "*/*",
            },
        )
        with urllib.request.urlopen(requisicao, timeout=120) as resposta, \
                open(destino, "wb") as arquivo:
            shutil.copyfileobj(resposta, arquivo)
    except Exception:
        return False
    return _zip_valido(destino)


def _zip_valido(caminho: Path) -> bool:
    return (
        caminho.is_file()
        and caminho.stat().st_size > 1_000_000
        and zipfile.is_zipfile(caminho)
    )


def _instalar_nsis_via_winget() -> Path | None:
    winget = shutil.which("winget.exe") or shutil.which("winget")
    if not winget:
        return None
    log("Tentando instalar o NSIS pelo winget...")
    subprocess.run([
        winget, "install", "--id", "NSIS.NSIS", "-e", "--silent",
        "--accept-package-agreements", "--accept-source-agreements",
    ])
    return _makensis_instalado()


def localizar_makensis() -> Path:
    """Acha o makensis instalado ou baixa o NSIS portátil oficial."""
    instalado = _makensis_instalado()
    if instalado:
        return instalado

    destino = BUILD / "nsis"
    makensis = destino / f"nsis-{NSIS_VERSAO}" / "makensis.exe"
    if makensis.exists():
        return makensis

    log(f"NSIS não encontrado; baixando o NSIS {NSIS_VERSAO} portátil...")
    destino.mkdir(parents=True, exist_ok=True)
    zip_path = destino / f"nsis-{NSIS_VERSAO}.zip"
    baixou = any(_baixar_arquivo(url, zip_path) for url in NSIS_URLS)
    if not baixou:
        via_winget = _instalar_nsis_via_winget()
        if via_winget:
            return via_winget
        raise erro(
            "não consegui baixar o NSIS (o SourceForge bloqueou o "
            "download). Instale manualmente de "
            "https://nsis.sourceforge.io/download ou rode "
            "'winget install NSIS.NSIS' e tente de novo."
        )
    with zipfile.ZipFile(zip_path) as pacote:
        pacote.extractall(destino)
    zip_path.unlink(missing_ok=True)
    if not makensis.exists():
        raise erro("o NSIS baixado não contém o makensis.exe esperado.")
    return makensis


def compilar(makensis: Path) -> None:
    log("Compilando o instalador com o NSIS (pode levar um minuto)...")
    resultado = subprocess.run(
        [str(makensis), "-V3", str(RAIZ / "installer.nsi")],
        cwd=RAIZ,
    )
    if resultado.returncode != 0 or not SAIDA.exists():
        raise erro("a compilação do instalador falhou (veja o log acima).")


def main() -> int:
    base_python = verificar_ambiente()
    montar_staging(base_python)
    instalar_dependencias()
    makensis = localizar_makensis()
    compilar(makensis)
    tamanho_mb = SAIDA.stat().st_size / (1024 * 1024)
    log(f"Pronto: {SAIDA} ({tamanho_mb:.1f} MB)")
    log("É só executar esse arquivo para instalar o app.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
