"""Conversão e reparo de arquivos de mídia com ffmpeg."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import threading
import uuid
from pathlib import Path

from .ambiente import Ambiente

try:
    import yt_dlp
    from yt_dlp.utils import DownloadCancelled, DownloadError
except ImportError:  # dependência ainda não instalada
    yt_dlp = None
    DownloadCancelled = DownloadError = Exception


class ConversorMidia:
    """
    Conversão e reparo explícitos com ffmpeg: extrai o áudio para
    MP3/M4A/OPUS, garante MP4 de verdade (remux H.264+AAC ou
    reencode) e converte/corrige os MP4 que já estão na pasta.
    O arquivo final só substitui o original depois de conferido.
    """

    def __init__(self, on_progress=None, on_log=None, cancelado=None):
        self.on_progress = on_progress or (lambda pct, texto: None)
        self.on_log = on_log or (lambda msg: None)
        self._cancelado = cancelado if cancelado is not None else threading.Event()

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
        sem_janela = Ambiente.opcoes_sem_janela()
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

        sem_janela = Ambiente.opcoes_sem_janela()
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

            leitor = threading.Thread(
                target=self._acompanhar_progresso_ffmpeg,
                args=(processo, duracao, formato, origem),
                daemon=True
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

        try:
            self._mover_temporario(temporario, destino_final)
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
                self._mover_temporario(temporario, destino_final)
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

    def converter_arquivos(
        self, arquivos: list[Path], formato: str, qualidade: str
    ) -> list[Path]:
        """Converte todos os arquivos baixados e devolve os finais."""
        if formato == "original":
            return arquivos
        ffmpeg = Ambiente.localizar_ffmpeg()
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
        self.converter_arquivos(arquivos, formato, qualidade)
        return destino

    def _acompanhar_progresso_ffmpeg(
        self, processo, duracao, formato: str, origem: Path
    ) -> None:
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



    @staticmethod
    def _mover_temporario(temporario: Path, destino: Path) -> None:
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
