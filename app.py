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
import os
import platform
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import uuid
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
    "MP4 (vídeo)": "mp4",
    "Original": "original",
}
QUALIDADES = ["320", "256", "192", "128"]
HOSTS_PERMITIDOS = ("youtube.com", "youtu.be", "youtube-nocookie.com")

# --------------------------------------------------------------------------- #
# Doação via Pix (popup exibido toda vez que o app abre)
# Preencha PIX_CHAVE com a chave que recebe as doações (e-mail, telefone,
# CPF/CNPJ ou aleatória) e o QR Code é gerado automaticamente.
# Alternativa: coloque uma imagem "qrcode-doacao.png" ao lado do app.py
# com o QR Code pronto; ela é usada quando PIX_CHAVE estiver vazia.
# --------------------------------------------------------------------------- #
PIX_CHAVE = ""
PIX_NOME = "WASHINGTON OLIVEIRA"  # nome do recebedor (máx. 25 caracteres)
PIX_CIDADE = "SAO PAULO"          # cidade do recebedor (máx. 15 caracteres)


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


def _campo_pix(id_campo: str, valor: str) -> str:
    return f"{id_campo}{len(valor):02d}{valor}"


def _crc16_pix(texto: str) -> str:
    crc = 0xFFFF
    for caractere in texto:
        crc ^= ord(caractere) << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return f"{crc:04X}"


def payload_pix(chave: str) -> str:
    """Monta o código Pix copia e cola (BR Code) para doação de qualquer valor."""
    conta = _campo_pix("00", "br.gov.bcb.pix") + _campo_pix("01", chave)
    payload = (
        _campo_pix("00", "01")
        + _campo_pix("26", conta)
        + _campo_pix("52", "0000")
        + _campo_pix("53", "986")
        + _campo_pix("58", "BR")
        + _campo_pix("59", PIX_NOME[:25])
        + _campo_pix("60", PIX_CIDADE[:15])
        + _campo_pix("62", _campo_pix("05", "***"))
        + "6304"
    )
    return payload + _crc16_pix(payload)


class Logger:
    """Redireciona as mensagens do yt-dlp para a interface/terminal."""

    def __init__(self, callback):
        self.callback = callback

    @staticmethod
    def _limpar(msg: str) -> str:
        # Remove códigos de cor ANSI que poluem o registro da interface.
        return re.sub(r"\x1b\[[0-9;]*m", "", str(msg))

    def debug(self, msg):
        if msg.startswith("[debug]"):
            return
        self.callback(self._limpar(msg))

    def info(self, msg):
        self.callback(self._limpar(msg))

    def warning(self, msg):
        self.callback(f"Aviso: {self._limpar(msg)}")

    def error(self, msg):
        self.callback(f"Erro: {self._limpar(msg)}")


class Downloader:
    """Baixa o áudio de um vídeo ou playlist do YouTube."""

    def __init__(self, on_progress=None, on_log=None):
        self.on_progress = on_progress or (lambda pct, texto: None)
        self.on_log = on_log or (lambda msg: None)
        self._cancelado = threading.Event()
        self._arquivos_baixados: list[Path] = []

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
            nome_arquivo = dados.get("filename")
            if nome_arquivo:
                caminho = Path(nome_arquivo)
                if caminho not in self._arquivos_baixados:
                    self._arquivos_baixados.append(caminho)
            self.on_progress(100, f"Download concluído, convertendo: {titulo}")

    def _hook_pos_processamento(self, dados: dict) -> None:
        if dados.get("status") == "started":
            self.on_progress(100, "Convertendo o áudio...")

    # -- opções -------------------------------------------------------------- #
    def _opcoes(
        self, destino: Path, formato: str, qualidade: str, playlist: bool,
        clientes: list[str] | None = None,
    ) -> dict:
        # Para áudio, prefere sempre uma faixa só de áudio. O "best"
        # final é apenas um último recurso para clientes que só
        # entregam o vídeo MP4 combinado; nesse caso a conversão
        # explícita abaixo extrai o áudio e apaga o MP4.
        # Para MP4 (vídeo), pede a melhor faixa de vídeo MP4 junto com
        # a melhor faixa de áudio M4A (o yt-dlp junta as duas com o
        # ffmpeg), com alternativas para clientes que só entregam o
        # vídeo combinado ou outros contêineres.
        seletor = {
            "mp3": "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio/best",
            "m4a": "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio/best",
            "opus": "bestaudio[ext=webm]/bestaudio[ext=m4a]/bestaudio/best",
            "mp4": (
                "bestvideo[ext=mp4]+bestaudio[ext=m4a]"
                "/best[ext=mp4]/bestvideo+bestaudio/best"
            ),
            "original": "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio/best",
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
            "overwrites": True,
            # Sem os "fixups" automáticos do yt-dlp (FixupM3u8 etc.):
            # eles exigem ffprobe e tentam reescrever o MP4 num arquivo
            # ".temp.mp4", o que falhava com "Permission denied" e
            # impedia a conversão. Como o app reencoda o áudio com o
            # ffmpeg logo depois, corrigir o contêiner antes é inútil.
            "fixup": "never",
            "no_color": True,
            "retries": 3,
            "fragment_retries": 3,
            "concurrent_fragment_downloads": 4,
            "quiet": True,
            "no_warnings": True,
            "logger": Logger(self.on_log),
            "progress_hooks": [self._hook_progresso],
            "postprocessor_hooks": [self._hook_pos_processamento],
        }

        if formato == "mp4":
            # Ao juntar vídeo+áudio separados, o arquivo final é MP4.
            opcoes["merge_output_format"] = "mp4"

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
                    "para MP3/M4A/OPUS e para juntar vídeo+áudio em MP4. "
                    "Instale as dependências com "
                    "'pip install -r requirements.txt' ou escolha o formato "
                    "'Original'."
                )
            opcoes["ffmpeg_location"] = ffmpeg
            # A conversão de áudio NÃO é delegada aos postprocessors do
            # yt-dlp: quando ela falhava, o arquivo baixado (MP4) ficava
            # na pasta como se fosse o resultado. Em vez disso,
            # _converter_arquivos roda o ffmpeg diretamente depois do
            # download, confere se o arquivo final existe e só então
            # apaga o original. Para MP4 (vídeo), se o arquivo vier em
            # outro contêiner, ele também é convertido para MP4 ali.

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

    # -- conversão ----------------------------------------------------------- #
    def _apagar_se_possivel(self, caminho: Path) -> None:
        """Apaga um arquivo sem derrubar a conversão se ele estiver em uso."""
        try:
            caminho.unlink(missing_ok=True)
        except OSError:
            self.on_log(
                f"Aviso: não consegui apagar '{caminho.name}' agora "
                "(pode estar aberto em outro programa). "
                "Você pode apagá-lo manualmente depois."
            )

    @staticmethod
    def _info_midia(origem: Path, ffmpeg: str) -> dict:
        """Lê duração, contêiner e codecs com o ffmpeg (sem ffprobe)."""
        sem_janela = (
            {"creationflags": subprocess.CREATE_NO_WINDOW}
            if platform.system() == "Windows"
            else {}
        )
        info: dict = {
            "duracao": None, "conteiner": None,
            "video": None, "audio": None,
        }
        try:
            resultado = subprocess.run(
                [ffmpeg, "-hide_banner", "-i", str(origem)],
                capture_output=True, text=True, errors="replace",
                timeout=15, **sem_janela,
            )
        except Exception:
            return info
        texto = resultado.stderr or ""
        encontrado = re.search(
            r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", texto
        )
        if encontrado:
            horas, minutos, segundos = encontrado.groups()
            info["duracao"] = (
                int(horas) * 3600 + int(minutos) * 60 + float(segundos)
            )
        conteiner = re.search(r"Input #0,\s*([^,]+),", texto)
        if conteiner:
            info["conteiner"] = conteiner.group(1).strip()
        video = re.search(r"Stream #\d+:\d+.*?: Video:\s*([A-Za-z0-9_]+)", texto)
        if video:
            info["video"] = video.group(1).lower()
        audio = re.search(r"Stream #\d+:\d+.*?: Audio:\s*([A-Za-z0-9_]+)", texto)
        if audio:
            info["audio"] = audio.group(1).lower()
        return info

    @classmethod
    def _duracao_segundos(cls, origem: Path, ffmpeg: str) -> float | None:
        return cls._info_midia(origem, ffmpeg)["duracao"]

    def _converter_um(
        self, origem: Path, formato: str, qualidade: str, ffmpeg: str
    ) -> Path:
        """Converte um arquivo baixado para o formato escolhido."""
        destino_final = origem.with_suffix(f".{formato}")
        if origem.suffix.lower() == f".{formato}" and formato != "mp4":
            self.on_log(f"Já está em {formato.upper()}: {origem.name}")
            return origem
        # Para MP4, mesmo um arquivo ".mp4" passa pelo ffmpeg: o
        # YouTube às vezes entrega MPEG-TS disfarçado de MP4 (HLS),
        # que o Media Player não abre. O remux abaixo coloca o mesmo
        # vídeo/áudio num contêiner MP4 de verdade.

        codificadores_audio = {
            "mp3": "libmp3lame",
            "m4a": "aac",
            "opus": "libopus",
            "mp4": "aac",
        }
        # Nome temporário único e SEM extensão de mídia (.part): assim
        # ele não colide com resíduos anteriores e o Windows/Media
        # Player não tenta abri-lo como se já fosse o MP3 final enquanto
        # a conversão ainda está acontecendo. O formato de saída é
        # informado explicitamente ao ffmpeg com "-f".
        temporario = origem.with_name(
            f".{destino_final.stem}.convertendo-{uuid.uuid4().hex[:8]}.part"
        )
        formatos_ffmpeg = {
            "mp3": "mp3", "m4a": "ipod", "opus": "opus", "mp4": "mp4",
        }

        comando = [
            ffmpeg,
            "-hide_banner",
            "-loglevel", "error",
            "-nostats",
            "-progress", "pipe:1",
            "-nostdin",
            "-y",
            "-i", str(origem),
        ]
        info_midia = (
            self._info_midia(origem, ffmpeg) if formato == "mp4" else None
        )
        if formato == "mp4":
            # Vídeo completo, sempre num contêiner MP4 de verdade.
            # Se já for H.264 + AAC (o caso do MPEG-TS disfarçado de
            # MP4), só remuxa copiando as faixas: rápido e sem perda.
            # Se for outro codec (VP9/AV1/Opus), reencoda para
            # H.264 + AAC, que qualquer player do Windows abre.
            copiar = (
                info_midia["video"] == "h264"
                and info_midia["audio"] in ("aac", None)
            )
            comando += [
                "-map", "0:v:0",
                "-map", "0:a:0?",
                "-map_metadata", "0",
                "-map_chapters", "0",
            ]
            if copiar:
                comando += ["-codec", "copy"]
                if info_midia["audio"] == "aac":
                    comando += ["-bsf:a", "aac_adtstoasc"]
            else:
                comando += [
                    "-codec:v", "libx264",
                    "-preset", "medium",
                    "-crf", "18",
                    "-codec:a", "aac",
                    "-b:a", "192k",
                ]
            comando += ["-movflags", "+faststart"]
        else:
            comando += [
                "-vn",  # descarta o vídeo: só o áudio interessa
                "-map_metadata", "0",
                "-map_chapters", "0",
                "-codec:a", codificadores_audio[formato],
                "-b:a", f"{qualidade}k",
            ]
            if formato == "mp3":
                comando += ["-id3v2_version", "3"]
        comando += ["-f", formatos_ffmpeg[formato], str(temporario)]

        duracao = (
            info_midia["duracao"] if info_midia
            else self._duracao_segundos(origem, ffmpeg)
        )
        self.on_progress(
            0,
            f"Convertendo para {formato.upper()}: {origem.name} "
            "(aguarde terminar para abrir o arquivo)",
        )
        self.on_log(
            f"Convertendo para {formato.upper()}: {origem.name} "
            "(aguarde o 'Salvo em' antes de abrir o arquivo)"
        )

        sem_janela = (
            {"creationflags": subprocess.CREATE_NO_WINDOW}
            if platform.system() == "Windows"
            else {}
        )
        # O stderr vai para um arquivo temporário para não travar o
        # ffmpeg num pipe cheio enquanto esperamos (e vigiamos o botão
        # Cancelar) em conversões longas.
        with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as registro:
            processo = subprocess.Popen(
                comando,
                stdout=subprocess.PIPE,
                stderr=registro,
                text=True,
                errors="replace",
                **sem_janela,
            )

            def acompanhar_progresso() -> None:
                # Lê o "-progress pipe:1" do ffmpeg e atualiza a barra.
                ultimo_pct = -1
                assert processo.stdout is not None
                for linha in processo.stdout:
                    if not linha.startswith("out_time_ms="):
                        continue
                    try:
                        decorrido = int(linha.split("=", 1)[1]) / 1_000_000
                    except ValueError:
                        continue
                    if duracao:
                        pct = min(99, decorrido / duracao * 100)
                        if int(pct) != ultimo_pct:
                            ultimo_pct = int(pct)
                            self.on_progress(
                                pct,
                                f"Convertendo para {formato.upper()}: "
                                f"{origem.name} ({pct:.0f}%) — "
                                "aguarde terminar para abrir o arquivo",
                            )

            leitor = threading.Thread(
                target=acompanhar_progresso, daemon=True
            )
            leitor.start()
            while processo.poll() is None:
                if self._cancelado.is_set():
                    processo.terminate()
                    try:
                        processo.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        processo.kill()
                        processo.wait()
                    self._apagar_se_possivel(temporario)
                    raise DownloadCancelled("Conversão cancelada pelo usuário.")
                threading.Event().wait(0.2)
            leitor.join(timeout=5)
            registro.seek(0)
            detalhes = registro.read().strip()

        if (
            processo.returncode != 0
            or not temporario.is_file()
            or temporario.stat().st_size == 0
        ):
            self._apagar_se_possivel(temporario)
            ultima_linha = detalhes.splitlines()[-1] if detalhes else ""
            raise RuntimeError(
                f"Não consegui converter '{origem.name}' para "
                f"{formato.upper()}. O arquivo original foi mantido em "
                f"'{origem.parent}' para você não perder o download."
                + (f" Detalhe do ffmpeg: {ultima_linha}" if ultima_linha else "")
            )

        def mover(destino: Path) -> None:
            # Tenta algumas vezes: um player/antivírus pode segurar o
            # arquivo por alguns segundos no Windows.
            for tentativa in range(10):
                try:
                    os.replace(temporario, destino)
                    return
                except PermissionError:
                    if tentativa == 9:
                        raise
                    threading.Event().wait(1)

        try:
            mover(destino_final)
        except PermissionError:
            # O arquivo final já existe e está aberto em outro programa:
            # salva com um nome alternativo em vez de perder a conversão.
            for numero in range(1, 100):
                alternativo = origem.with_name(
                    f"{destino_final.stem} (convertido"
                    f"{'' if numero == 1 else f' {numero}'})"
                    f"{destino_final.suffix}"
                )
                if not alternativo.exists():
                    destino_final = alternativo
                    break
            try:
                mover(destino_final)
            except PermissionError as exc:
                raise RuntimeError(
                    "A conversão terminou, mas não consegui renomear o "
                    f"arquivo temporário '{temporario.name}' porque ele "
                    "está aberto em outro programa (feche o Media Player "
                    "e tente de novo). O arquivo original foi mantido."
                ) from exc
            self.on_log(
                "Aviso: o arquivo de destino estava em uso, então salvei "
                f"como '{destino_final.name}'."
            )
        self.on_progress(
            100, f"Convertido para {formato.upper()}: {destino_final.name}"
        )
        # Só apaga a origem se ela for um arquivo diferente do final
        # (no remux de MP4 para MP4, origem e destino são o mesmo).
        if origem != destino_final:
            self._apagar_se_possivel(origem)
        # Limpa o resíduo ".temp.mp4" que a conversão antiga deixava.
        residuo = origem.with_name(f"{origem.stem}.temp{origem.suffix}")
        self._apagar_se_possivel(residuo)
        self.on_log(f"Salvo em {formato.upper()}: {destino_final.name}")
        return destino_final

    def _converter_arquivos(
        self, arquivos: list[Path], formato: str, qualidade: str
    ) -> list[Path]:
        """Converte todos os arquivos baixados e devolve os finais."""
        if formato == "original":
            return arquivos
        ffmpeg = localizar_ffmpeg()
        if not ffmpeg:
            raise RuntimeError(
                "ffmpeg não encontrado, e ele é necessário para converter "
                "para MP3/M4A/OPUS/MP4. Instale as dependências com "
                "'pip install -r requirements.txt'."
            )
        convertidos = []
        for arquivo in arquivos:
            if self._cancelado.is_set():
                raise DownloadCancelled("Conversão cancelada pelo usuário.")
            if arquivo.is_file():
                convertidos.append(
                    self._converter_um(arquivo, formato, qualidade, ffmpeg)
                )
        return convertidos

    def converter_existentes(
        self,
        destino: str | Path,
        formato: str = "mp3",
        qualidade: str = "320",
    ) -> Path:
        """
        Converte os MP4 que já estão na pasta para o formato escolhido:
        MP3/M4A/OPUS extrai o áudio; MP4 (vídeo) corrige o contêiner
        dos MP4 existentes (ex.: MPEG-TS disfarçado) para eles tocarem
        no Media Player. O original só é apagado/substituído depois
        que a conversão dá certo.
        """
        if formato == "original":
            raise ValueError(
                "Escolha MP3, M4A, OPUS ou MP4 (vídeo) para converter "
                "os MP4 existentes."
            )
        destino = Path(destino).expanduser()
        destino.mkdir(parents=True, exist_ok=True)
        self._cancelado.clear()

        arquivos = sorted(
            caminho
            for caminho in destino.rglob("*")
            if caminho.is_file()
            and caminho.suffix.lower() in (".mp4", ".m4v")
            and ".temp." not in caminho.name.lower()
            and ".convertendo." not in caminho.name.lower()
        )
        if not arquivos:
            self.on_log(f"Nenhum MP4 encontrado em: {destino}")
            return destino

        if formato == "mp4":
            self.on_log(
                f"Corrigindo {len(arquivos)} MP4(s) para tocar no "
                f"Media Player em: {destino}"
            )
        else:
            self.on_log(
                f"Convertendo {len(arquivos)} MP4(s) "
                f"para {formato.upper()} em: {destino}"
            )
        self._converter_arquivos(arquivos, formato, qualidade)
        return destino

    def baixar(
        self,
        url: str,
        destino: str | Path,
        formato: str = "mp3",
        qualidade: str = "320",
        playlist: bool = False,
    ) -> Path:
        """
        Baixa sempre SEM login: tenta o cliente padrão e, se o YouTube
        bloquear pedindo login, repete com clientes alternativos que
        não exigem PO Token (android_vr, web_embedded, tv_downgraded)
        e por fim com o gerador local de PO Token. Não usa o navegador
        nem a conta do usuário em nenhum momento.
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
        self._arquivos_baixados = []

        # Cada tentativa: (descrição, clientes, usar PO Token)
        tentativas = [
            ("cliente padrão", None, False),
            ("cliente android_vr", ["android_vr"], False),
            ("cliente web_embedded", ["web_embedded"], False),
            ("cliente tv_downgraded", ["tv_downgraded"], False),
            ("PO Token local", None, True),
        ]

        ultimo_erro: Exception | None = None
        for indice, (descricao, clientes, usar_pot) in enumerate(tentativas):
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
                destino, formato, qualidade, playlist, clientes
            )
            opcoes["logger"] = Logger(registrar)
            try:
                with yt_dlp.YoutubeDL(opcoes) as ydl:
                    codigo = ydl.download([url.strip()])
            except DownloadCancelled:
                raise
            except Exception as exc:
                arquivos_baixados = list(
                    dict.fromkeys(self._arquivos_baixados)
                )
                if arquivos_baixados and formato != "original":
                    # O download terminou, mas algum pós-processamento do
                    # yt-dlp falhou depois (ex.: "Postprocessing:
                    # Permission denied" no FixupM3u8). O arquivo já está
                    # na pasta, então convertemos ele mesmo assim em vez
                    # de descartar o download inteiro.
                    self.on_log(
                        "Aviso: o pós-processamento do yt-dlp falhou "
                        f"({Logger._limpar(str(exc))}), mas o arquivo foi "
                        "baixado. Convertendo mesmo assim..."
                    )
                    self._converter_arquivos(
                        arquivos_baixados, formato, qualidade
                    )
                    return destino
                if not self._erro_de_bloqueio(str(exc)):
                    raise
                ultimo_erro = exc
                codigo = 1
                bloqueio.append(str(exc))

            arquivos = list(dict.fromkeys(self._arquivos_baixados))
            # Numa playlist bloqueada no meio, vale repetir com outro
            # cliente antes de converter, para tentar pegar o restante.
            repetir_playlist = (
                playlist and bloqueio and indice + 1 < len(tentativas)
            )
            if arquivos and not repetir_playlist:
                # Conversão explícita e conferida: se o YouTube entregou
                # MP4, ele vira MP3/M4A/OPUS aqui e o MP4 é apagado.
                # Se a conversão falhar, o erro sobe para a interface
                # em vez de o MP4 ser apresentado como resultado.
                self._converter_arquivos(arquivos, formato, qualidade)
                if codigo:
                    self.on_log(
                        "Aviso: alguns itens não puderam ser baixados "
                        "(veja as mensagens acima)."
                    )
                return destino

            if not bloqueio:
                if codigo:
                    self.on_log(
                        "Aviso: alguns itens não puderam ser baixados "
                        "(veja as mensagens acima)."
                    )
                elif formato != "original" and not arquivos:
                    raise RuntimeError(
                        "O download terminou sem gerar nenhum arquivo "
                        "para converter. Tente de novo em alguns minutos."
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
            "temporário."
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
    icone = Path(__file__).resolve().parent / "icon.ico"
    if icone.is_file():
        try:
            janela.iconbitmap(str(icone))
        except tk.TclError:
            pass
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
        text="Cole o link e baixe o áudio em MP3, M4A ou OPUS — ou o vídeo completo em MP4.",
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
        # A qualidade em kbps só vale para o áudio. No MP4 (vídeo) o
        # app baixa a melhor qualidade de vídeo disponível, e no
        # Original salva como o YouTube entrega.
        sem_qualidade = FORMATOS[var_formato.get()] in ("original", "mp4")
        for btn in botoes_qualidade:
            btn.configure(state="disabled" if sem_qualidade else "normal")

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

    # ---- Botões de ação ---------------------------------------------------- #
    botoes = tk.Frame(raiz, bg=FUNDO)
    botoes.pack(fill="x", pady=(16, 0))

    btn_baixar = botao(botoes, "⬇  Baixar", None, primario=True)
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

    btn_converter = botao(botoes, "Converter MP4s", None)
    btn_converter.configure(pady=10)
    btn_converter.pack(side="left", padx=(10, 0))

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

    var_status = tk.StringVar(value="Cole o link e clique em 'Baixar'.")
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
        btn_converter.configure(state="disabled" if baixando else "normal")

    def trabalho(url, pasta, formato, qualidade, playlist):
        try:
            destino = downloader.baixar(
                url, pasta, formato, qualidade, playlist
            )
            eventos.put(("sucesso", str(destino)))
        except DownloadCancelled:
            eventos.put(("cancelado", None))
        except Exception as exc:  # mostra o erro sem derrubar a interface
            eventos.put(("erro", str(exc)))

    def trabalho_conversao(pasta, formato, qualidade):
        try:
            destino = downloader.converter_existentes(pasta, formato, qualidade)
            eventos.put(("sucesso", str(destino)))
        except DownloadCancelled:
            eventos.put(("cancelado", None))
        except Exception as exc:  # mostra o erro sem derrubar a interface
            eventos.put(("erro", str(exc)))

    def iniciar_conversao():
        formato = FORMATOS[var_formato.get()]
        if formato == "original":
            messagebox.showwarning(
                "Escolha um formato",
                "Selecione MP3, M4A ou OPUS para converter os MP4 da "
                "pasta para áudio, ou MP4 (vídeo) para corrigir os MP4 "
                "da pasta e eles tocarem no Media Player.",
            )
            return
        pasta = var_pasta.get()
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
        confirmar = messagebox.askyesno(
            "Converter MP4s da pasta", texto_confirmacao
        )
        if not confirmar:
            return
        definir_botoes(True)
        barra.configure(value=0)
        var_pct.set("0%")
        lbl_status.configure(fg=TEXTO_SUAVE)
        var_status.set("Convertendo os MP4 da pasta...")
        registrar(f"Convertendo MP4s existentes em: {pasta}")
        threading.Thread(
            target=trabalho_conversao,
            args=(pasta, formato, var_qualidade.get()),
            daemon=True,
        ).start()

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
            ),
            daemon=True,
        ).start()

    btn_baixar.configure(command=iniciar_download)
    btn_converter.configure(command=iniciar_conversao)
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
                    registrar("Finalizado com sucesso.")
                elif tipo == "cancelado":
                    definir_botoes(False)
                    lbl_status.configure(fg=TEXTO_SUAVE)
                    var_status.set("Cancelado.")
                    registrar("Cancelado pelo usuário.")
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

    # ---- Popup de doação (toda vez que o app abre) ------------------------ #
    def mostrar_popup_doacao():
        popup = tk.Toplevel(janela)
        popup.title("Apoie o projeto 💛")
        popup.configure(bg=FUNDO)
        popup.resizable(False, False)
        popup.transient(janela)
        if icone.is_file():
            try:
                popup.iconbitmap(str(icone))
            except tk.TclError:
                pass

        moldura = tk.Frame(popup, bg=FUNDO, padx=28, pady=24)
        moldura.pack(fill="both", expand=True)
        tk.Label(
            moldura, text="Gostou do app? Apoie com um Pix 💛",
            bg=FUNDO, fg=TEXTO, font=(FONTE, 15, "bold"),
        ).pack()
        tk.Label(
            moldura,
            text="Este aplicativo é gratuito. Se ele te ajudou, considere\n"
                 "fazer uma doação de qualquer valor pelo Pix.",
            bg=FUNDO, fg=TEXTO_SUAVE, font=(FONTE, 10), justify="center",
        ).pack(pady=(6, 16))

        caixa_qr = tk.Frame(moldura, bg="#ffffff", padx=14, pady=14)
        caixa_qr.pack()
        codigo_copia = ""
        imagem_qr = None
        arquivo_qr = Path(__file__).resolve().parent / "qrcode-doacao.png"
        if PIX_CHAVE.strip():
            codigo_copia = payload_pix(PIX_CHAVE.strip())
            try:
                import segno

                qr = segno.make(codigo_copia, error="m")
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
                    bg="#ffffff", fg="#444444", font=(FONTE, 10),
                    padx=20, pady=40,
                ).pack()
        elif arquivo_qr.is_file():
            try:
                imagem_qr = tk.PhotoImage(file=str(arquivo_qr))
                maior = max(imagem_qr.width(), imagem_qr.height())
                if maior > 260:
                    imagem_qr = imagem_qr.subsample(-(-maior // 260))
                tk.Label(caixa_qr, image=imagem_qr, bg="#ffffff").pack()
                popup.imagem_qr = imagem_qr  # evita coleta de lixo
            except tk.TclError:
                imagem_qr = None
        if not PIX_CHAVE.strip() and imagem_qr is None:
            tk.Label(
                caixa_qr,
                text="QR Code de demonstração\n\n"
                     "Configure PIX_CHAVE no app.py ou coloque\n"
                     "uma imagem qrcode-doacao.png ao lado do app.",
                bg="#ffffff", fg="#666666", font=(FONTE, 10),
                justify="center", padx=24, pady=56,
            ).pack()

        if codigo_copia:
            tk.Label(
                moldura, text="Ou copie o código Pix:",
                bg=FUNDO, fg=TEXTO_SUAVE, font=(FONTE, 9),
            ).pack(pady=(16, 4))
            entrada = tk.Entry(
                moldura, bg=CAMPO, fg=TEXTO_SUAVE, relief="flat",
                font=(FONTE, 8), justify="center", width=52,
                highlightbackground=BORDA, highlightthickness=1,
            )
            entrada.insert(0, codigo_copia)
            entrada.configure(state="readonly")
            entrada.pack(fill="x")

            def copiar_codigo():
                popup.clipboard_clear()
                popup.clipboard_append(codigo_copia)
                btn_copiar.configure(text="Código copiado ✓")
                popup.after(2000, lambda: btn_copiar.configure(
                    text="Copiar código Pix"))

            btn_copiar = tk.Button(
                moldura, text="Copiar código Pix", command=copiar_codigo,
                bg=CAMPO, fg=TEXTO, activebackground=BORDA,
                activeforeground=TEXTO, relief="flat", cursor="hand2",
                font=(FONTE, 10, "bold"), padx=18, pady=8,
            )
            btn_copiar.pack(pady=(10, 0))

        tk.Button(
            moldura, text="Agora não, obrigado", command=popup.destroy,
            bg=ACENTO, fg="#ffffff", activebackground=ACENTO_HOVER,
            activeforeground="#ffffff", relief="flat", cursor="hand2",
            font=(FONTE, 11, "bold"), padx=22, pady=10,
        ).pack(pady=(18, 0))

        popup.update_idletasks()
        x = janela.winfo_rootx() + (janela.winfo_width() - popup.winfo_width()) // 2
        y = janela.winfo_rooty() + (janela.winfo_height() - popup.winfo_height()) // 2
        popup.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        popup.grab_set()
        popup.focus_set()

    janela.after(400, mostrar_popup_doacao)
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
        if args.convert_existing:
            destino = downloader.converter_existentes(
                args.output, args.format, args.quality
            )
        else:
            destino = downloader.baixar(
                args.url, args.output, args.format, args.quality,
                args.playlist,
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
    parser.add_argument("--quality", choices=QUALIDADES, default="320", help="Qualidade do áudio em kbps (não vale para MP4).")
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
        return baixar_pelo_terminal(args)
    return abrir_interface()


if __name__ == "__main__":
    raise SystemExit(main())
