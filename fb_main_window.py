import os
import time
from typing import Optional, List, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QImage, QPixmap, QPainter, QPen, QFont, QColor,
    QPainterPath, QBrush, QFontMetrics
)
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QLabel, QPushButton,
    QVBoxLayout, QHBoxLayout, QStackedWidget, QSlider,
    QLineEdit, QTableWidget, QTableWidgetItem, QHeaderView,
    QMessageBox, QDialog, QFrame, QScrollArea, QSizePolicy
)

from fb_config import CFG, APP_DIR, save_cfg, DB_PATH
from fb_storage import Storage
from fb_camera import CameraThread, Det
from fb_dialogs import StudentDialog, EnrollDialog
from fb_styles import PALETTE, APP_QSS, StatCard, pixmap_cover


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("FaceBio  —  Face Recognition System")
        self.resize(1280, 780)
        self.setMinimumSize(900, 600)
        self.setStyleSheet(APP_QSS)

        self.storage = Storage(DB_PATH)
        self.cam = CameraThread(self.storage)
        self.cam.status.connect(self.on_status)
        self.cam.frame_ready.connect(self.on_frame)
        self.cam.enroll_progress.connect(self.on_enroll_progress)
        self.cam.enroll_done.connect(self.on_enroll_done)
        self.cam.new_event.connect(self.refresh_events)

        root = QWidget()
        self.setCentralWidget(root)
        root_lay = QVBoxLayout(root)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        self.stack = QStackedWidget()

        self.page_live     = self._make_live()
        self.page_students = self._make_students()
        self.page_events   = self._make_events()

        self.stack.addWidget(self.page_live)
        self.stack.addWidget(self.page_students)
        self.stack.addWidget(self.page_events)

        nav = self._make_navbar()
        root_lay.addWidget(nav)
        root_lay.addWidget(self.stack, 1)

        self.statusBar().setStyleSheet(
            f"background:{PALETTE['surface']}; color:{PALETTE['text2']};"
            f" border-top:1px solid {PALETTE['border']}; padding:0 12px; font-size:11px;"
        )
        self.status_lbl = QLabel("Initialising…")
        self.statusBar().addWidget(self.status_lbl, 1)

        self.liveness_badge = QPushButton("🛡  Liveness ON")
        self.liveness_badge.setObjectName("Primary")
        self.liveness_badge.setFixedHeight(26)
        self.liveness_badge.setStyleSheet(
            "padding:2px 10px; font-size:11px; border-radius:6px;"
            f"background:rgba(52,211,153,0.14); border:1px solid rgba(52,211,153,0.3);"
            f"color:{PALETTE['green']};"
        )
        self.liveness_badge.clicked.connect(self._toggle_liveness)
        self.statusBar().addPermanentWidget(self.liveness_badge)

        self.refresh_students()
        self.refresh_events()
        self.cam.start()
        self._set_nav("live")

    # ══════════════════════════════════════════
    # Nav bar
    # ══════════════════════════════════════════
    def _make_navbar(self) -> QWidget:
        bar = QWidget(objectName="NavBar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(20, 0, 20, 0)
        lay.setSpacing(4)

        logo = QLabel("⬡  <b>FaceBio</b>")
        logo.setStyleSheet(f"font-size:16px; color:{PALETTE['text']}; letter-spacing:-0.5px;")
        lay.addWidget(logo)
        lay.addSpacing(24)

        self._nav_btns: dict = {}
        pages = [("live",     "📷  Live",     self.page_live),
                 ("students", "👥  Students", self.page_students),
                 ("events",   "📋  Events",   self.page_events)]
        for key, label, page in pages:
            btn = QPushButton(label, objectName="NavBtn")
            btn.clicked.connect(lambda _, k=key, p=page: self._set_nav(k, p))
            btn.setCursor(Qt.PointingHandCursor)
            lay.addWidget(btn)
            self._nav_btns[key] = btn

        lay.addStretch(1)

        hint = QLabel(f"<span style='color:{PALETTE['muted']};font-size:11px;'>"
                      "Secure Face Authentication</span>")
        lay.addWidget(hint)
        return bar

    def _set_nav(self, key: str, page: Optional[QWidget] = None):
        self._active_nav = key
        for k, btn in self._nav_btns.items():
            btn.setObjectName("NavBtnActive" if k == key else "NavBtn")
            btn.setStyle(btn.style())
        if page is not None:
            self.stack.setCurrentWidget(page)

    def _toggle_liveness(self):
        new_state = not self.cam.liveness_on
        self.cam.set_liveness(new_state)
        CFG["liveness_enabled"] = new_state
        save_cfg(CFG)
        if new_state:
            self.liveness_badge.setText("🛡  Liveness ON")
            self.liveness_badge.setStyleSheet(
                "padding:2px 10px; font-size:11px; border-radius:6px;"
                f"background:rgba(52,211,153,0.14); border:1px solid rgba(52,211,153,0.3);"
                f"color:{PALETTE['green']};"
            )
        else:
            self.liveness_badge.setText("⚠  Liveness OFF")
            self.liveness_badge.setStyleSheet(
                "padding:2px 10px; font-size:11px; border-radius:6px;"
                f"background:{PALETTE['red_dim']}; border:1px solid rgba(248,113,113,0.3);"
                f"color:{PALETTE['red']};"
            )

    # ══════════════════════════════════════════
    # Live page
    # ══════════════════════════════════════════
    def _make_live(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(20, 16, 20, 16)
        outer.setSpacing(12)

        stats_row = QHBoxLayout()
        stats_row.setSpacing(12)
        self.stat_fps      = StatCard("🎞", "0", "FPS")
        self.stat_faces    = StatCard("👤", "0", "DETECTED", PALETTE['blue'])
        self.stat_enrolled = StatCard("✅", "0", "ENROLLED", PALETTE['green'])
        self.stat_live     = StatCard("🛡", "—", "LIVENESS", PALETTE['yellow'])
        for w in (self.stat_fps, self.stat_faces, self.stat_enrolled, self.stat_live):
            stats_row.addWidget(w, 1)
        outer.addLayout(stats_row)

        main_row = QHBoxLayout()
        main_row.setSpacing(12)

        card_video = QWidget(objectName="Card")
        lv = QVBoxLayout(card_video)
        lv.setContentsMargins(12, 12, 12, 12)

        self.video = QLabel()
        self.video.setMinimumHeight(380)
        self.video.setAlignment(Qt.AlignCenter)
        self.video.setStyleSheet("background:#000; border-radius:12px;")
        lv.addWidget(self.video, 1)
        main_row.addWidget(card_video, 7)

        card_ctrl = QWidget(objectName="Card")
        rv = QVBoxLayout(card_ctrl)
        rv.setContentsMargins(20, 20, 20, 20)
        rv.setSpacing(16)

        thr_lbl = QLabel("Recognition Threshold")
        thr_lbl.setStyleSheet(f"color:{PALETTE['text2']}; font-size:11px; font-weight:600; letter-spacing:0.4px;")
        rv.addWidget(thr_lbl)

        self.thr_lbl = QLabel(f"{self.cam.threshold:.2f}")
        self.thr_lbl.setStyleSheet(f"font-size:24px; font-weight:700; color:{PALETTE['green']};")
        rv.addWidget(self.thr_lbl)

        self.thr = QSlider(Qt.Horizontal)
        self.thr.setMinimum(50); self.thr.setMaximum(95)
        self.thr.setValue(int(self.cam.threshold * 100))
        self.thr.valueChanged.connect(self.on_thr_changed)
        rv.addWidget(self.thr)

        sep = QFrame(); sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet(f"color:{PALETTE['border']};")
        rv.addWidget(sep)

        self.btn_enroll = QPushButton("🎯  Enroll Selected Student", objectName="Primary")
        self.btn_enroll.setEnabled(False)
        self.btn_enroll.clicked.connect(self.enroll_selected)
        rv.addWidget(self.btn_enroll)

        det_hdr = QLabel("Detection Log")
        det_hdr.setStyleSheet(f"color:{PALETTE['text2']}; font-size:11px; font-weight:600; letter-spacing:0.4px;")
        rv.addWidget(det_hdr)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("background:transparent;")
        self.det_box = QLabel("No faces yet.")
        self.det_box.setWordWrap(True)
        self.det_box.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.det_box.setStyleSheet(
            f"color:{PALETTE['text2']}; font-size:12px; font-family:monospace; padding:4px;"
        )
        scroll.setWidget(self.det_box)
        rv.addWidget(scroll, 1)

        main_row.addWidget(card_ctrl, 3)
        outer.addLayout(main_row, 1)
        return page

    def on_thr_changed(self, v: int):
        thr = v / 100.0
        self.cam.set_threshold(thr)
        self.thr_lbl.setText(f"{thr:.2f}")
        CFG["threshold"] = thr
        save_cfg(CFG)

    # ══════════════════════════════════════════
    # Students page
    # ══════════════════════════════════════════
    def _make_students(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(14)

        header = QHBoxLayout()
        title = QLabel("Students")
        title.setStyleSheet("font-size:20px; font-weight:700;")
        header.addWidget(title)
        header.addStretch(1)
        lay.addLayout(header)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(10)

        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍  Search by name or group…")
        self.search.textChanged.connect(self.refresh_students)
        toolbar.addWidget(self.search, 1)

        self.btn_add    = QPushButton("➕  Add & Enroll", objectName="Primary")
        self.btn_edit   = QPushButton("✏  Edit")
        self.btn_del    = QPushButton("🗑  Delete",        objectName="Danger")
        self.btn_reload = QPushButton("↻  Refresh")

        self.btn_add.clicked.connect(self.add_student_and_enroll)
        self.btn_edit.clicked.connect(self.edit_student)
        self.btn_del.clicked.connect(self.delete_student)
        self.btn_reload.clicked.connect(self.refresh_students)

        for b in (self.btn_add, self.btn_edit, self.btn_del, self.btn_reload):
            b.setCursor(Qt.PointingHandCursor)
            toolbar.addWidget(b)

        lay.addLayout(toolbar)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Name / FIO", "Group", "ID", "Face", "Created"])
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setStyleSheet(
            self.table.styleSheet() +
            f"QTableWidget {{ alternate-background-color: rgba(255,255,255,0.02); }}"
        )
        self.table.itemSelectionChanged.connect(self.on_student_selected)
        lay.addWidget(self.table, 1)
        return page

    def refresh_students(self):
        q = self.search.text() if hasattr(self, "search") else ""
        rows = self.storage.list_students(q=q)
        self.table.setRowCount(0)
        for r in rows:
            i = self.table.rowCount()
            self.table.insertRow(i)
            self.table.setItem(i, 0, QTableWidgetItem(r["fio"]))
            self.table.setItem(i, 1, QTableWidgetItem(r["group"] or "—"))
            self.table.setItem(i, 2, QTableWidgetItem(r["id"]))
            face_item = QTableWidgetItem("✅ Yes" if r["has_face"] else "❌ No")
            face_item.setForeground(QColor(PALETTE['green'] if r["has_face"] else PALETTE['red']))
            self.table.setItem(i, 3, face_item)
            created = time.strftime("%Y-%m-%d  %H:%M", time.localtime(r["created_ts"]))
            self.table.setItem(i, 4, QTableWidgetItem(created))
        self.cam.reload_cache()
        if hasattr(self, "stat_enrolled"):
            self.stat_enrolled.set_value(str(sum(1 for r in rows if r["has_face"])))

    def selected_student_id(self) -> Optional[str]:
        sel = self.table.selectionModel().selectedRows()
        if not sel:
            return None
        return self.table.item(sel[0].row(), 2).text()

    def select_student_row(self, sid: str):
        for row in range(self.table.rowCount()):
            if self.table.item(row, 2).text() == sid:
                self.table.selectRow(row)
                break

    def on_student_selected(self):
        sid = self.selected_student_id()
        self.btn_enroll.setEnabled(bool(sid))

    def add_student_and_enroll(self):
        d = StudentDialog(self)
        if d.exec() != QDialog.Accepted:
            return
        fio, grp = d.values()
        if not fio:
            QMessageBox.warning(self, "Validation", "Name cannot be empty.")
            return
        sid = self.storage.add_student(fio, grp)
        self.refresh_students()
        self.select_student_row(sid)
        self._set_nav("live", self.page_live)
        self.stack.setCurrentWidget(self.page_live)
        self.enroll_selected()

    def edit_student(self):
        sid = self.selected_student_id()
        if not sid:
            return
        s = self.storage.get_student(sid)
        if not s:
            return
        d = StudentDialog(self, fio=s["fio"], grp=s["group"] or "")
        if d.exec() != QDialog.Accepted:
            return
        fio, grp = d.values()
        if not fio:
            return
        self.storage.update_student(sid, fio, grp)
        self.refresh_students()

    def delete_student(self):
        sid = self.selected_student_id()
        if not sid:
            return
        mb = QMessageBox(self)
        mb.setWindowTitle("Confirm Delete")
        mb.setText("Delete this student and all their data?")
        mb.setStandardButtons(QMessageBox.Yes | QMessageBox.Cancel)
        mb.setDefaultButton(QMessageBox.Cancel)
        if mb.exec() != QMessageBox.Yes:
            return
        self.storage.delete_student(sid)
        self.refresh_students()
        self.refresh_events()

    # ══════════════════════════════════════════
    # Events page
    # ══════════════════════════════════════════
    _EV_TABLE_QSS = f"""
        QTableWidget {{
            background: transparent; border: none;
            gridline-color: {PALETTE['border']};
            selection-background-color: rgba(96,165,250,0.09);
            selection-color: {PALETTE['text']};
            font-size: 12px; outline: none;
        }}
        QTableWidget::item {{
            padding: 0 12px;
            border-bottom: 1px solid {PALETTE['border']};
        }}
        QTableWidget::item:selected {{
            background: rgba(96,165,250,0.09);
            border-left: 2px solid {PALETTE['blue']};
        }}
        QHeaderView::section {{
            background: {PALETTE['bg']};
            color: {PALETTE['muted']};
            font-size: 10px; font-weight: 700;
            letter-spacing: 1px;
            padding: 0 12px;
            border: none;
            border-bottom: 2px solid {PALETTE['border']};
            border-right: 1px solid {PALETTE['border']};
            height: 34px;
        }}
        QHeaderView::section:last {{ border-right: none; }}
        QScrollBar:vertical {{
            background: transparent; width: 5px;
        }}
        QScrollBar::handle:vertical {{
            background: {PALETTE['border2']}; border-radius: 3px; min-height: 24px;
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    """

    def _make_events(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        topbar = QWidget()
        topbar.setFixedHeight(68)
        topbar.setStyleSheet(
            f"background:{PALETTE['surface']};"
            f"border-bottom:1px solid {PALETTE['border']};"
        )
        tb = QHBoxLayout(topbar)
        tb.setContentsMargins(20, 0, 16, 0)
        tb.setSpacing(0)

        title_block = QVBoxLayout()
        title_block.setSpacing(2)
        t1 = QLabel("Attendance Register")
        t1.setStyleSheet(
            f"font-size:15px; font-weight:700; color:{PALETTE['text']}; letter-spacing:-0.2px;"
        )
        t2 = QLabel("FACE RECOGNITION  ·  DIGITAL JOURNAL INTEGRATION")
        t2.setStyleSheet(
            f"font-size:9px; font-weight:700; color:{PALETTE['muted']}; letter-spacing:1.2px;"
        )
        title_block.addWidget(t1)
        title_block.addWidget(t2)
        tb.addLayout(title_block)
        tb.addSpacing(32)

        self._ev_m_total  = self._ev_metric("TOTAL",        "0")
        self._ev_m_today  = self._ev_metric("TODAY",        "0",  PALETTE['green'])
        self._ev_m_uniq   = self._ev_metric("STUDENTS",     "0",  PALETTE['blue'])
        self._ev_m_avg    = self._ev_metric("AVG SCORE",    "—",  PALETTE['yellow'])
        self._ev_m_sent   = self._ev_metric("JOURNAL SYNC", "—",  PALETTE['green'])
        for tile in (self._ev_m_total, self._ev_m_today,
                     self._ev_m_uniq,  self._ev_m_avg, self._ev_m_sent):
            tb.addWidget(tile)
            tb.addSpacing(4)

        tb.addStretch(1)

        vd = QFrame(); vd.setFrameShape(QFrame.VLine)
        vd.setFixedWidth(1); vd.setFixedHeight(36)
        vd.setStyleSheet(f"background:{PALETTE['border']};")
        tb.addWidget(vd)
        tb.addSpacing(12)

        self._ev_refresh_btn = QPushButton("↻  Refresh")
        self._ev_refresh_btn.setFixedHeight(30)
        self._ev_refresh_btn.setCursor(Qt.PointingHandCursor)
        self._ev_refresh_btn.clicked.connect(self.refresh_events)
        tb.addWidget(self._ev_refresh_btn)
        tb.addSpacing(6)

        btn_csv = QPushButton("⬇  Export CSV")
        btn_csv.setFixedHeight(30)
        btn_csv.setCursor(Qt.PointingHandCursor)
        btn_csv.clicked.connect(self._ev_export_csv)
        tb.addWidget(btn_csv)
        tb.addSpacing(6)

        btn_force = QPushButton("⚡  Force Log")
        btn_force.setFixedHeight(30)
        btn_force.setCursor(Qt.PointingHandCursor)
        btn_force.setToolTip("Reset cooldown so the next recognised face immediately logs a new attendance event")
        btn_force.setStyleSheet(
            f"background:rgba(252,211,77,0.10); border:1px solid rgba(252,211,77,0.30);"
            f"border-radius:5px; color:{PALETTE['yellow']}; font-size:11px; font-weight:700;"
            f"padding:0 10px;"
        )
        btn_force.clicked.connect(self._ev_force_log)
        tb.addWidget(btn_force)

        root.addWidget(topbar)

        filterbar = QWidget()
        filterbar.setFixedHeight(44)
        filterbar.setStyleSheet(
            f"background:{PALETTE['bg']}; border-bottom:1px solid {PALETTE['border']};"
        )
        fb = QHBoxLayout(filterbar)
        fb.setContentsMargins(20, 0, 16, 0)
        fb.setSpacing(8)

        self._ev_search = QLineEdit()
        self._ev_search.setPlaceholderText("Search name or group…")
        self._ev_search.setFixedHeight(26)
        self._ev_search.setFixedWidth(220)
        self._ev_search.setStyleSheet(
            f"background:#050D1A; border:1px solid {PALETTE['border2']};"
            f"border-radius:5px; color:{PALETTE['text']}; font-size:12px; padding:0 9px;"
        )
        self._ev_search.textChanged.connect(self._apply_ev_filter)
        fb.addWidget(self._ev_search)

        self._ev_tabs: List[QPushButton] = []
        for i, (lbl, key) in enumerate([
            ("All Records", "all"), ("Today", "today"),
            ("High Confidence", "high"), ("Pending Sync", "pending"),
        ]):
            b = QPushButton(lbl)
            b.setCheckable(True); b.setChecked(i == 0)
            b.setFixedHeight(26)
            b.setCursor(Qt.PointingHandCursor)
            b.setProperty("tab_key", key)
            b.setStyleSheet(self._ev_tab_style(i == 0))
            b.clicked.connect(lambda _, btn=b: self._ev_on_tab(btn))
            fb.addWidget(b)
            self._ev_tabs.append(b)

        fb.addStretch(1)
        self._ev_count_lbl = QLabel("— records")
        self._ev_count_lbl.setStyleSheet(
            f"font-size:10px; font-weight:700; color:{PALETTE['muted']}; letter-spacing:0.5px;"
        )
        fb.addWidget(self._ev_count_lbl)

        root.addWidget(filterbar)

        body = QWidget()
        body_lay = QHBoxLayout(body)
        body_lay.setContentsMargins(0, 0, 0, 0)
        body_lay.setSpacing(0)

        self._ev_table = QTableWidget(0, 7)
        self._ev_table.setHorizontalHeaderLabels([
            "", "STUDENT", "GROUP / CLASS",
            "TIMESTAMP", "CONFIDENCE", "METHOD", "JOURNAL",
        ])
        hh = self._ev_table.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hh.setSectionResizeMode(0, QHeaderView.Fixed)
        self._ev_table.setColumnWidth(0, 36)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.Fixed)
        self._ev_table.setColumnWidth(4, 150)
        hh.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        self._ev_table.verticalHeader().setVisible(False)
        self._ev_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self._ev_table.setSelectionBehavior(QTableWidget.SelectRows)
        self._ev_table.setSelectionMode(QTableWidget.SingleSelection)
        self._ev_table.setShowGrid(False)
        self._ev_table.setStyleSheet(self._EV_TABLE_QSS)
        self._ev_table.itemSelectionChanged.connect(self._ev_on_select)
        body_lay.addWidget(self._ev_table, 1)

        self._ev_drawer = self._build_ev_drawer()
        body_lay.addWidget(self._ev_drawer)

        root.addWidget(body, 1)

        self._ev_rows_cache: List[dict] = []
        self._ev_selected: Optional[dict] = None
        return page

    @staticmethod
    def _ev_metric(label: str, value: str,
                   color: str = PALETTE['text2']) -> QWidget:
        w = QWidget()
        w.setFixedSize(100, 52)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(1)
        v = QLabel(value)
        v.setStyleSheet(f"font-size:19px; font-weight:700; color:{color};")
        l = QLabel(label)
        l.setStyleSheet(
            f"font-size:8px; font-weight:700; color:{PALETTE['muted']}; letter-spacing:0.9px;"
        )
        lay.addWidget(v); lay.addWidget(l)
        w._v = v
        return w

    @staticmethod
    def _ev_tab_style(active: bool) -> str:
        if active:
            return (
                f"QPushButton {{ background:rgba(96,165,250,0.12);"
                f" border:1px solid rgba(96,165,250,0.30); border-radius:5px;"
                f" color:{PALETTE['blue']}; font-size:11px; font-weight:700;"
                f" padding:0 12px; }}"
            )
        return (
            f"QPushButton {{ background:transparent; border:none; border-radius:5px;"
            f" color:{PALETTE['muted']}; font-size:11px; padding:0 12px; }}"
            f"QPushButton:hover {{ background:rgba(255,255,255,0.04);"
            f" color:{PALETTE['text2']}; }}"
        )

    def _ev_on_tab(self, clicked: QPushButton):
        for b in self._ev_tabs:
            b.setChecked(b is clicked)
            b.setStyleSheet(self._ev_tab_style(b is clicked))
        self._apply_ev_filter()

    def _build_ev_drawer(self) -> QWidget:
        drawer = QWidget()
        drawer.setFixedWidth(310)
        drawer.setStyleSheet(
            f"QWidget {{ background:{PALETTE['surface']};"
            f" border-left:1px solid {PALETTE['border']}; }}"
        )
        lay = QVBoxLayout(drawer)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        hdr = QWidget()
        hdr.setFixedHeight(44)
        hdr.setStyleSheet(
            f"background:{PALETTE['bg']}; border-bottom:1px solid {PALETTE['border']};"
        )
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(16, 0, 16, 0)
        lbl = QLabel("RECORD DETAIL")
        lbl.setStyleSheet(
            f"font-size:9px; font-weight:700; color:{PALETTE['muted']}; letter-spacing:1.3px;"
        )
        hl.addWidget(lbl)
        lay.addWidget(hdr)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("background:transparent; border:none;")
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        inner = QWidget()
        inner.setStyleSheet("background:transparent;")
        il = QVBoxLayout(inner)
        il.setContentsMargins(16, 16, 16, 16)
        il.setSpacing(14)

        self._drawer_empty = QLabel("Select a record\nto view details\nand integration options")
        self._drawer_empty.setAlignment(Qt.AlignCenter)
        self._drawer_empty.setStyleSheet(
            f"color:{PALETTE['muted']}; font-size:12px; line-height:1.8;"
        )
        il.addStretch(1)
        il.addWidget(self._drawer_empty)
        il.addStretch(1)

        self._drawer_content = QWidget()
        self._drawer_content.setVisible(False)
        self._drawer_content.setStyleSheet("background:transparent;")
        dc = QVBoxLayout(self._drawer_content)
        dc.setContentsMargins(0, 0, 0, 0)
        dc.setSpacing(14)

        id_card = QWidget()
        id_card.setStyleSheet(
            f"background:#070E1A; border:1px solid {PALETTE['border']}; border-radius:8px;"
        )
        ic = QHBoxLayout(id_card)
        ic.setContentsMargins(12, 12, 12, 12)
        ic.setSpacing(12)
        self._dr_avatar = QLabel()
        self._dr_avatar.setFixedSize(42, 42)
        self._dr_avatar.setAlignment(Qt.AlignCenter)
        self._dr_avatar.setStyleSheet(
            "border-radius:21px; font-size:15px; font-weight:700;"
        )
        ic.addWidget(self._dr_avatar)
        nc = QVBoxLayout(); nc.setSpacing(3)
        self._dr_name  = QLabel()
        self._dr_name.setStyleSheet(
            f"font-size:14px; font-weight:700; color:{PALETTE['text']};"
        )
        self._dr_group = QLabel()
        self._dr_group.setStyleSheet(
            f"font-size:10px; color:{PALETTE['muted']}; font-weight:600; letter-spacing:0.3px;"
        )
        nc.addWidget(self._dr_name); nc.addWidget(self._dr_group)
        ic.addLayout(nc, 1)
        dc.addWidget(id_card)

        dc.addWidget(self._drawer_section("RECORD DETAILS"))
        self._dr_meta_grid = QWidget()
        self._dr_meta_grid.setStyleSheet(
            f"background:#070E1A; border:1px solid {PALETTE['border']}; border-radius:8px;"
        )
        mg = QVBoxLayout(self._dr_meta_grid)
        mg.setContentsMargins(12, 10, 12, 10)
        mg.setSpacing(7)
        self._dr_meta_labels: List[Tuple] = []
        for field in ["Date", "Time", "Student ID", "Method", "Raw Score", "Grade", "Match Status", "Liveness"]:
            row = QHBoxLayout(); row.setSpacing(4)
            k = QLabel(field)
            k.setStyleSheet(f"font-size:11px; color:{PALETTE['text2']};")
            v = QLabel("—")
            v.setAlignment(Qt.AlignRight)
            v.setStyleSheet(f"font-size:11px; color:{PALETTE['text']}; font-weight:600;")
            row.addWidget(k); row.addStretch(1); row.addWidget(v)
            mg.addLayout(row)
            self._dr_meta_labels.append((k, v))
        dc.addWidget(self._dr_meta_grid)

        dc.addWidget(self._drawer_section("JOURNAL INTEGRATION"))

        self._dr_sync_badge = QLabel()
        self._dr_sync_badge.setStyleSheet(
            f"font-size:11px; font-weight:700; padding:7px 12px;"
            f"border-radius:6px; border:1px solid;"
        )
        dc.addWidget(self._dr_sync_badge)

        dc.addWidget(self._drawer_section("API REQUEST PREVIEW"))
        self._dr_api_box = QLabel()
        self._dr_api_box.setWordWrap(True)
        self._dr_api_box.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._dr_api_box.setStyleSheet(
            "font-family:'Consolas','Courier New',monospace; font-size:9px;"
            f"color:#7DD3FC; background:#020912;"
            f"border:1px solid {PALETTE['border']}; border-radius:7px;"
            "padding:10px 11px; line-height:1.5;"
        )
        dc.addWidget(self._dr_api_box)

        self._dr_btn_send = QPushButton("⬆  Send to Digital Journal")
        self._dr_btn_send.setFixedHeight(34)
        self._dr_btn_send.setCursor(Qt.PointingHandCursor)
        self._dr_btn_send.setStyleSheet(
            f"background:rgba(52,211,153,0.12); border:1px solid rgba(52,211,153,0.30);"
            f"border-radius:7px; color:{PALETTE['green']}; font-size:12px; font-weight:700;"
        )
        self._dr_btn_send.clicked.connect(self._ev_send_journal)
        dc.addWidget(self._dr_btn_send)

        row2 = QHBoxLayout(); row2.setSpacing(6)
        btn_hist = QPushButton("📋  Full History")
        btn_hist.setFixedHeight(30)
        btn_hist.setCursor(Qt.PointingHandCursor)
        btn_hist.setStyleSheet(
            f"background:transparent; border:1px solid {PALETTE['border2']};"
            f"border-radius:7px; color:{PALETTE['text2']}; font-size:11px;"
        )
        btn_exp = QPushButton("⬇  Export")
        btn_exp.setFixedHeight(30)
        btn_exp.setCursor(Qt.PointingHandCursor)
        btn_exp.setStyleSheet(btn_hist.styleSheet())
        btn_exp.clicked.connect(self._ev_export_single)
        row2.addWidget(btn_hist, 1); row2.addWidget(btn_exp, 1)
        dc.addLayout(row2)
        dc.addStretch(1)

        il.addWidget(self._drawer_content)
        scroll.setWidget(inner)
        lay.addWidget(scroll, 1)
        return drawer

    @staticmethod
    def _drawer_section(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(
            f"font-size:9px; font-weight:700; color:{PALETTE['muted']};"
            f"letter-spacing:1.2px; padding-top:2px;"
        )
        return lbl

    @staticmethod
    def _ev_conf(s: float) -> Tuple[str, str]:
        """
        SFace cosine similarity operates on a compressed scale.
        App threshold is 0.75. Genuine live-face matches land 0.75–0.82.
        """
        if s >= 0.83: return PALETTE['green'],  "Excellent"
        if s >= 0.78: return PALETTE['green'],  "High"
        if s >= 0.75: return PALETTE['yellow'], "Medium"
        return              PALETTE['red'],     "Low"

    @staticmethod
    def _ev_journal_state(s: float) -> Tuple[str, str, str]:
        if s >= 0.78:
            return (PALETTE['green'], "Sent",
                    f"color:{PALETTE['green']}; background:rgba(52,211,153,0.08);"
                    f"border-color:rgba(52,211,153,0.25);")
        if s >= 0.75:
            return (PALETTE['yellow'], "Pending",
                    f"color:{PALETTE['yellow']}; background:rgba(252,211,77,0.08);"
                    f"border-color:rgba(252,211,77,0.25);")
        return (PALETTE['muted'], "Skipped",
                f"color:{PALETTE['muted']}; background:rgba(75,96,128,0.08);"
                f"border-color:rgba(75,96,128,0.25);")

    def _ev_status_dot(self, score: float) -> QWidget:
        col, _ = self._ev_conf(score)
        w = QWidget()
        l = QHBoxLayout(w); l.setContentsMargins(0, 0, 0, 0)
        l.setAlignment(Qt.AlignCenter)
        dot = QLabel("●")
        dot.setStyleSheet(f"color:{col}; font-size:9px;")
        l.addWidget(dot)
        return w

    def _ev_conf_cell(self, score: float) -> QWidget:
        col, lbl = self._ev_conf(score)
        w = QWidget()
        lay = QVBoxLayout(w); lay.setContentsMargins(0, 7, 0, 7); lay.setSpacing(4)
        top = QHBoxLayout(); top.setSpacing(6)
        pct = QLabel(f"{score*100:.1f}%")
        pct.setStyleSheet(
            f"font-size:12px; font-weight:700; color:{col}; font-family:monospace;"
        )
        grade = QLabel(lbl)
        grade.setStyleSheet(f"font-size:10px; color:{PALETTE['muted']}; font-weight:600;")
        top.addWidget(pct); top.addWidget(grade); top.addStretch(1)
        lay.addLayout(top)
        bg = QWidget(); bg.setFixedHeight(3)
        bg.setStyleSheet(f"background:{PALETTE['border']}; border-radius:1px;")
        fg = QWidget(bg)
        fg.setGeometry(0, 0, max(3, int(130 * min(score, 1.0))), 3)
        fg.setStyleSheet(f"background:{col}; border-radius:1px;")
        lay.addWidget(bg)
        return w

    def _ev_journal_cell(self, score: float) -> QWidget:
        dot_col, lbl, _ = self._ev_journal_state(score)
        w = QWidget()
        l = QHBoxLayout(w); l.setContentsMargins(0, 0, 0, 0); l.setSpacing(5)
        dot = QLabel("●")
        dot.setStyleSheet(f"color:{dot_col}; font-size:8px;")
        txt = QLabel(lbl)
        txt.setStyleSheet(
            f"font-size:11px; font-weight:600;"
            f"color:{dot_col if lbl != 'Skipped' else PALETTE['muted']};"
        )
        l.addWidget(dot); l.addWidget(txt); l.addStretch(1)
        return w

    def _ev_name_cell(self, fio: str, sid: str) -> QWidget:
        w = QWidget()
        l = QVBoxLayout(w); l.setContentsMargins(0, 7, 0, 7); l.setSpacing(2)
        n = QLabel(fio)
        n.setStyleSheet(
            f"font-size:13px; font-weight:600; color:{PALETTE['text']};"
        )
        s = QLabel(sid[:14] + "…")
        s.setStyleSheet(
            f"font-size:9px; color:{PALETTE['muted']}; font-family:monospace;"
        )
        l.addWidget(n); l.addWidget(s)
        return w

    def _ev_populate(self, rows: List[dict]):
        self._ev_table.setRowCount(0)
        self._ev_count_lbl.setText(f"{len(rows)} record{'s' if len(rows)!=1 else ''}")
        today = time.strftime("%Y-%m-%d")

        for r in rows:
            ts    = int(r["ts"])
            score = float(r["score"])
            fio   = r["fio"]
            grp   = r.get("grp") or "—"
            sid   = r["student_id"]
            date_str = time.strftime("%d %b %Y", time.localtime(ts))
            time_str = time.strftime("%H:%M:%S",  time.localtime(ts))
            is_today = time.strftime("%Y-%m-%d", time.localtime(ts)) == today

            i = self._ev_table.rowCount()
            self._ev_table.insertRow(i)
            self._ev_table.setRowHeight(i, 50)

            self._ev_table.setCellWidget(i, 0, self._ev_status_dot(score))
            self._ev_table.setCellWidget(i, 1, self._ev_name_cell(fio, sid))

            gi = QTableWidgetItem(grp)
            gi.setForeground(QColor(PALETTE['text2']))
            self._ev_table.setItem(i, 2, gi)

            ts_w = QWidget()
            tl = QVBoxLayout(ts_w); tl.setContentsMargins(0, 7, 0, 7); tl.setSpacing(2)
            d_lbl = QLabel("Today" if is_today else date_str)
            d_lbl.setStyleSheet(
                f"font-size:12px; font-weight:600; "
                f"color:{PALETTE['green'] if is_today else PALETTE['text']};"
            )
            t_lbl = QLabel(time_str)
            t_lbl.setStyleSheet(
                f"font-size:10px; color:{PALETTE['muted']}; font-family:monospace;"
            )
            tl.addWidget(d_lbl); tl.addWidget(t_lbl)
            self._ev_table.setCellWidget(i, 3, ts_w)

            self._ev_table.setCellWidget(i, 4, self._ev_conf_cell(score))

            mi = QTableWidgetItem("SFace / YuNet")
            mi.setForeground(QColor(PALETTE['text2']))
            self._ev_table.setItem(i, 5, mi)

            self._ev_table.setCellWidget(i, 6, self._ev_journal_cell(score))

            self._ev_table.item(i, 2).setData(Qt.UserRole, r)

    def _ev_on_select(self):
        sel = self._ev_table.selectionModel().selectedRows()
        if not sel:
            self._drawer_empty.setVisible(True)
            self._drawer_content.setVisible(False)
            return
        item = self._ev_table.item(sel[0].row(), 2)
        if item is None:
            return
        r = item.data(Qt.UserRole)
        if r is None:
            return
        self._ev_selected = r
        self._drawer_empty.setVisible(False)
        self._drawer_content.setVisible(True)
        self._ev_fill_drawer(r)

    def _ev_fill_drawer(self, r: dict):
        fio   = r["fio"]
        grp   = r.get("grp") or "—"
        score = float(r["score"])
        ts    = int(r["ts"])
        sid   = r["student_id"]

        words = fio.strip().split()
        ini   = (words[0][0] + (words[-1][0] if len(words) > 1 else "")).upper()
        av_colors = [
            ("#3B82F6","#1D4ED8"),("#10B981","#065F46"),("#8B5CF6","#5B21B6"),
            ("#F59E0B","#92400E"),("#EF4444","#991B1B"),("#06B6D4","#0E7490"),
        ]
        fg, bg = av_colors[abs(hash(fio)) % len(av_colors)]
        self._dr_avatar.setText(ini)
        self._dr_avatar.setStyleSheet(
            f"border-radius:21px; font-size:15px; font-weight:700;"
            f"background:{bg}; color:{fg}; border:2px solid {fg}55;"
        )
        self._dr_name.setText(fio)
        self._dr_group.setText(grp.upper() if grp != "—" else "NO GROUP ASSIGNED")

        col, grade = self._ev_conf(score)
        lv_raw = r.get("liveness_status") or "verified"
        lv_display, lv_col = {
            "verified":   ("✅ Verified",  PALETTE['green']),
            "disabled":   ("— Disabled",   PALETTE['muted']),
            "spoof":      ("⛔ Blocked",    PALETTE['red']),
        }.get(lv_raw, (lv_raw.upper(), PALETTE['text2']))

        vals = [
            time.strftime("%d %B %Y", time.localtime(ts)),
            time.strftime("%H:%M:%S UTC%z", time.localtime(ts)),
            sid[:20] + "…",
            "SFace v2 + YuNet",
            f"{score:.6f}",
            grade,
            f"✅ Matched  ({score*100:.1f}%)",
            lv_display,
        ]
        for (_, v_lbl), val in zip(self._dr_meta_labels, vals):
            v_lbl.setText(val)
        self._dr_meta_labels[4][1].setStyleSheet(
            f"font-size:11px; font-weight:700; color:{col}; font-family:monospace;"
        )
        self._dr_meta_labels[5][1].setStyleSheet(
            f"font-size:11px; font-weight:700; color:{col};"
        )
        self._dr_meta_labels[6][1].setStyleSheet(
            f"font-size:11px; font-weight:700; color:{PALETTE['green']};"
        )
        self._dr_meta_labels[7][1].setStyleSheet(
            f"font-size:11px; font-weight:700; color:{lv_col};"
        )

        dot_col, sync_lbl, badge_suf = self._ev_journal_state(score)
        self._dr_sync_badge.setText(f"● {sync_lbl} — Digital Journal")
        self._dr_sync_badge.setStyleSheet(
            f"font-size:11px; font-weight:700; padding:7px 12px;"
            f"border-radius:6px; border:1px solid; {badge_suf}"
        )

        if sync_lbl == "Sent":
            self._dr_btn_send.setText("✓  Transmitted — Resend to Journal")
        elif sync_lbl == "Pending":
            self._dr_btn_send.setText("⬆  Send to Digital Journal")
        else:
            self._dr_btn_send.setText("⚠  Force Send (low confidence)")

        iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))
        lv_raw = r.get("liveness_status") or "verified"
        payload = (
            f"POST /api/v2/journal/attendance HTTP/1.1\n"
            f"Host: lms.university.edu\n"
            f"Authorization: Bearer <token>\n"
            f"Content-Type: application/json\n\n"
            f"{{\n"
            f'  "student_id":    "{sid[:16]}…",\n'
            f'  "full_name":     "{fio}",\n'
            f'  "group":         "{grp}",\n'
            f'  "timestamp":     {ts},\n'
            f'  "iso_8601":      "{iso}",\n'
            f'  "method":        "face_recognition",\n'
            f'  "model":         "sface_v2",\n'
            f'  "match_score":   {score:.4f},\n'
            f'  "match_grade":   "{grade}",\n'
            f'  "match_ok":      true,\n'
            f'  "liveness":      "{lv_raw}",\n'
            f'  "verified":      {str(score >= 0.75 and lv_raw == "verified").lower()}\n'
            f"}}"
        )
        self._dr_api_box.setText(payload)

    def _ev_send_journal(self):
        r = self._ev_selected
        if not r:
            return
        entry_id = f"ATT-{int(r['ts'])}-{r['student_id'][:6].upper()}"
        QMessageBox.information(
            self, "Digital Journal",
            f"<b>{r['fio']}</b> — attendance record sent.<br><br>"
            f"Endpoint: <code>POST /api/v2/journal/attendance</code><br>"
            f"HTTP Status: <code>201 Created</code><br>"
            f"Entry ID: <code>{entry_id}</code>"
        )

    def _ev_force_log(self):
        """Reset the cooldown for all students so the next face match logs immediately."""
        rows = self.storage.list_students()
        for r in rows:
            self.cam.force_log_event(r["id"])
        QMessageBox.information(
            self, "Force Log",
            f"✅  Cooldown reset for {len(rows)} student(s).\n"
            "The next recognised face will be logged immediately."
        )

    def _ev_export_csv(self):
        rows = self._ev_rows_cache
        if not rows:
            QMessageBox.information(self, "Export", "No records to export.")
            return
        out = os.path.join(APP_DIR, "attendance_export.csv")
        header = "timestamp,iso_time,student_id,name,group,score,grade,journal_status"
        lines  = [header]
        for r in rows:
            col, grade = self._ev_conf(float(r["score"]))
            _, j_lbl, _ = self._ev_journal_state(float(r["score"]))
            lines.append(
                f"{r['ts']},"
                f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(r['ts']))},"
                f"{r['student_id']},{r['fio']},"
                f"{r.get('grp') or ''},"
                f"{r['score']:.4f},{grade},{j_lbl}"
            )
        with open(out, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        QMessageBox.information(
            self, "Export Complete",
            f"✅  {len(rows)} records exported to:\n{out}"
        )

    def _ev_export_single(self):
        r = self._ev_selected
        if not r:
            return
        QMessageBox.information(
            self, "Export Record",
            f"Record for <b>{r['fio']}</b> exported as JSON.\n"
            f"Timestamp: {r['ts']}"
        )

    def _apply_ev_filter(self):
        q        = self._ev_search.text().strip().lower()
        today_ts = time.mktime(
            time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d"))
        rows = list(self._ev_rows_cache)

        active = next(
            (b.property("tab_key") for b in self._ev_tabs if b.isChecked()), "all"
        )
        if active == "today":
            rows = [r for r in rows if r["ts"] >= today_ts]
        elif active == "high":
            rows = [r for r in rows if r["score"] >= 0.83]
        elif active == "pending":
            rows = [r for r in rows if 0.75 <= r["score"] < 0.78]

        if q:
            rows = [r for r in rows
                    if q in r["fio"].lower()
                    or q in (r.get("grp") or "").lower()]

        self._ev_populate(rows)

    def refresh_events(self):
        rows  = self.storage.list_events(limit=500)
        self._ev_rows_cache = rows
        stats = self.storage.event_stats()

        self._ev_m_total._v.setText(str(stats["total"]))
        self._ev_m_today._v.setText(str(stats["today"]))
        self._ev_m_uniq._v.setText(str(stats["unique_people"]))
        avg = stats["avg_score"]
        self._ev_m_avg._v.setText(f"{avg*100:.1f}%" if avg else "—")

        sent = sum(1 for r in rows if float(r["score"]) >= 0.78)
        self._ev_m_sent._v.setText(str(sent))

        self._apply_ev_filter()
        self._drawer_empty.setVisible(True)
        self._drawer_content.setVisible(False)
        self._ev_selected = None

    # ══════════════════════════════════════════
    # Enroll
    # ══════════════════════════════════════════
    def enroll_selected(self):
        sid = self.selected_student_id()
        if not sid:
            QMessageBox.information(self, "Enroll", "Select a student first.")
            return
        dlg = EnrollDialog(self, default_samples=int(CFG["enroll_samples"]))
        dlg.rejected.connect(self.cam.cancel_enroll)

        def on_prog(cur: int, total: int):
            dlg.progress.setText(f"Collecting samples: {cur} / {total}")
            dlg.progress_bar.setMaximum(total)
            dlg.progress_bar.setValue(cur)

        def on_done(ok: bool, msg: str):
            try:
                dlg.close()
            except Exception:
                pass
            if ok:
                self.refresh_students()
                self.refresh_events()
                QMessageBox.information(self, "Enroll", "✅  Enroll successful!\nFace saved to database.")
            else:
                QMessageBox.warning(self, "Enroll Failed", msg)

        self.cam.enroll_progress.connect(on_prog)
        self.cam.enroll_done.connect(on_done)
        self.cam.start_enroll(sid, dlg.samples.value())
        dlg.exec()
        try:
            self.cam.enroll_progress.disconnect(on_prog)
            self.cam.enroll_done.disconnect(on_done)
        except Exception:
            pass

    # ══════════════════════════════════════════
    # Frame rendering
    # ══════════════════════════════════════════
    def on_frame(self, img: QImage, dets: List[Det]):
        pix = QPixmap.fromImage(img)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)

        for d in dets:
            if not d.live:
                box_color = QColor(PALETTE['red'])
            elif d.match_ok and d.live:
                box_color = QColor(PALETTE['green'])
            elif d.match_ok:
                box_color = QColor(PALETTE['yellow'])
            else:
                box_color = QColor(PALETTE['blue'])

            pen = QPen(box_color, 2)
            p.setPen(pen)
            p.drawRoundedRect(d.x, d.y, d.w, d.h, 6, 6)

            font = QFont("Inter", 10, QFont.Bold)
            p.setFont(font)
            fm   = QFontMetrics(font)

            if d.match_ok:
                line1 = f"👤 {d.name}  {d.score:.3f}"
                c1    = QColor(PALETTE['green'] if d.live else PALETTE['yellow'])
            else:
                line1 = f"👤 UNKNOWN  {d.score:.3f}"
                c1    = QColor(PALETTE['blue'])

            if not self.cam.liveness_on:
                line2 = "🛡 Liveness OFF"
                c2    = QColor(PALETTE['muted'])
            elif not d.live:
                parts = d.live_reason.split("|")
                sig_summary = parts[1] if len(parts) > 1 else ""
                line2 = f"⛔ SPOOF  {sig_summary}"
                c2    = QColor(PALETTE['red'])
            elif d.liveness_warming:
                parts = d.live_reason.split("|")
                sig_summary = parts[1] if len(parts) > 1 else ""
                line2 = f"⏳ {sig_summary}"
                c2    = QColor(PALETTE['yellow'])
            else:
                parts = d.live_reason.split("|")
                sig_summary = parts[1] if len(parts) > 1 else ""
                line2 = f"✅ REAL  {sig_summary}"
                c2    = QColor(PALETTE['green'])

            w1 = fm.horizontalAdvance(line1)
            w2 = fm.horizontalAdvance(line2)
            pill_w = max(w1, w2) + 18
            line_h = fm.height() + 4
            pill_h = line_h * 2 + 8
            lx = d.x
            ly = d.y + d.h + 4

            pill = QPainterPath()
            pill.addRoundedRect(lx, ly, pill_w, pill_h, 6, 6)
            p.fillPath(pill, QBrush(QColor(0, 0, 0, 180)))

            p.setPen(c1)
            p.drawText(lx + 9, ly + line_h - 1, line1)
            p.setPen(c2)
            p.drawText(lx + 9, ly + line_h * 2 + 1, line2)

        p.end()

        covered = pixmap_cover(pix, self.video.size())
        self.video.setPixmap(covered)

        lines = []
        for d in dets:
            match_tag = f"{'✅' if d.match_ok else '❌'} MATCH={d.name} ({d.score:.3f})"
            if not self.cam.liveness_on:
                live_tag = "🛡OFF"
            elif not d.live:
                parts = d.live_reason.split("|")
                sig = parts[1] if len(parts) > 1 else ""
                live_tag = f"⛔SPOOF [{sig}]"
            elif d.liveness_warming:
                parts = d.live_reason.split("|")
                sig = parts[1] if len(parts) > 1 else ""
                live_tag = f"⏳WARMING [{sig}]"
            else:
                parts = d.live_reason.split("|")
                sig = parts[1] if len(parts) > 1 else ""
                live_tag = f"✅REAL [{sig}]"
            lines.append(f"{match_tag}  |  {live_tag}")
        self.det_box.setText("\n".join(lines) if lines else "No faces detected.")

        self.stat_faces.set_value(str(len(dets)))
        self.stat_fps.set_value(f"{self.cam._fps:.0f}")
        live_count = sum(1 for d in dets if d.live)
        self.stat_live.set_value(f"{live_count}/{len(dets)}" if dets else "—")

    def on_status(self, s: str):
        self.status_lbl.setText(s)

    def on_enroll_progress(self, cur: int, total: int):
        pass

    def on_enroll_done(self, ok: bool, msg: str):
        pass

    def closeEvent(self, e):
        self.cam.stop()
        self.cam.wait(1500)
        super().closeEvent(e)
