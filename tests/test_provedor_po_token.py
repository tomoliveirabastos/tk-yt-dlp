import unittest
import urllib.error
from unittest import mock

from youtube_downloader.provedor_po_token import ProvedorPoToken

MODULO = "youtube_downloader.provedor_po_token"


class RespostaFake:
    def __init__(self, status=200):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class TestDisponivel(unittest.TestCase):
    def test_respondendo_200(self):
        with mock.patch(
            f"{MODULO}.urllib.request.urlopen", return_value=RespostaFake(200)
        ):
            self.assertTrue(ProvedorPoToken().disponivel())

    def test_status_diferente_de_200(self):
        with mock.patch(
            f"{MODULO}.urllib.request.urlopen", return_value=RespostaFake(500)
        ):
            self.assertFalse(ProvedorPoToken().disponivel())

    def test_erro_de_conexao(self):
        with mock.patch(
            f"{MODULO}.urllib.request.urlopen",
            side_effect=urllib.error.URLError("recusado"),
        ):
            self.assertFalse(ProvedorPoToken().disponivel())


class TestGarantir(unittest.TestCase):
    def setUp(self):
        self.logs = []
        self.provedor = ProvedorPoToken(on_log=self.logs.append)

    def test_ja_disponivel_nao_chama_docker(self):
        with mock.patch.object(
            self.provedor, "disponivel", return_value=True
        ), mock.patch(f"{MODULO}.shutil.which") as which:
            self.assertTrue(self.provedor.garantir())
            which.assert_not_called()

    def test_sem_docker_retorna_false(self):
        with mock.patch.object(
            self.provedor, "disponivel", return_value=False
        ), mock.patch(f"{MODULO}.shutil.which", return_value=None):
            self.assertFalse(self.provedor.garantir())
        self.assertTrue(any("Docker não encontrado" in m for m in self.logs))

    def test_docker_parado_retorna_false(self):
        with mock.patch.object(
            self.provedor, "disponivel", return_value=False
        ), mock.patch(
            f"{MODULO}.shutil.which", return_value="/usr/bin/docker"
        ), mock.patch.object(self.provedor, "_rodar_docker", return_value=False):
            self.assertFalse(self.provedor.garantir())
        self.assertTrue(any("Docker Desktop" in m for m in self.logs))

    def test_start_existente_e_fica_pronto(self):
        # disponivel: False no início, True depois do start.
        with mock.patch.object(
            self.provedor, "disponivel", side_effect=[False, True]
        ), mock.patch(
            f"{MODULO}.shutil.which", return_value="/usr/bin/docker"
        ), mock.patch.object(
            self.provedor, "_rodar_docker", return_value=True
        ) as rodar:
            self.assertTrue(self.provedor.garantir())
        comandos = [c.args[1] for c in rodar.call_args_list]
        self.assertEqual(comandos, ["info", "start"])

    def test_primeira_vez_cria_conteiner(self):
        # info ok, start falha (não existe), run ok, depois responde.
        with mock.patch.object(
            self.provedor, "disponivel", side_effect=[False, True]
        ), mock.patch(
            f"{MODULO}.shutil.which", return_value="/usr/bin/docker"
        ), mock.patch.object(
            self.provedor, "_rodar_docker", side_effect=[True, False, True]
        ) as rodar:
            self.assertTrue(self.provedor.garantir())
        comandos = [c.args[1] for c in rodar.call_args_list]
        self.assertEqual(comandos, ["info", "start", "run"])

    def test_run_falha_retorna_false(self):
        with mock.patch.object(
            self.provedor, "disponivel", return_value=False
        ), mock.patch(
            f"{MODULO}.shutil.which", return_value="/usr/bin/docker"
        ), mock.patch.object(
            self.provedor, "_rodar_docker", side_effect=[True, False, False]
        ):
            self.assertFalse(self.provedor.garantir())


class TestRodarDocker(unittest.TestCase):
    def test_returncode_zero(self):
        provedor = ProvedorPoToken()
        resultado = mock.Mock(returncode=0)
        with mock.patch(
            f"{MODULO}.subprocess.run", return_value=resultado
        ) as run:
            self.assertTrue(provedor._rodar_docker("docker", "info"))
            self.assertEqual(run.call_args.args[0], ["docker", "info"])

    def test_returncode_erro_e_excecao(self):
        provedor = ProvedorPoToken()
        with mock.patch(
            f"{MODULO}.subprocess.run", return_value=mock.Mock(returncode=1)
        ):
            self.assertFalse(provedor._rodar_docker("docker", "info"))
        with mock.patch(
            f"{MODULO}.subprocess.run", side_effect=OSError("sem docker")
        ):
            self.assertFalse(provedor._rodar_docker("docker", "info"))


if __name__ == "__main__":
    unittest.main()
