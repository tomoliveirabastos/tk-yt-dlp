"""Download sem login do YouTube, com conversão do resultado."""

from __future__ import annotations

import threading
from pathlib import Path

from .ambiente import Ambiente
from .conversor_midia import ConversorMidia
from .provedor_po_token import ProvedorPoToken
from .registro import RegistroYtDlp

try:
    import yt_dlp
    from yt_dlp.utils import DownloadCancelled, DownloadError
except ImportError:  # dependência ainda não instalada
    yt_dlp = None
    DownloadCancelled = DownloadError = Exception


class Downloader:
    """
    Baixa o áudio/vídeo de um vídeo ou playlist do YouTube, sempre
    sem login. Compõe ConversorMidia (conversão/reparo com ffmpeg),
    ProvedorPoToken (gerador local de PO Token) e Ambiente.
    """

    def __init__(self, on_progress=None, on_log=None):
        self.on_progress = on_progress or (lambda pct, texto: None)
        self.on_log = on_log or (lambda msg: None)
        self._cancelado = threading.Event()
        self._arquivos_baixados: list[Path] = []
        self._conversor = ConversorMidia(
            on_progress=self.on_progress,
            on_log=self.on_log,
            cancelado=self._cancelado,
        )
        self._provedor_po_token = ProvedorPoToken(on_log=self.on_log)

    def cancelar(self) -> None:
        self._cancelado.set()

    def converter_existentes(
        self,
        destino: str | Path,
        formato: str = "mp3",
        qualidade: str = "320",
    ) -> Path:
        """Converte/corrige os MP4 da pasta (ver ConversorMidia)."""
        return self._conversor.converter_existentes(destino, formato, qualidade)

    def _registrar_detectando_bloqueio(self, msg: str, bloqueio: list) -> None:
        if self._erro_de_bloqueio(msg):
            bloqueio.append(msg)
        self.on_log(msg)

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
            "logger": RegistroYtDlp(self.on_log),
            "progress_hooks": [self._hook_progresso],
            "postprocessor_hooks": [self._hook_pos_processamento],
        }

        if formato == "mp4":
            # Ao juntar vídeo+áudio separados, o arquivo final é MP4.
            opcoes["merge_output_format"] = "mp4"

        runtimes = Ambiente.detectar_js_runtimes()
        if runtimes:
            opcoes["js_runtimes"] = runtimes

        if clientes:
            # Clientes alternativos do YouTube que não exigem PO Token
            # nem login (android_vr, web_embedded, tv_downgraded).
            opcoes["extractor_args"] = {
                "youtube": {"player_client": clientes}
            }

        if formato != "original":
            ffmpeg = Ambiente.localizar_ffmpeg()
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
            # ConversorMidia.converter_arquivos roda o ffmpeg depois do
            # download, confere se o arquivo final existe e só então
            # apaga o original. Para MP4 (vídeo), se o arquivo vier em
            # outro contêiner, ele também é convertido para MP4 ali.

        return opcoes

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
        if not Ambiente.validar_url(url):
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
            if usar_pot and not self._provedor_po_token.garantir():
                continue

            # Numa playlist os erros por vídeo não levantam exceção
            # (ignoreerrors), então observamos o registro em busca do
            # bloqueio para decidir se vale repetir a tentativa.
            bloqueio = []

            opcoes = self._opcoes(
                destino, formato, qualidade, playlist, clientes
            )
            opcoes["logger"] = RegistroYtDlp(
                lambda msg: self._registrar_detectando_bloqueio(msg, bloqueio)
            )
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
                        f"({RegistroYtDlp.limpar(str(exc))}), mas o arquivo foi "
                        "baixado. Convertendo mesmo assim..."
                    )
                    self._conversor.converter_arquivos(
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
                self._conversor.converter_arquivos(arquivos, formato, qualidade)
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
