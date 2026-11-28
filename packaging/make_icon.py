"""Draw the app icon (packaging/3dprintmon.png) from the tray's own icon code.

PyInstaller turns the PNG into the Windows .ico and macOS .icns when Pillow
is installed. Run with ``QT_QPA_PLATFORM=offscreen python packaging/make_icon.py``.
"""

from pathlib import Path

from PySide6.QtWidgets import QApplication

from printmon.gui.icons import draw_pixmap
from printmon.monitor import Overall

app = QApplication([])
draw_pixmap(Overall.PRINTING, 0.7, 512).save(str(Path(__file__).with_name("3dprintmon.png")))
print("Wrote packaging/3dprintmon.png")
