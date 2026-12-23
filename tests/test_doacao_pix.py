import unittest

from youtube_downloader.doacao_pix import DoacaoPix


def crc16(texto: str) -> str:
    """Recalcula o CRC16 CCITT para conferir o payload gerado."""
    crc = 0xFFFF
    for caractere in texto:
        crc ^= ord(caractere) << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return f"{crc:04X}"


class TestDoacaoPix(unittest.TestCase):
    def test_payload_comeca_com_000201(self):
        payload = DoacaoPix(chave="teste@exemplo.com").payload()
        self.assertTrue(payload.startswith("000201"))

    def test_payload_contem_gui_e_chave(self):
        payload = DoacaoPix(chave="teste@exemplo.com").payload()
        self.assertIn("br.gov.bcb.pix", payload)
        self.assertIn("teste@exemplo.com", payload)

    def test_payload_contem_moeda_e_pais(self):
        payload = DoacaoPix(chave="11999998888").payload()
        self.assertIn("5303986", payload)  # moeda BRL
        self.assertIn("5802BR", payload)

    def test_crc_confere(self):
        payload = DoacaoPix(chave="teste@exemplo.com").payload()
        self.assertEqual(payload[-8:-4], "6304")
        self.assertEqual(crc16(payload[:-4]), payload[-4:])

    def test_payload_muda_com_a_chave(self):
        um = DoacaoPix(chave="um@exemplo.com").payload()
        outro = DoacaoPix(chave="outro@exemplo.com").payload()
        self.assertNotEqual(um, outro)

    def test_nome_e_cidade_truncados(self):
        nome_longo = "A" * 40
        cidade_longa = "B" * 30
        payload = DoacaoPix(
            chave="teste@exemplo.com", nome=nome_longo, cidade=cidade_longa
        ).payload()
        self.assertIn("5925" + "A" * 25, payload)
        self.assertNotIn("A" * 26, payload)
        self.assertIn("6015" + "B" * 15, payload)
        self.assertNotIn("B" * 16, payload)

    def test_chave_com_espacos_e_aparada(self):
        doacao = DoacaoPix(chave="  teste@exemplo.com  ")
        self.assertEqual(doacao.chave, "teste@exemplo.com")
        self.assertIn("teste@exemplo.com", doacao.payload())


if __name__ == "__main__":
    unittest.main()
