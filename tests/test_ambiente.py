import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from youtube_downloader.ambiente import Ambiente


class TestValidarUrl(unittest.TestCase):
    def test_aceita_hosts_do_youtube(self):
        validas = [
            "https://youtube.com/watch?v=abc",
            "https://www.youtube.com/watch?v=abc",
            "https://m.youtube.com/watch?v=abc",
            "https://music.youtube.com/watch?v=abc",
            "https://youtu.be/abc",
            "https://www.youtube-nocookie.com/embed/abc",
            "http://www.youtube.com/watch?v=abc",
            "  https://www.youtube.com/watch?v=abc  ",
        ]
        for url in validas:
            with self.subTest(url=url):
                self.assertTrue(Ambiente.validar_url(url))

    def test_rejeita_outros_dominios(self):
        invalidas = [
            "https://vimeo.com/123",
            "https://youtube.com.evil.com/watch?v=abc",
            "https://notyoutube.com/watch?v=abc",
            "https://evil-youtube.com/watch?v=abc",
            "https://youtu.be.evil.com/abc",
        ]
        for url in invalidas:
            with self.subTest(url=url):
                self.assertFalse(Ambiente.validar_url(url))

    def test_rejeita_sem_esquema_e_texto(self):
        for url in ["www.youtube.com/watch?v=abc", "youtube.com", "oi", "", "   "]:
            with self.subTest(url=url):
                self.assertFalse(Ambiente.validar_url(url))


class TestLocalizarFfmpeg(unittest.TestCase):
    def test_prefere_imageio_ffmpeg(self):
        fake = types.SimpleNamespace(
            get_ffmpeg_exe=lambda: str(Path(__file__).resolve())
        )
        with mock.patch.dict(sys.modules, {"imageio_ffmpeg": fake}):
            self.assertEqual(
                Ambiente.localizar_ffmpeg(), str(Path(__file__).resolve())
            )

    def test_sem_imageio_usa_sistema(self):
        with mock.patch.dict(sys.modules, {"imageio_ffmpeg": None}), mock.patch(
            "youtube_downloader.ambiente.shutil.which",
            return_value="/usr/bin/ffmpeg",
        ):
            self.assertEqual(Ambiente.localizar_ffmpeg(), "/usr/bin/ffmpeg")

    def test_sem_nenhum_retorna_none(self):
        with mock.patch.dict(sys.modules, {"imageio_ffmpeg": None}), mock.patch(
            "youtube_downloader.ambiente.shutil.which", return_value=None
        ):
            self.assertIsNone(Ambiente.localizar_ffmpeg())


class TestDetectarJsRuntimes(unittest.TestCase):
    def test_detecta_os_que_existem(self):
        caminhos = {"node": "/usr/bin/node", "deno": None, "bun": "/usr/bin/bun"}
        with mock.patch(
            "youtube_downloader.ambiente.shutil.which",
            side_effect=lambda nome: caminhos[nome],
        ):
            self.assertEqual(
                Ambiente.detectar_js_runtimes(),
                {
                    "node": {"path": "/usr/bin/node"},
                    "bun": {"path": "/usr/bin/bun"},
                },
            )

    def test_nenhum_runtime(self):
        with mock.patch(
            "youtube_downloader.ambiente.shutil.which", return_value=None
        ):
            self.assertEqual(Ambiente.detectar_js_runtimes(), {})


class TestOpcoesSemJanela(unittest.TestCase):
    def test_fora_do_windows_vazio(self):
        with mock.patch(
            "youtube_downloader.ambiente.platform.system", return_value="Linux"
        ):
            self.assertEqual(Ambiente.opcoes_sem_janela(), {})

    def test_no_windows_creationflags(self):
        with mock.patch(
            "youtube_downloader.ambiente.platform.system", return_value="Windows"
        ), mock.patch(
            "youtube_downloader.ambiente.subprocess.CREATE_NO_WINDOW",
            0x08000000,
            create=True,
        ):
            self.assertEqual(
                Ambiente.opcoes_sem_janela(), {"creationflags": 0x08000000}
            )


if __name__ == "__main__":
    unittest.main()
