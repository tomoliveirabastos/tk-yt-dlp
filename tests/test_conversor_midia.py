import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from youtube_downloader.ambiente import Ambiente
from youtube_downloader.conversor_midia import ConversorMidia

MODULO = "youtube_downloader.conversor_midia"

SAIDA_FFMPEG = """Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'video.mp4':
  Duration: 00:01:30.50, start: 0.000000, bitrate: 1000 kb/s
  Stream #0:0[0x1](und): Video: h264 (High) (avc1 / 0x31637661), yuv420p, 1280x720
  Stream #0:1[0x2](und): Audio: aac (LC) (mp4a / 0x6134706D), 44100 Hz, stereo
"""


class TestInfoMidia(unittest.TestCase):
    def test_parseia_saida_do_ffmpeg(self):
        resultado = mock.Mock(stderr=SAIDA_FFMPEG)
        with mock.patch(f"{MODULO}.subprocess.run", return_value=resultado):
            info = ConversorMidia._info_midia(Path("video.mp4"), "ffmpeg")
        self.assertEqual(info["duracao"], 90.5)
        self.assertEqual(info["conteiner"], "mov")
        self.assertEqual(info["video"], "h264")
        self.assertEqual(info["audio"], "aac")

    def test_duracao_segundos(self):
        resultado = mock.Mock(stderr=SAIDA_FFMPEG)
        with mock.patch(f"{MODULO}.subprocess.run", return_value=resultado):
            self.assertEqual(
                ConversorMidia._duracao_segundos(Path("video.mp4"), "ffmpeg"),
                90.5,
            )

    def test_ffmpeg_falha_retorna_vazio(self):
        with mock.patch(
            f"{MODULO}.subprocess.run", side_effect=OSError("sem ffmpeg")
        ):
            info = ConversorMidia._info_midia(Path("video.mp4"), "ffmpeg")
        self.assertEqual(
            info,
            {"duracao": None, "conteiner": None, "video": None, "audio": None},
        )


class TestConverterExistentes(unittest.TestCase):
    def setUp(self):
        self.logs = []
        self.conversor = ConversorMidia(on_log=self.logs.append)
        self._tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_pasta_vazia(self):
        destino = self.conversor.converter_existentes(self.pasta, "mp3", "320")
        self.assertEqual(destino, self.pasta)
        self.assertTrue(any("Nenhum MP4" in m for m in self.logs))

    def test_sem_mp4_ignora_outros_arquivos(self):
        (self.pasta / "musica.mp3").write_bytes(b"x")
        (self.pasta / "video.temp.mp4").write_bytes(b"x")
        destino = self.conversor.converter_existentes(self.pasta, "mp3", "320")
        self.assertEqual(destino, self.pasta)
        self.assertTrue(any("Nenhum MP4" in m for m in self.logs))

    def test_formato_original_rejeitado(self):
        with self.assertRaises(ValueError):
            self.conversor.converter_existentes(self.pasta, "original", "320")

    def test_converte_mp4s_e_subpastas(self):
        (self.pasta / "a.mp4").write_bytes(b"x")
        sub = self.pasta / "album"
        sub.mkdir()
        (sub / "b.m4v").write_bytes(b"x")
        with mock.patch.object(
            self.conversor, "converter_arquivos", return_value=[]
        ) as converter:
            self.conversor.converter_existentes(self.pasta, "mp3", "256")
        arquivos = converter.call_args.args[0]
        self.assertEqual(
            sorted(p.name for p in arquivos), ["a.mp4", "b.m4v"]
        )
        self.assertEqual(converter.call_args.args[1:], ("mp3", "256"))


class TestConverterArquivos(unittest.TestCase):
    def test_original_nao_converte(self):
        conversor = ConversorMidia()
        arquivos = [Path("a.webm")]
        self.assertEqual(
            conversor.converter_arquivos(arquivos, "original", "320"), arquivos
        )

    def test_sem_ffmpeg_erro(self):
        conversor = ConversorMidia()
        with mock.patch.object(Ambiente, "localizar_ffmpeg", return_value=None):
            with self.assertRaises(RuntimeError):
                conversor.converter_arquivos([Path("a.mp4")], "mp3", "320")

    def test_ja_no_formato_nao_reconverte(self):
        logs = []
        conversor = ConversorMidia(on_log=logs.append)
        origem = Path("musica.mp3")
        resultado = conversor._converter_um(origem, "mp3", "320", "ffmpeg")
        self.assertEqual(resultado, origem)
        self.assertTrue(any("Já está em MP3" in m for m in logs))


FFMPEG = Ambiente.localizar_ffmpeg()


@unittest.skipUnless(FFMPEG, "ffmpeg não disponível")
class TestConversaoReal(unittest.TestCase):
    """Conversão de verdade com ffmpeg (único teste não mockado)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self._tmp.name)
        self.video = self.pasta / "teste.mp4"
        subprocess.run(
            [
                FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=red:s=320x240:d=1",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
                "-codec:v", "libx264", "-codec:a", "aac",
                "-shortest", str(self.video),
            ],
            check=True, capture_output=True, timeout=60,
        )

    def tearDown(self):
        self._tmp.cleanup()

    def test_mp4_para_mp3_apaga_original(self):
        conversor = ConversorMidia()
        conversor.converter_existentes(self.pasta, "mp3", "192")
        restantes = sorted(p.name for p in self.pasta.iterdir())
        self.assertEqual(restantes, ["teste.mp3"])
        self.assertGreater((self.pasta / "teste.mp3").stat().st_size, 0)

    def test_falha_mantem_original(self):
        quebrado = self.pasta / "quebrado.mp4"
        quebrado.write_bytes(b"isto nao e um video")
        conversor = ConversorMidia()
        with self.assertRaises(RuntimeError):
            conversor.converter_arquivos([quebrado], "mp3", "192")
        self.assertTrue(quebrado.is_file())
        self.assertFalse((self.pasta / "quebrado.mp3").exists())


if __name__ == "__main__":
    unittest.main()
