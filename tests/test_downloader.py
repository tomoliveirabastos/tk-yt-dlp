import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from youtube_downloader import downloader as modulo
from youtube_downloader.ambiente import Ambiente
from youtube_downloader.downloader import Downloader


class CanceladoFake(Exception):
    pass


def yt_dlp_fake(comportamentos, registro):
    """Cria um yt_dlp falso.

    comportamentos: lista por tentativa de download:
      ("ok", nome_arquivo)  -> chama o hook de progresso e retorna 0
      ("erro", mensagem)    -> levanta Exception(mensagem)
      ("log", mensagem)     -> registra erro no logger e retorna 1
    registro: lista que recebe as opções de cada tentativa.
    """
    fila = list(comportamentos)

    class YoutubeDLFake:
        def __init__(self, opcoes):
            self.opcoes = opcoes
            registro.append(opcoes)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def download(self, urls):
            acao, valor = fila.pop(0)
            if acao == "erro":
                raise Exception(valor)
            if acao == "log":
                self.opcoes["logger"].error(valor)
                return 1
            for hook in self.opcoes["progress_hooks"]:
                hook(
                    {
                        "status": "finished",
                        "filename": valor,
                        "info_dict": {"title": "Teste"},
                    }
                )
            return 0

    return types.SimpleNamespace(YoutubeDL=YoutubeDLFake)


class BaseDownloader(unittest.TestCase):
    def setUp(self):
        self.logs = []
        self.progressos = []
        self.downloader = Downloader(
            on_progress=lambda pct, texto: self.progressos.append((pct, texto)),
            on_log=self.logs.append,
        )
        self._tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self._tmp.name)
        # Sem depender de ffmpeg/runtimes reais nas opções.
        patchers = [
            mock.patch.object(
                Ambiente, "localizar_ffmpeg", return_value="/usr/bin/ffmpeg"
            ),
            mock.patch.object(Ambiente, "detectar_js_runtimes", return_value={}),
            mock.patch.object(modulo, "DownloadCancelled", CanceladoFake),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self):
        self._tmp.cleanup()

    def baixar_com(self, comportamentos, formato="mp3", playlist=False):
        registro = []
        fake = yt_dlp_fake(comportamentos, registro)
        arquivo = str(self.pasta / "musica.mp4")
        comportamentos = [
            (acao, arquivo if valor == "ARQUIVO" else valor)
            for acao, valor in comportamentos
        ]
        fake = yt_dlp_fake(comportamentos, registro)
        with mock.patch.object(modulo, "yt_dlp", fake), mock.patch.object(
            self.downloader._conversor, "converter_arquivos", return_value=[]
        ) as converter:
            destino = self.downloader.baixar(
                "https://www.youtube.com/watch?v=abc",
                self.pasta,
                formato,
                "320",
                playlist,
            )
        return destino, registro, converter


class TestErroDeBloqueio(unittest.TestCase):
    def test_detecta_marcadores(self):
        mensagens = [
            "ERROR: Sign in to confirm you're not a bot",
            "HTTP Error 403: Forbidden",
            "PO Token required",
            "Requested format is not available",
            "Could not copy Chrome cookie database",
        ]
        for msg in mensagens:
            with self.subTest(msg=msg):
                self.assertTrue(Downloader._erro_de_bloqueio(msg))

    def test_erro_comum_nao_e_bloqueio(self):
        for msg in ["Video unavailable", "Private video", "network timeout"]:
            with self.subTest(msg=msg):
                self.assertFalse(Downloader._erro_de_bloqueio(msg))


class TestOpcoes(BaseDownloader):
    def opcoes(self, formato, playlist=False, clientes=None):
        return self.downloader._opcoes(
            self.pasta, formato, "320", playlist, clientes
        )

    def test_seletor_audio(self):
        self.assertEqual(
            self.opcoes("mp3")["format"],
            "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio/best",
        )
        self.assertEqual(
            self.opcoes("opus")["format"],
            "bestaudio[ext=webm]/bestaudio[ext=m4a]/bestaudio/best",
        )

    def test_seletor_mp4_e_merge(self):
        opcoes = self.opcoes("mp4")
        self.assertIn("bestvideo[ext=mp4]+bestaudio[ext=m4a]", opcoes["format"])
        self.assertEqual(opcoes["merge_output_format"], "mp4")

    def test_audio_sem_merge(self):
        self.assertNotIn("merge_output_format", self.opcoes("mp3"))

    def test_sem_cookies_e_fixup_never(self):
        for formato in ["mp3", "m4a", "opus", "mp4", "original"]:
            with self.subTest(formato=formato):
                opcoes = self.opcoes(formato)
                self.assertNotIn("cookiesfrombrowser", opcoes)
                self.assertNotIn("cookiefile", opcoes)
                self.assertEqual(opcoes["fixup"], "never")

    def test_playlist(self):
        opcoes = self.opcoes("mp3", playlist=True)
        self.assertFalse(opcoes["noplaylist"])
        self.assertTrue(opcoes["ignoreerrors"])
        self.assertIn("playlist_title", opcoes["outtmpl"])

    def test_sem_playlist(self):
        opcoes = self.opcoes("mp3", playlist=False)
        self.assertTrue(opcoes["noplaylist"])
        self.assertFalse(opcoes["ignoreerrors"])

    def test_clientes_alternativos(self):
        opcoes = self.opcoes("mp3", clientes=["android_vr"])
        self.assertEqual(
            opcoes["extractor_args"],
            {"youtube": {"player_client": ["android_vr"]}},
        )
        self.assertNotIn("extractor_args", self.opcoes("mp3"))

    def test_sem_ffmpeg_audio_erro_original_ok(self):
        with mock.patch.object(Ambiente, "localizar_ffmpeg", return_value=None):
            with self.assertRaises(RuntimeError):
                self.opcoes("mp3")
            self.assertNotIn("ffmpeg_location", self.opcoes("original"))


class TestBaixar(BaseDownloader):
    def test_sucesso_converte(self):
        destino, registro, converter = self.baixar_com([("ok", "ARQUIVO")])
        self.assertEqual(destino, self.pasta)
        self.assertEqual(len(registro), 1)
        arquivos = converter.call_args.args[0]
        self.assertEqual([p.name for p in arquivos], ["musica.mp4"])

    def test_url_invalida(self):
        with mock.patch.object(modulo, "yt_dlp", mock.Mock()):
            with self.assertRaises(ValueError):
                self.downloader.baixar("https://vimeo.com/1", self.pasta)

    def test_sem_yt_dlp_erro(self):
        with mock.patch.object(modulo, "yt_dlp", None):
            with self.assertRaises(RuntimeError):
                self.downloader.baixar(
                    "https://youtu.be/abc", self.pasta
                )

    def test_bloqueio_repete_com_outro_cliente(self):
        destino, registro, converter = self.baixar_com(
            [
                ("erro", "Sign in to confirm you're not a bot"),
                ("ok", "ARQUIVO"),
            ]
        )
        self.assertEqual(destino, self.pasta)
        self.assertEqual(len(registro), 2)
        self.assertNotIn("extractor_args", registro[0])
        self.assertEqual(
            registro[1]["extractor_args"],
            {"youtube": {"player_client": ["android_vr"]}},
        )
        converter.assert_called_once()

    def test_erro_sem_bloqueio_nao_repete(self):
        registro = []
        fake = yt_dlp_fake([("erro", "Video unavailable")], registro)
        with mock.patch.object(modulo, "yt_dlp", fake):
            with self.assertRaises(Exception) as ctx:
                self.downloader.baixar(
                    "https://www.youtube.com/watch?v=abc", self.pasta
                )
        self.assertIn("Video unavailable", str(ctx.exception))
        self.assertEqual(len(registro), 1)

    def test_bloqueio_em_todas_as_tentativas(self):
        registro = []
        fake = yt_dlp_fake(
            [("erro", "Sign in to confirm you're not a bot")] * 5, registro
        )
        with mock.patch.object(modulo, "yt_dlp", fake), mock.patch.object(
            self.downloader._provedor_po_token, "garantir", return_value=True
        ):
            with self.assertRaises(RuntimeError) as ctx:
                self.downloader.baixar(
                    "https://www.youtube.com/watch?v=abc", self.pasta
                )
        self.assertIn("bloqueou", str(ctx.exception))
        self.assertEqual(len(registro), 5)

    def test_playlist_bloqueio_no_log_repete(self):
        destino, registro, converter = self.baixar_com(
            [
                ("log", "Sign in to confirm you're not a bot"),
                ("ok", "ARQUIVO"),
            ],
            playlist=True,
        )
        self.assertEqual(destino, self.pasta)
        self.assertEqual(len(registro), 2)


class TestCancelar(BaseDownloader):
    def test_cancelar_marca_evento_e_hook_levanta(self):
        self.downloader.cancelar()
        with self.assertRaises(CanceladoFake):
            self.downloader._hook_progresso({"status": "downloading"})

    def test_hook_progresso_baixando(self):
        self.downloader._hook_progresso(
            {
                "status": "downloading",
                "downloaded_bytes": 50,
                "total_bytes": 100,
                "info_dict": {"title": "Musica"},
            }
        )
        self.assertEqual(self.progressos[-1][0], 50.0)
        self.assertIn("Musica", self.progressos[-1][1])


if __name__ == "__main__":
    unittest.main()
