"""Modo terminal (CLI) do aplicativo."""

from __future__ import annotations

import argparse
import sys

from .downloader import Downloader

try:
    import yt_dlp
    from yt_dlp.utils import DownloadCancelled, DownloadError
except ImportError:  # dependência ainda não instalada
    yt_dlp = None
    DownloadCancelled = DownloadError = Exception


class AplicativoTerminal:
    """Modo terminal: baixa ou converte sem abrir a interface."""

    def __init__(self, args: argparse.Namespace):
        self._args = args
        self._ultimo_pct = -1

    def _progresso(self, pct: float, texto: str) -> None:
        if int(pct) != self._ultimo_pct:
            self._ultimo_pct = int(pct)
            print(f"\r{texto}  ({pct:.0f}%)", end="", flush=True)

    def executar(self) -> int:
        downloader = Downloader(on_progress=self._progresso, on_log=print)
        try:
            if self._args.convert_existing:
                destino = downloader.converter_existentes(
                    self._args.output, self._args.format, self._args.quality
                )
            else:
                destino = downloader.baixar(
                    self._args.url, self._args.output, self._args.format, self._args.quality,
                    self._args.playlist,
                )
        except (ValueError, RuntimeError, DownloadError) as exc:
            print(f"\nErro: {exc}", file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            print("\nCancelado.")
            return 130

        print(f"\nPronto! Arquivos salvos em: {destino}")
        return 0
