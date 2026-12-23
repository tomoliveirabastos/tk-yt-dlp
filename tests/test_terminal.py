import argparse
import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from youtube_downloader import terminal as modulo
from youtube_downloader.terminal import AplicativoTerminal


def args(**kwargs):
    padrao = dict(
        url="https://www.youtube.com/watch?v=abc",
        format="mp3",
        quality="320",
        output="/tmp/musicas",
        playlist=False,
        convert_existing=False,
    )
    padrao.update(kwargs)
    return argparse.Namespace(**padrao)


class TestAplicativoTerminal(unittest.TestCase):
    def executar(self, argumentos, downloader):
        saida = io.StringIO()
        with mock.patch.object(
            modulo, "Downloader", return_value=downloader
        ), redirect_stdout(saida), redirect_stderr(saida):
            codigo = AplicativoTerminal(argumentos).executar()
        return codigo, saida.getvalue()

    def test_baixar_padrao(self):
        downloader = mock.Mock()
        downloader.baixar.return_value = "/tmp/musicas"
        codigo, saida = self.executar(args(), downloader)
        self.assertEqual(codigo, 0)
        downloader.baixar.assert_called_once_with(
            "https://www.youtube.com/watch?v=abc",
            "/tmp/musicas",
            "mp3",
            "320",
            False,
        )
        self.assertIn("Pronto!", saida)

    def test_baixar_mp4_playlist(self):
        downloader = mock.Mock()
        downloader.baixar.return_value = "/tmp/videos"
        codigo, _ = self.executar(
            args(format="mp4", quality="128", playlist=True), downloader
        )
        self.assertEqual(codigo, 0)
        downloader.baixar.assert_called_once_with(
            "https://www.youtube.com/watch?v=abc",
            "/tmp/musicas",
            "mp4",
            "128",
            True,
        )

    def test_converter_existentes(self):
        downloader = mock.Mock()
        downloader.converter_existentes.return_value = "/tmp/musicas"
        codigo, _ = self.executar(
            args(url=None, convert_existing=True, format="m4a", quality="256"),
            downloader,
        )
        self.assertEqual(codigo, 0)
        downloader.converter_existentes.assert_called_once_with(
            "/tmp/musicas", "m4a", "256"
        )
        downloader.baixar.assert_not_called()

    def test_erro_retorna_1(self):
        downloader = mock.Mock()
        downloader.baixar.side_effect = ValueError("URL inválida")
        codigo, saida = self.executar(args(), downloader)
        self.assertEqual(codigo, 1)
        self.assertIn("URL inválida", saida)

    def test_ctrl_c_retorna_130(self):
        downloader = mock.Mock()
        downloader.baixar.side_effect = KeyboardInterrupt
        codigo, saida = self.executar(args(), downloader)
        self.assertEqual(codigo, 130)
        self.assertIn("Cancelado", saida)

    def test_progresso_so_muda_com_percentual(self):
        terminal = AplicativoTerminal(args())
        saida = io.StringIO()
        with redirect_stdout(saida):
            terminal._progresso(10.2, "Baixando")
            terminal._progresso(10.8, "Baixando")
            terminal._progresso(11.0, "Baixando")
        self.assertEqual(saida.getvalue().count("Baixando"), 2)


class TestParseMain(unittest.TestCase):
    """Parse do app.py sem abrir GUI nem baixar (classes mockadas)."""

    def rodar_main(self, argv):
        import app

        with mock.patch.object(app, "AplicativoTerminal") as terminal, mock.patch.object(
            app, "InterfaceGrafica"
        ) as interface, mock.patch("sys.argv", ["app.py"] + argv):
            terminal.return_value.executar.return_value = 0
            interface.return_value.executar.return_value = 0
            codigo = app.main()
        return codigo, terminal, interface

    def test_sem_url_abre_interface(self):
        codigo, terminal, interface = self.rodar_main([])
        self.assertEqual(codigo, 0)
        interface.assert_called_once_with()
        terminal.assert_not_called()

    def test_com_url_vai_para_terminal_com_padrao(self):
        codigo, terminal, interface = self.rodar_main(
            ["https://youtu.be/abc"]
        )
        self.assertEqual(codigo, 0)
        interface.assert_not_called()
        argumentos = terminal.call_args.args[0]
        self.assertEqual(argumentos.url, "https://youtu.be/abc")
        self.assertEqual(argumentos.format, "mp3")
        self.assertEqual(argumentos.quality, "320")
        self.assertFalse(argumentos.playlist)
        self.assertFalse(argumentos.convert_existing)

    def test_combinacao_de_opcoes(self):
        _, terminal, _ = self.rodar_main(
            [
                "https://youtu.be/abc",
                "--format", "m4a",
                "--quality", "256",
                "--output", "./musicas",
                "--playlist",
            ]
        )
        argumentos = terminal.call_args.args[0]
        self.assertEqual(argumentos.format, "m4a")
        self.assertEqual(argumentos.quality, "256")
        self.assertEqual(argumentos.output, "./musicas")
        self.assertTrue(argumentos.playlist)

    def test_convert_existing_sem_url(self):
        _, terminal, interface = self.rodar_main(
            ["--convert-existing", "--format", "mp4"]
        )
        interface.assert_not_called()
        argumentos = terminal.call_args.args[0]
        self.assertTrue(argumentos.convert_existing)
        self.assertEqual(argumentos.format, "mp4")


if __name__ == "__main__":
    unittest.main()
