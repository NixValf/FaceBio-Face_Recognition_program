import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from fb_main_window import MainWindow


def main():
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName("FaceBio")
    app.setOrganizationName("FaceBio Labs")

    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
