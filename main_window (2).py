import os
import subprocess
import csv
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal, QStandardPaths, QDir, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QFileDialog, QLineEdit, QTableWidget, QTableWidgetItem, QHeaderView,
    QProgressBar, QMessageBox, QComboBox, QTabWidget, QAbstractItemView,
    QListWidget, QListWidgetItem, QFrame, QSplitter, QTextBrowser,
    QPlainTextEdit, QCheckBox, QSizePolicy, QDialog, QSpinBox, QFormLayout
)

from core.scanner import scan_folder, collect_search_results
from database.database import search, stats, get_sources
from core.windows_activity import search_windows_activity


STYLE = """
QMainWindow, QWidget { background:#111923; color:#e7eef7; font-size:13px; }
QWidget#sidebar { background:#0d151f; border-right:1px solid #263647; }
QLabel#appTitle { color:#f1f7ff; font-size:20px; font-weight:700; }
QLabel#subTitle, QLabel#muted { color:#91a4b8; }
QLabel#sectionTitle { color:#f2f7fc; font-size:16px; font-weight:700; }
QLabel#metricValue { color:#48d5e8; font-size:22px; font-weight:700; }
QFrame#panel, QFrame#metricCard { background:#172331; border:1px solid #2b4053; border-radius:11px; }
QLineEdit, QComboBox, QPlainTextEdit {
  background:#0e1925; border:1px solid #344c61; border-radius:7px;
  padding:9px; color:#f0f6fc; selection-background-color:#087da4;
}
QLineEdit:focus, QComboBox:focus { border:1px solid #23c6e4; }
QPushButton {
  background:#087fa8; border:1px solid #159fc5; border-radius:7px;
  padding:9px 13px; color:white; font-weight:600;
}
QPushButton:hover { background:#0999c5; }
QPushButton:disabled { background:#263746; color:#74889a; border-color:#344655; }
QPushButton#secondary { background:#1b2a39; border:1px solid #3b5368; }
QPushButton#secondary:hover { background:#263b50; }
QPushButton#danger { background:#44252c; border:1px solid #c4515e; color:#ff9ba5; }
QPushButton#nav { text-align:left; background:transparent; border:0; padding:11px 12px; color:#b7c6d5; }
QPushButton#nav:checked { background:#123b52; color:#6ee5f5; border-left:3px solid #18c8e5; }
QListWidget { background:#101c29; border:1px solid #30475b; border-radius:8px; padding:4px; }
QListWidget::item { padding:5px; border-radius:4px; }
QListWidget::item:selected { background:#17465b; }
QTableWidget { background:#101b27; alternate-background-color:#162433; gridline-color:#26394b; border:1px solid #30465a; border-radius:8px; }
QHeaderView::section { background:#1c2d3e; color:#bcd0e1; padding:8px; border:0; font-weight:600; }
QProgressBar { background:#0d1924; border:1px solid #30475b; border-radius:7px; min-height:16px; text-align:center; color:#eafaff; }
QProgressBar::chunk { background:#13b9d9; border-radius:6px; }
QTabWidget::pane { border:1px solid #30465a; border-radius:8px; }
QTabBar::tab { background:#172331; color:#9fb2c4; padding:9px 14px; margin-right:3px; }
QTabBar::tab:selected { color:#5ce2f2; border-bottom:2px solid #1ac8e5; }
QTextBrowser { background:#0d1823; border:1px solid #30465a; border-radius:8px; color:#dce8f3; padding:8px; }
QSplitter::handle { background:#26394a; }
QCheckBox { spacing:7px; color:#dbe7f2; }
QCheckBox::indicator { width:16px; height:16px; }
QStatusBar { background:#0c151f; color:#9fb2c4; }
"""


class ScanWorker(QThread):
    progress = Signal(int, int, str)
    root_changed = Signal(str, int, int)
    done = Signal(int, bool)
    failed = Signal(str)

    def __init__(self, folders):
        super().__init__()
        self.folders = list(folders)
        import threading
        self.cancel_event = threading.Event()

    def cancel(self):
        self.cancel_event.set()

    def run(self):
        total_checked = 0
        try:
            for index, folder in enumerate(self.folders, 1):
                if self.cancel_event.is_set():
                    break
                self.root_changed.emit(str(folder), index, len(self.folders))
                count = scan_folder(
                    folder,
                    lambda i, t, p: self.progress.emit(i, t, p),
                    cancel_event=self.cancel_event
                )
                total_checked += count
            self.done.emit(total_checked, self.cancel_event.is_set())
        except Exception as exc:
            self.failed.emit(str(exc))


class ActivityWorker(QThread):
    finished_rows = Signal(object)
    failed = Signal(str)

    def __init__(self, query, days):
        super().__init__()
        self.query, self.days = query, days

    def run(self):
        try:
            self.finished_rows.emit(search_windows_activity(self.query, self.days))
        except Exception as exc:
            self.failed.emit(str(exc))


class WindowsActivityDialog(QDialog):
    """Separate, read-only search window for available Windows event evidence."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("AvoCatty Activity Explorer — Пошук у журналах Windows")
        self.resize(1120, 680)
        self.setStyleSheet(STYLE)
        self.rows = []
        self.worker = None
        root = QVBoxLayout(self)
        title = QLabel("Пошук у журналах Windows")
        title.setObjectName("sectionTitle")
        root.addWidget(title)
        note = QLabel(
            "Режим лише читання. Події 4663/4656 доступні лише якщо аудит доступу до файлів "
            "був налаштований заздалегідь. Подія 4688 означає запуск процесу, а не доказ відкриття документа."
        )
        note.setObjectName("muted")
        note.setWordWrap(True)
        root.addWidget(note)
        filters = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText("Назва файлу, частина шляху або програма (необов'язково)…")
        filters.addWidget(self.query, 1)
        self.days = QSpinBox()
        self.days.setRange(1, 3650)
        self.days.setValue(30)
        self.days.setSuffix(" днів")
        filters.addWidget(self.days)
        self.find_btn = QPushButton("⌕  Знайти події")
        self.find_btn.clicked.connect(self.run_search)
        filters.addWidget(self.find_btn)
        root.addLayout(filters)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        root.addWidget(self.progress)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["Дата і час", "ID", "Користувач", "Програма / процес", "Файл / шлях", "Тип свідчення", "Джерело"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        root.addWidget(self.table, 1)
        actions = QHBoxLayout()
        self.status = QLabel("Готово. Пошук виконується лише в доступних журналах.")
        self.status.setObjectName("muted")
        actions.addWidget(self.status, 1)
        export_btn = QPushButton("Експорт CSV")
        export_btn.setObjectName("secondary")
        export_btn.clicked.connect(self.export_csv)
        actions.addWidget(export_btn)
        close_btn = QPushButton("Закрити")
        close_btn.setObjectName("secondary")
        close_btn.clicked.connect(self.close)
        actions.addWidget(close_btn)
        root.addLayout(actions)

    def run_search(self):
        if self.worker and self.worker.isRunning():
            return
        self.find_btn.setEnabled(False)
        self.progress.setRange(0, 0)
        self.status.setText("Читаю доступні журнали Security…")
        self.worker = ActivityWorker(self.query.text().strip(), self.days.value())
        self.worker.finished_rows.connect(self.show_rows)
        self.worker.failed.connect(self.show_error)
        self.worker.start()

    def show_rows(self, rows):
        self.rows = rows
        self.table.setRowCount(0)
        for row in rows:
            r = self.table.rowCount()
            self.table.insertRow(r)
            values = [row["time"], row["event_id"], row["user"], row["application"], row["path"], row["confidence"], row["provider"]]
            for c, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setToolTip(str(value))
                self.table.setItem(r, c, item)
        self.progress.setRange(0, 1)
        self.progress.setValue(1)
        self.find_btn.setEnabled(True)
        self.status.setText(f"Знайдено подій: {len(rows):,}. Максимум для одного запиту — 20 000.")

    def show_error(self, message):
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.find_btn.setEnabled(True)
        self.status.setText("Не вдалося прочитати журнали.")
        QMessageBox.warning(self, "Помилка читання журналів", message + "\n\nПеревірте права доступу до журналу Security.")

    def export_csv(self):
        if not self.rows:
            QMessageBox.information(self, "Немає результатів", "Спочатку виконайте пошук.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Експорт подій", "windows_activity.csv", "CSV (*.csv)")
        if not path:
            return
        fields = ["time", "event_id", "user", "application", "path", "meaning", "confidence", "provider"]
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as stream:
                writer = csv.DictWriter(stream, fieldnames=fields)
                writer.writeheader()
                writer.writerows(self.rows)
            self.status.setText(f"Експортовано: {path}")
        except OSError as exc:
            QMessageBox.warning(self, "Помилка експорту", str(exc))

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            self.worker.wait(3000)
        event.accept()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Document Control Center 0.6")
        self.resize(1500, 900)
        self.setMinimumSize(1120, 720)
        self.setStyleSheet(STYLE)
        self.current_results = []
        self.worker = None
        self._build_ui()
        self.refresh_sources()
        self.refresh_stats()
        self.do_search()

    def _panel(self):
        frame = QFrame()
        frame.setObjectName("panel")
        return frame

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        top = QWidget()
        top.setStyleSheet("background:#0d151f;border-bottom:1px solid #26394b;")
        top_l = QHBoxLayout(top)
        top_l.setContentsMargins(18, 12, 18, 12)
        logo = QLabel("▤")
        logo.setStyleSheet("font-size:34px;color:#5be4f2;")
        title_box = QVBoxLayout()
        title = QLabel("Document Control Center 0.6")
        title.setObjectName("appTitle")
        subtitle = QLabel("Пошук  •  Індексація  •  OCR  •  Архіви")
        subtitle.setObjectName("subTitle")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        top_l.addWidget(logo)
        top_l.addLayout(title_box)
        top_l.addStretch()
        self.db_status = QLabel("● Індекс готовий")
        self.db_status.setStyleSheet("color:#52d79b;font-weight:600;")
        top_l.addWidget(self.db_status)
        outer.addWidget(top)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        outer.addLayout(body, 1)

        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(190)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(10, 15, 10, 12)
        side.setSpacing(5)
        self.nav_buttons = []
        for label in ["⌂  Головна", "⌕  Пошук", "▤  Індексація", "▱  Джерела", "▣  Архіви", "◷  Журнали Windows", "⚙  Налаштування"]:
            b = QPushButton(label)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.clicked.connect(lambda checked=False, text=label: self.navigate(text))
            side.addWidget(b)
            self.nav_buttons.append(b)
        self.nav_buttons[1].setChecked(True)
        side.addStretch()
        self.sidebar_db = QLabel("▰  База даних\nІндекс локальний")
        self.sidebar_db.setStyleSheet("background:#172331;border:1px solid #30465a;border-radius:8px;padding:12px;color:#a9bfd1;")
        side.addWidget(self.sidebar_db)
        developer = QLabel("Розробник: AvoCatty")
        developer.setStyleSheet("color:#6f879b;font-size:11px;padding:8px 4px;")
        developer.setAlignment(Qt.AlignCenter)
        side.addWidget(developer)
        body.addWidget(sidebar)

        self.tabs = QTabWidget()
        self.tabs.tabBar().hide()
        body.addWidget(self.tabs, 1)
        self.search_page = self._build_search_page()
        self.scan_page = self._build_scan_page()
        self.tabs.addWidget(self.search_page)
        self.tabs.addWidget(self.scan_page)

        self.statusBar().showMessage("Готово до роботи")
        self.activity_dialog = None

    def navigate(self, label):
        if "Журнали Windows" in label:
            self.open_windows_activity()
            return
        for b in self.nav_buttons:
            b.setChecked(b.text() == label)
        if "Індексація" in label:
            self.tabs.setCurrentWidget(self.scan_page)
        else:
            self.tabs.setCurrentWidget(self.search_page)

    def open_windows_activity(self):
        self.activity_dialog = WindowsActivityDialog(self)
        self.activity_dialog.show()
        self.activity_dialog.raise_()
        self.activity_dialog.activateWindow()

    def _build_search_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        upper = QHBoxLayout()
        self.source_panel = self._panel()
        src_l = QVBoxLayout(self.source_panel)
        src_l.setContentsMargins(12, 12, 12, 12)
        src_title = QLabel("Де шукати?")
        src_title.setObjectName("sectionTitle")
        src_l.addWidget(src_title)
        self.source_list = QListWidget()
        self.source_list.setMinimumWidth(250)
        self.source_list.setMaximumHeight(310)
        self.source_list.itemChanged.connect(self.on_source_changed)
        src_l.addWidget(self.source_list, 1)
        src_actions = QVBoxLayout()
        add_source = QPushButton("+ Додати папку або диск")
        add_source.setObjectName("secondary")
        add_source.clicked.connect(self.add_folder)
        index_selected = QPushButton("▶ Індексувати вибране")
        index_selected.setObjectName("secondary")
        index_selected.clicked.connect(self.scan_selected_sources)
        src_actions.addWidget(add_source)
        src_actions.addWidget(index_selected)
        src_l.addLayout(src_actions)
        upper.addWidget(self.source_panel, 0)

        right = QVBoxLayout()
        criteria = self._panel()
        c_l = QVBoxLayout(criteria)
        c_l.setContentsMargins(14, 12, 14, 12)
        c_l.addWidget(QLabel("Критерії пошуку"))
        # Mini cat animation track: appears while the app is processing.
        self.cat_track = QWidget()
        self.cat_track.setFixedHeight(30)
        self.cat_track.setStyleSheet(
            "background:#101d2a;border:1px solid #2b4053;border-radius:7px;"
        )
        self.cat_track.setVisible(False)
        self.cat_sprite = QLabel("🐈‍⬛", self.cat_track)
        self.cat_sprite.setStyleSheet(
            "font-size:22px;background:transparent;border:0;padding:0;"
        )
        self.cat_sprite.adjustSize()
        self.cat_x = 0
        self.cat_direction = 1
        self.cat_frame = 0
        self.cat_timer = QTimer(self)
        self.cat_timer.setInterval(85)
        self.cat_timer.timeout.connect(self._animate_cat)
        c_l.addWidget(self.cat_track)

        search_row = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText("Введіть фразу, номер, назву або текст документа…")
        self.query.returnPressed.connect(self.do_search)
        search_row.addWidget(self.query, 1)
        find_btn = QPushButton("⌕  Пошук")
        find_btn.clicked.connect(self.do_search)
        search_row.addWidget(find_btn)
        c_l.addLayout(search_row)
        opts = QHBoxLayout()
        self.ext = QComboBox()
        self.ext.addItems(["Усі документи", ".pdf", ".docx", ".xlsx", ".txt", ".csv", ".rtf", ".jpg", ".jpeg", ".png", ".tif", ".tiff"])
        self.ext.currentIndexChanged.connect(self.do_search)
        opts.addWidget(QLabel("Тип файлу:"))
        opts.addWidget(self.ext)
        self.archive_check = QCheckBox("Шукати в архівах")
        self.archive_check.setChecked(True)
        self.archive_check.stateChanged.connect(self.do_search)
        opts.addWidget(self.archive_check)
        ocr_note = QLabel("OCR-текст шукається автоматично, якщо він був розпізнаний під час індексації.")
        ocr_note.setObjectName("muted")
        opts.addWidget(ocr_note)
        opts.addStretch()
        c_l.addLayout(opts)
        right.addWidget(criteria)

        self.activity_panel = self._panel()
        a_l = QHBoxLayout(self.activity_panel)
        a_l.setContentsMargins(16, 12, 16, 12)
        progress_col = QVBoxLayout()
        self.activity_title = QLabel("Очікування пошуку")
        self.activity_title.setObjectName("sectionTitle")
        self.activity_detail = QLabel("Оберіть джерела та введіть пошукову фразу.")
        self.activity_detail.setObjectName("muted")
        self.activity_bar = QProgressBar()
        self.activity_bar.setRange(0, 100)
        self.activity_bar.setValue(0)
        progress_col.addWidget(self.activity_title)
        progress_col.addWidget(self.activity_detail)
        progress_col.addWidget(self.activity_bar)
        a_l.addLayout(progress_col, 3)
        metrics = QVBoxLayout()
        self.checked_label = QLabel("Перевірено: —")
        self.found_label = QLabel("Знайдено: 0")
        self.source_label = QLabel("Джерел: усі")
        for lab in (self.checked_label, self.found_label, self.source_label):
            lab.setStyleSheet("color:#c4d5e4;padding:3px;")
            metrics.addWidget(lab)
        a_l.addLayout(metrics, 1)
        right.addWidget(self.activity_panel)
        upper.addLayout(right, 1)
        layout.addLayout(upper)

        lower = QSplitter(Qt.Horizontal)
        results_panel = self._panel()
        res_l = QVBoxLayout(results_panel)
        res_l.setContentsMargins(10, 10, 10, 10)
        head = QHBoxLayout()
        self.results_title = QLabel("Результати пошуку (0)")
        self.results_title.setObjectName("sectionTitle")
        head.addWidget(self.results_title)
        head.addStretch()
        head.addWidget(QLabel("Подвійне натискання — відкрити файл"))
        res_l.addLayout(head)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Документ", "Формат", "Розмір", "Змінено", "Джерело", "Шлях в архіві"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.itemSelectionChanged.connect(self.preview_selected)
        self.table.doubleClicked.connect(self.open_selected)
        res_l.addWidget(self.table)
        lower.addWidget(results_panel)

        preview_panel = self._panel()
        prev_l = QVBoxLayout(preview_panel)
        prev_l.setContentsMargins(10, 10, 10, 10)
        prev_l.addWidget(QLabel("Перегляд документа"))
        self.preview = QTextBrowser()
        self.preview.setPlaceholderText("Виберіть документ, щоб переглянути доступний текст.")
        prev_l.addWidget(self.preview)
        lower.addWidget(preview_panel)
        lower.setSizes([760, 340])
        layout.addWidget(lower, 1)

        actions = QHBoxLayout()
        self.select_results_btn = QPushButton("☑  Позначити всі")
        self.select_results_btn.setObjectName("secondary")
        self.select_results_btn.clicked.connect(self.toggle_all_results)
        actions.addWidget(self.select_results_btn)
        self.collect_btn = QPushButton("⇥  Перенести вибрані → «відскановані»")
        self.collect_btn.clicked.connect(self.collect_found)
        actions.addWidget(self.collect_btn)
        open_btn = QPushButton("Відкрити файл")
        open_btn.setObjectName("secondary")
        open_btn.clicked.connect(self.open_selected)
        actions.addWidget(open_btn)
        actions.addStretch()
        layout.addLayout(actions)
        return page

    def _animate_cat(self):
        if not hasattr(self, "cat_track") or not self.cat_track.isVisible():
            return
        track_width = max(1, self.cat_track.width() - self.cat_sprite.width() - 8)
        self.cat_x += 5 * self.cat_direction
        if self.cat_x >= track_width:
            self.cat_x = track_width
            self.cat_direction = -1
        elif self.cat_x <= 0:
            self.cat_x = 0
            self.cat_direction = 1
        # Alternate tiny walking frames for a subtle animated effect.
        frames = ["🐈‍⬛", "🐈"]
        self.cat_frame = (self.cat_frame + 1) % len(frames)
        self.cat_sprite.setText(frames[self.cat_frame])
        self.cat_sprite.adjustSize()
        self.cat_sprite.move(int(self.cat_x), 1)

    def set_cat_working(self, active):
        if not hasattr(self, "cat_track"):
            return
        self.cat_track.setVisible(bool(active))
        if active:
            self.cat_x = 0
            self.cat_direction = 1
            self.cat_sprite.move(0, 1)
            self.cat_timer.start()
        else:
            self.cat_timer.stop()

    def _build_scan_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(22, 22, 22, 22)
        title = QLabel("Центр індексації")
        title.setStyleSheet("font-size:25px;font-weight:700;color:#5be0ee;")
        layout.addWidget(title)
        self.stats_label = QLabel("Документів: 0")
        self.stats_label.setObjectName("sectionTitle")
        layout.addWidget(self.stats_label)
        self.scan_status = QLabel("Очікування. Виберіть джерела на вкладці пошуку.")
        self.scan_status.setObjectName("muted")
        layout.addWidget(self.scan_status)
        self.scan_progress = QProgressBar()
        layout.addWidget(self.scan_progress)
        self.current_file = QLabel("Поточний файл: —")
        self.current_file.setWordWrap(True)
        self.current_file.setObjectName("muted")
        layout.addWidget(self.current_file)
        self.scan_counter = QLabel("Перевірено файлів: 0")
        self.scan_counter.setObjectName("metricValue")
        layout.addWidget(self.scan_counter)
        scan_actions = QHBoxLayout()
        self.stop_scan_btn = QPushButton("■  Зупинити індексацію")
        self.stop_scan_btn.setObjectName("danger")
        self.stop_scan_btn.setEnabled(False)
        self.stop_scan_btn.clicked.connect(self.stop_scan)
        scan_actions.addWidget(self.stop_scan_btn)
        refresh = QPushButton("Оновити статистику")
        refresh.clicked.connect(self.refresh_stats)
        scan_actions.addWidget(refresh)
        scan_actions.addStretch()
        layout.addLayout(scan_actions)
        layout.addStretch()
        return page

    def refresh_sources(self):
        if not hasattr(self, "source_list"):
            return
        previous = set(self.selected_sources())
        self.source_list.blockSignals(True)
        self.source_list.clear()
        all_item = QListWidgetItem("Усі диски та папки")
        all_item.setData(Qt.UserRole, "__ALL__")
        all_item.setFlags(all_item.flags() | Qt.ItemIsUserCheckable)
        all_item.setCheckState(Qt.Unchecked)
        self.source_list.addItem(all_item)

        sources = []
        for drive in QDir.drives():
            path = drive.absoluteFilePath()
            sources.append((f"Диск {path}", path))
        for source in get_sources():
            path = source["path"]
            if not any(p == path for _, p in sources):
                sources.append((f"Папка: {path}", path))
        for label, path in sources:
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, path)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if path in previous else Qt.Unchecked)
            self.source_list.addItem(item)
        self.source_list.blockSignals(False)

    def selected_sources(self):
        if not hasattr(self, "source_list"):
            return []
        return [self.source_list.item(i).data(Qt.UserRole)
                for i in range(1, self.source_list.count())
                if self.source_list.item(i).checkState() == Qt.Checked]

    def on_source_changed(self, item):
        if item.data(Qt.UserRole) == "__ALL__":
            self.source_list.blockSignals(True)
            target = item.checkState()
            for i in range(1, self.source_list.count()):
                self.source_list.item(i).setCheckState(target)
            self.source_list.blockSignals(False)
        else:
            self.source_list.blockSignals(True)
            self.source_list.item(0).setCheckState(Qt.Unchecked)
            self.source_list.blockSignals(False)
        self.do_search()

    def scan_selected_sources(self):
        paths = self.selected_sources()
        if not paths:
            QMessageBox.information(self, "Джерела не вибрані",
                                    "Позначте один або декілька дисків/папок у списку.")
            return
        missing = [path for path in paths if not Path(path).exists()]
        if missing:
            QMessageBox.warning(self, "Джерела недоступні",
                                "Не вдалося відкрити:\\n" + "\\n".join(missing))
            return
        answer = QMessageBox.question(
            self, "Почати індексацію",
            "Буде проіндексовано вибрані джерела:\\n\\n" + "\\n".join(paths),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if answer == QMessageBox.Yes:
            self.start_scan(paths)

    def add_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Виберіть папку або мережевий ресурс")
        if not folder:
            return
        self.start_scan([folder])

    def start_scan(self, folders):
        if isinstance(folders, (str, Path)):
            folders = [str(folders)]
        self.worker = ScanWorker(folders)
        self.worker.progress.connect(self.on_progress)
        self.worker.root_changed.connect(self.on_root_changed)
        self.worker.done.connect(self.on_done)
        self.worker.failed.connect(self.on_scan_failed)
        self.scan_progress.setRange(0, 0)
        self.set_cat_working(True)
        self.stop_scan_btn.setEnabled(True)
        self.scan_status.setText("Підготовка до індексації…")
        self.scan_counter.setText("Перевірено файлів: 0")
        # Keep the search page visible so the cat animation remains above the search field.
        # Detailed scan progress is still available on the Indexing tab.
        self.activity_title.setText("Індексація триває")
        self.activity_detail.setText("Котик супроводжує обробку вибраних джерел…")
        self.activity_bar.setRange(0, 0)
        self.worker.start()

    def on_root_changed(self, folder, index, total):
        self.scan_status.setText(f"Обробка джерела {index}/{total}: {folder}")

    def on_progress(self, current, total, path):
        self.scan_progress.setRange(0, max(total, 1))
        self.scan_progress.setValue(current)
        self.scan_counter.setText(f"Перевірено файлів: {current:,} / {total:,}")
        self.current_file.setText(f"Зараз обробляється: {path}")

    def stop_scan(self):
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.stop_scan_btn.setEnabled(False)
            self.scan_status.setText("Надсилаю запит на зупинку…")

    def on_done(self, total, cancelled=False):
        self.set_cat_working(False)
        self.stop_scan_btn.setEnabled(False)
        self.scan_progress.setRange(0, 100)
        self.scan_progress.setValue(100)
        state = "Зупинено користувачем" if cancelled else "✓ Індексацію завершено"
        self.scan_status.setText(state)
        self.scan_counter.setText(f"Перевірено файлів: {total:,}")
        self.refresh_sources()
        self.refresh_stats()
        self.do_search()
        QMessageBox.information(self, "DCC", f"{state}. Перевірено файлів: {total:,}")

    def on_scan_failed(self, message):
        self.set_cat_working(False)
        self.stop_scan_btn.setEnabled(False)
        self.activity_bar.setRange(0, 100)
        self.activity_bar.setValue(0)
        self.activity_title.setText("Помилка індексації")
        self.activity_detail.setText(message[:300])
        self.scan_status.setText("Індексація завершилася з помилкою")
        QMessageBox.warning(self, "Помилка індексації", message)

    def refresh_stats(self):
        docs, sources, archives = stats()
        if hasattr(self, "stats_label"):
            self.stats_label.setText(
                f"Документів в індексі: {docs:,}     Джерел: {sources:,}     Документів з архівів: {archives:,}"
            )
        if hasattr(self, "sidebar_db"):
            self.sidebar_db.setText(f"▰  База даних\nДокументів: {docs:,}\nІндекс локальний")

    def do_search(self):
        if not hasattr(self, "table"):
            return
        ext = self.ext.currentText()
        if ext == "Усі документи":
            ext = ""
        selected = self.selected_sources()
        try:
            rows = search(
                self.query.text(), ext, selected or None,
                include_archives=self.archive_check.isChecked()
            )
        except Exception as exc:
            self.statusBar().showMessage(f"Помилка пошуку: {exc}")
            return
        self.current_results = rows
        self.table.setRowCount(0)
        for row in rows:
            index = self.table.rowCount()
            self.table.insertRow(index)
            source = row["archive_path"] or row["path"]
            values = [
                row["display_name"], row["extension"] or "",
                f'{row["size"]:,} байт', row["modified"] or "",
                source, row["archive_member"] or ""
            ]
            for col, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                cell.setToolTip(str(value))
                if col == 0:
                    cell.setFlags(cell.flags() | Qt.ItemIsUserCheckable)
                    cell.setCheckState(Qt.Unchecked)
                self.table.setItem(index, col, cell)
            self.table.item(index, 0).setData(Qt.UserRole, dict(row))
        self.results_title.setText(f"Результати пошуку ({len(rows):,})")
        self.found_label.setText(f"Знайдено: {len(rows):,}")
        self.checked_label.setText(f"Перевірено в індексі: {len(rows):,} результатів")
        self.source_label.setText(f"Вибрано джерел: {len(selected) if selected else 'усі'}")
        self.activity_title.setText("Пошук завершено" if self.query.text().strip() else "Індекс готовий до пошуку")
        self.activity_detail.setText("Результати сформовано з локального індексу. Для оновлення даних запустіть індексацію.")
        self.activity_bar.setRange(0, 100)
        self.activity_bar.setValue(100 if self.query.text().strip() else 0)
        self.statusBar().showMessage(f"Знайдено документів: {len(rows):,} (максимум 5000 результатів)")

    def preview_selected(self):
        row_index = self.table.currentRow()
        if row_index < 0:
            return
        data = self.table.item(row_index, 0).data(Qt.UserRole)
        text = data.get("extracted_text") or "Текст документа відсутній в індексі або OCR ще не виконано."
        escaped = (text[:12000].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
        self.preview.setHtml(
            f"<h3>{data.get('display_name','Документ')}</h3>"
            f"<p style='color:#8fa9bd'>{data.get('archive_path') or data.get('path','')}</p>"
            f"<hr><pre style='white-space:pre-wrap'>{escaped}</pre>"
        )

    def toggle_all_results(self):
        if not self.table.rowCount():
            return
        all_checked = all(
            self.table.item(i, 0).checkState() == Qt.Checked
            for i in range(self.table.rowCount())
        )
        new_state = Qt.Unchecked if all_checked else Qt.Checked
        for i in range(self.table.rowCount()):
            self.table.item(i, 0).setCheckState(new_state)
        self.select_results_btn.setText("☐  Зняти всі" if new_state == Qt.Checked else "☑  Позначити всі")

    def collect_found(self):
        selected_rows = []
        for i in range(self.table.rowCount()):
            item = self.table.item(i, 0)
            if item and item.checkState() == Qt.Checked:
                selected_rows.append(item.data(Qt.UserRole))
        if not selected_rows:
            QMessageBox.information(
                self, "Нічого не вибрано",
                "Позначте прапорцями документи, які потрібно перенести."
            )
            return
        desktop = QStandardPaths.writableLocation(QStandardPaths.DesktopLocation)
        target = Path(desktop) / "відскановані"
        answer = QMessageBox.question(
            self, "Підтвердження перенесення",
            f"Вибрано документів: {len(selected_rows)}\nПапка призначення:\n{target}\n\n"
            "Звичайні файли будуть переміщені. Документи з архівів будуть витягнуті, "
            "а самі архіви залишаться без змін. Продовжити?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if answer != QMessageBox.Yes:
            return
        moved, errors = collect_search_results(selected_rows, target)
        self.do_search()
        self.refresh_stats()
        message = f"Успішно перенесено/витягнуто: {len(moved)}"
        if errors:
            message += f"\nПомилок: {len(errors)}\n" + "\n".join(errors[:12])
        QMessageBox.information(self, "Результат перенесення", message)

    def open_selected(self):
        row_index = self.table.currentRow()
        if row_index < 0:
            return
        data = self.table.item(row_index, 0).data(Qt.UserRole)
        path = data["archive_path"] or data["path"]
        if data["archive_path"]:
            QMessageBox.information(
                self, "Документ в архіві",
                f"Архів: {path}\nВнутрішній шлях: {data['archive_member']}\n"
                "Вбудоване витягування/відкриття архівного елемента буде додано окремим модулем."
            )
            return
        if os.path.exists(path):
            try:
                os.startfile(path)
            except AttributeError:
                subprocess.Popen(["xdg-open", path])
        else:
            QMessageBox.warning(self, "Недоступно", "Файл або мережевий ресурс зараз недоступний.")
    def closeEvent(self, event):
        # Avoid destroying a running QThread when the user closes the window.
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.statusBar().showMessage("Завершення поточної операції…")
            self.worker.wait()
        if hasattr(self, "cat_timer"):
            self.cat_timer.stop()
        event.accept()

