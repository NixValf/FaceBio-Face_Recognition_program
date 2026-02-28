from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QPixmap, QPainter
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel


# ─────────────────────────────────────────────
# Design tokens — Dark glass
# ─────────────────────────────────────────────
PALETTE = {
    "bg":        "#050B18",
    "surface":   "#0B1120",
    "border":    "#1A2640",
    "border2":   "#253550",
    "muted":     "#4B6080",
    "text":      "#E4EAF4",
    "text2":     "#8EA3BF",
    "green":     "#34D399",
    "green_dim": "rgba(52,211,153,0.15)",
    "red":       "#F87171",
    "red_dim":   "rgba(248,113,113,0.14)",
    "yellow":    "#FCD34D",
    "blue":      "#60A5FA",
    "blue_dim":  "rgba(96,165,250,0.14)",
}

APP_QSS = f"""
* {{ font-family: 'Inter', 'SF Pro Display', 'Segoe UI', sans-serif; }}
QMainWindow, QWidget {{ background:{PALETTE['bg']}; color:{PALETTE['text']}; font-size:13px; }}

/* ── Nav bar ── */
#NavBar {{
    background:{PALETTE['surface']};
    border-bottom:1px solid {PALETTE['border']};
    min-height:56px; max-height:56px;
}}
#NavBtn {{
    background:transparent; border:none;
    padding:10px 20px; color:{PALETTE['text2']};
    font-size:13px; font-weight:500; border-radius:10px;
}}
#NavBtn:hover {{ background:rgba(255,255,255,0.05); color:{PALETTE['text']}; }}
#NavBtnActive {{
    background:rgba(52,211,153,0.12);
    border:1px solid rgba(52,211,153,0.25);
    color:{PALETTE['green']};
    padding:10px 20px; font-size:13px; font-weight:600; border-radius:10px;
}}

/* ── Cards ── */
#Card {{
    background:{PALETTE['surface']};
    border:1px solid {PALETTE['border']};
    border-radius:16px;
}}

/* ── Buttons ── */
QPushButton {{
    background:{PALETTE['surface']};
    border:1px solid {PALETTE['border2']};
    padding:9px 18px; border-radius:10px;
    color:{PALETTE['text']}; font-weight:500;
}}
QPushButton:hover {{ background:#152030; }}
QPushButton:pressed {{ background:#1A2A40; }}
QPushButton#Primary {{
    background:rgba(52,211,153,0.14);
    border:1px solid rgba(52,211,153,0.35);
    color:{PALETTE['green']}; font-weight:600;
}}
QPushButton#Primary:hover {{ background:rgba(52,211,153,0.22); }}
QPushButton#Danger {{
    background:{PALETTE['red_dim']};
    border:1px solid rgba(248,113,113,0.35);
    color:{PALETTE['red']}; font-weight:600;
}}
QPushButton#Danger:hover {{ background:rgba(248,113,113,0.22); }}

/* ── Inputs ── */
QLineEdit, QSpinBox {{
    background:#070E1A;
    border:1px solid {PALETTE['border2']};
    padding:9px 12px; border-radius:10px; color:{PALETTE['text']};
}}
QLineEdit:focus, QSpinBox:focus {{ border:1px solid {PALETTE['green']}; }}
QLineEdit::placeholder {{ color:{PALETTE['muted']}; }}

/* ── Slider ── */
QSlider::groove:horizontal {{
    height:6px; background:#0F1A2C;
    border:1px solid {PALETTE['border']};
    border-radius:3px;
}}
QSlider::handle:horizontal {{
    width:16px; height:16px; margin:-6px 0;
    border-radius:8px; background:{PALETTE['green']};
    border:2px solid rgba(52,211,153,0.4);
}}
QSlider::sub-page:horizontal {{ background:{PALETTE['green']}; border-radius:3px; }}

/* ── Tables ── */
QTableWidget {{
    background:{PALETTE['surface']};
    border:1px solid {PALETTE['border']};
    border-radius:12px; gridline-color:{PALETTE['border']};
    color:{PALETTE['text']};
}}
QTableWidget::item {{ padding:6px 10px; }}
QTableWidget::item:selected {{
    background:rgba(52,211,153,0.12); color:{PALETTE['text']};
}}
QHeaderView::section {{
    background:#070E1A;
    border:0; padding:10px;
    color:{PALETTE['text2']}; font-weight:600; font-size:11px;
    text-transform:uppercase; letter-spacing:0.5px;
}}
QScrollBar:vertical {{
    background:{PALETTE['bg']}; width:8px; border-radius:4px;
}}
QScrollBar::handle:vertical {{
    background:{PALETTE['border2']}; border-radius:4px; min-height:24px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height:0; }}
"""


# ─────────────────────────────────────────────
# Shared drawing helper
# ─────────────────────────────────────────────
def pixmap_cover(pix: QPixmap, target: QSize) -> QPixmap:
    if pix.isNull():
        return pix
    tw, th = target.width(), target.height()
    if tw <= 0 or th <= 0:
        return pix
    scaled = pix.scaled(tw, th, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    x = max(0, (scaled.width()  - tw) // 2)
    y = max(0, (scaled.height() - th) // 2)
    return scaled.copy(x, y, tw, th)


# ─────────────────────────────────────────────
# Stat card widget (dashboard)
# ─────────────────────────────────────────────
class StatCard(QWidget):
    def __init__(self, icon: str, value: str, label: str, color: str = PALETTE['green']):
        super().__init__(objectName="Card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(4)

        row = QHBoxLayout()
        ico = QLabel(icon)
        ico.setStyleSheet("font-size:22px;")
        row.addWidget(ico)
        row.addStretch(1)
        lay.addLayout(row)

        self.val_lbl = QLabel(value)
        self.val_lbl.setStyleSheet(f"font-size:28px; font-weight:700; color:{color};")
        lay.addWidget(self.val_lbl)

        lbl = QLabel(label)
        lbl.setStyleSheet(f"font-size:11px; color:{PALETTE['text2']}; font-weight:500; letter-spacing:0.5px;")
        lay.addWidget(lbl)

    def set_value(self, v: str):
        self.val_lbl.setText(v)
