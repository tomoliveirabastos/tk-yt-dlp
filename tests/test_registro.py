import unittest

from youtube_downloader.registro import RegistroYtDlp


class TestRegistroYtDlp(unittest.TestCase):
    def setUp(self):
        self.mensagens = []
        self.registro = RegistroYtDlp(self.mensagens.append)

    def test_info_chama_callback(self):
        self.registro.info("[download] 50%")
        self.assertEqual(self.mensagens, ["[download] 50%"])

    def test_warning_prefixa_aviso(self):
        self.registro.warning("algo estranho")
        self.assertEqual(self.mensagens, ["Aviso: algo estranho"])

    def test_error_prefixa_erro(self):
        self.registro.error("falhou")
        self.assertEqual(self.mensagens, ["Erro: falhou"])

    def test_debug_do_yt_dlp_e_ignorado(self):
        self.registro.debug("[debug] detalhes internos")
        self.assertEqual(self.mensagens, [])

    def test_debug_comum_passa(self):
        self.registro.debug("mensagem comum")
        self.assertEqual(self.mensagens, ["mensagem comum"])

    def test_remove_codigos_ansi(self):
        self.registro.info("\x1b[31mvermelho\x1b[0m normal")
        self.assertEqual(self.mensagens, ["vermelho normal"])
        self.assertEqual(RegistroYtDlp.limpar("\x1b[1;32mok\x1b[0m"), "ok")

    def test_mensagem_vazia(self):
        self.registro.info("")
        self.assertEqual(self.mensagens, [""])


if __name__ == "__main__":
    unittest.main()
