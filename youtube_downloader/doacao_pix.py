"""Geração do código Pix (BR Code) da doação."""

from __future__ import annotations

from .configuracao import Configuracao


class DoacaoPix:
    """Monta o código Pix copia e cola (BR Code) da doação."""

    def __init__(
        self,
        chave: str | None = None,
        nome: str | None = None,
        cidade: str | None = None,
    ):
        self._chave = (Configuracao.PIX_CHAVE if chave is None else chave).strip()
        self._nome = Configuracao.PIX_NOME if nome is None else nome
        self._cidade = Configuracao.PIX_CIDADE if cidade is None else cidade

    @property
    def chave(self) -> str:
        return self._chave

    @staticmethod
    def _campo(id_campo: str, valor: str) -> str:
        return f"{id_campo}{len(valor):02d}{valor}"

    @staticmethod
    def _crc16(texto: str) -> str:
        crc = 0xFFFF
        for caractere in texto:
            crc ^= ord(caractere) << 8
            for _ in range(8):
                crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
                crc &= 0xFFFF
        return f"{crc:04X}"

    def payload(self) -> str:
        """Monta o código Pix copia e cola (BR Code) para doação de qualquer valor."""
        conta = self._campo("00", "br.gov.bcb.pix") + self._campo("01", self._chave)
        payload = (
            self._campo("00", "01")
            + self._campo("26", conta)
            + self._campo("52", "0000")
            + self._campo("53", "986")
            + self._campo("58", "BR")
            + self._campo("59", self._nome[:25])
            + self._campo("60", self._cidade[:15])
            + self._campo("62", self._campo("05", "***"))
            + "6304"
        )
        return payload + self._crc16(payload)
