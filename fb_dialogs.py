from typing import Optional, Tuple

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QLineEdit, QFormLayout,
    QDialogButtonBox, QSpinBox, QProgressBar
)
from PySide6.QtCore import Qt


DIALOG_STYLE = """
QDialog { background:#0B1120; border:1px solid #1E293B; border-radius:16px; }
QLabel  { color:#CBD5E1; }
QLineEdit, QSpinBox {
    background:#0F172A; border:1px solid #334155; padding:8px 12px;
    border-radius:10px; color:#E2E8F0; font-size:13px;
}
QLineEdit:focus, QSpinBox:focus { border-color:#34D399; }
QPushButton {
    background:#1E293B; border:1px solid #334155; padding:9px 20px;
    border-radius:10px; color:#E2E8F0;
}
QPushButton:hover { background:#334155; }
QPushButton[text="OK"] { background:rgba(16,185,129,0.2); border-color:#34D399; color:#6EE7B7; }
"""


class StudentDialog(QDialog):
    def __init__(self, parent=None, fio="", grp=""):
        super().__init__(parent)
        self.setWindowTitle("Student Details")
        self.setStyleSheet(DIALOG_STYLE)
        self.setMinimumWidth(340)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.setSpacing(16)

        title = QLabel("👤  Student Details")
        title.setStyleSheet("font-size:15px; font-weight:700; color:#E2E8F0;")
        lay.addWidget(title)

        form = QFormLayout()
        form.setSpacing(10)
        self.fio_edit = QLineEdit(fio)
        self.fio_edit.setPlaceholderText("Full name…")
        self.grp_edit = QLineEdit(grp)
        self.grp_edit.setPlaceholderText("Group / class…")
        form.addRow("Name:", self.fio_edit)
        form.addRow("Group:", self.grp_edit)
        lay.addLayout(form)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    def values(self) -> Tuple[str, Optional[str]]:
        return self.fio_edit.text().strip(), self.grp_edit.text().strip() or None


class EnrollDialog(QDialog):
    def __init__(self, parent=None, default_samples: int = 20):
        super().__init__(parent)
        self.setWindowTitle("Enroll Face")
        self.setStyleSheet(DIALOG_STYLE)
        self.setMinimumWidth(340)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.setSpacing(14)

        title = QLabel("🎯  Face Enrollment")
        title.setStyleSheet("font-size:15px; font-weight:700; color:#E2E8F0;")
        lay.addWidget(title)

        form = QFormLayout()
        form.setSpacing(8)
        self.samples = QSpinBox()
        self.samples.setRange(5, 60)
        self.samples.setValue(default_samples)
        form.addRow("Samples:", self.samples)
        lay.addLayout(form)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, default_samples)
        self.progress_bar.setValue(0)
        self.progress_bar.setStyleSheet("""
            QProgressBar { background:#0F172A; border:1px solid #334155; border-radius:8px; height:18px; }
            QProgressBar::chunk { background:#34D399; border-radius:7px; }
        """)
        lay.addWidget(self.progress_bar)

        self.progress = QLabel("👀  Look at the camera…")
        self.progress.setAlignment(Qt.AlignCenter)
        self.progress.setStyleSheet("color:#94A3B8; font-size:12px;")
        lay.addWidget(self.progress)

        btns = QDialogButtonBox(QDialogButtonBox.Cancel)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)
