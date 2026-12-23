import unittest

from youtube_downloader.configuracao import Configuracao


class TestConfiguracao(unittest.TestCase):
    def test_formatos(self):
        self.assertEqual(
            Configuracao.FORMATOS,
            {
                "MP3": "mp3",
                "M4A": "m4a",
                "OPUS": "opus",
                "MP4 (vídeo)": "mp4",
                "Original": "original",
            },
        )

    def test_qualidades(self):
        self.assertEqual(Configuracao.QUALIDADES, ["320", "256", "192", "128"])

    def test_hosts_permitidos(self):
        self.assertEqual(
            Configuracao.HOSTS_PERMITIDOS,
            ("youtube.com", "youtu.be", "youtube-nocookie.com"),
        )

    def test_pix_existe(self):
        self.assertIsInstance(Configuracao.PIX_CHAVE, str)
        self.assertTrue(Configuracao.PIX_NOME)
        self.assertLessEqual(len(Configuracao.PIX_NOME), 25)
        self.assertTrue(Configuracao.PIX_CIDADE)
        self.assertLessEqual(len(Configuracao.PIX_CIDADE), 15)


if __name__ == "__main__":
    unittest.main()
