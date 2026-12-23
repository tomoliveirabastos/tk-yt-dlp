import os
import unittest


def tem_display() -> bool:
    try:
        import tkinter as tk

        raiz = tk.Tk()
        raiz.withdraw()
        raiz.destroy()
        return True
    except Exception:
        return False


@unittest.skipUnless(
    os.environ.get("DISPLAY") or os.name == "nt",
    "sem display para abrir a interface",
)
class TestInterfaceSmoke(unittest.TestCase):
    def test_classes_da_gui_importam(self):
        from youtube_downloader.interface_grafica import InterfaceGrafica
        from youtube_downloader.popup_doacao import PopupDoacao

        self.assertTrue(callable(InterfaceGrafica))
        self.assertTrue(callable(PopupDoacao))

    @unittest.skipUnless(tem_display(), "Tkinter sem display utilizável")
    def test_popup_doacao_abre_e_fecha(self):
        import tkinter as tk
        from pathlib import Path

        from youtube_downloader.interface_grafica import InterfaceGrafica
        from youtube_downloader.popup_doacao import PopupDoacao

        janela = tk.Tk()
        janela.withdraw()
        try:
            popup = PopupDoacao(
                janela, InterfaceGrafica._tema(), Path("icon.ico")
            )
            popup.mostrar()
            janela.update_idletasks()
            janela.update()
        finally:
            janela.destroy()


if __name__ == "__main__":
    unittest.main()
