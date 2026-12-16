"""
gui.py - Native macOS Benutzeroberfläche für VSCtoPDF mit PySide6 und reinen SVG-Icons.
Ermöglicht Drag & Drop, Konvertierung in DIN-A4 PDF und selektiven Direktdruck.
"""

import os
import sys
import subprocess
from typing import List, Dict, Any, Optional, Set

import pypdf
from PySide6.QtCore import Qt, QSize, QThread, Signal, QUrl, QRect, QPoint, QSettings
from PySide6.QtGui import QIcon, QAction, QDesktopServices, QKeySequence, QPainter, QColor, QFont
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTableWidget, QTableWidgetItem, QPushButton, QLineEdit, QComboBox,
    QSpinBox, QCheckBox, QProgressBar, QLabel, QHeaderView, QMenu,
    QFileDialog, QMessageBox, QGroupBox, QAbstractItemView, QDialog,
    QTabWidget, QTextEdit, QLayout, QSizePolicy
)

from converter import convert_code_file_to_pdf
from printer import get_installed_printers, print_pdf, open_in_preview, reveal_in_finder
from version import (
    APP_NAME, APP_VERSION, APP_RELEASE_DATE, APP_AUTHOR,
    APP_LICENSE, APP_GITHUB, APP_DESCRIPTION, CHANGELOG_TEXT
)

def get_icons_dir() -> str:
    """Ermittelt den Pfad zum Icon-Verzeichnis (funktioniert im Quellcode und als macOS .app)."""
    if hasattr(sys, "_MEIPASS"):
        p = os.path.join(sys._MEIPASS, "assets", "icons")
        if os.path.exists(p):
            return p
    # macOS App Bundle (Contents/Resources/assets/icons)
    bundle_res = os.path.join(os.path.dirname(os.path.dirname(sys.executable)), "Resources", "assets", "icons")
    if os.path.exists(bundle_res):
        return bundle_res
    # Standard Pfad im Entwicklungsverzeichnis
    dev_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "icons")
    if os.path.exists(dev_path):
        return dev_path
    return ""


def get_icon(name: str) -> QIcon:
    """Lädt ein SVG-Icon aus dem assets/icons Verzeichnis."""
    icons_dir = get_icons_dir()
    if icons_dir:
        path = os.path.join(icons_dir, name)
        if os.path.exists(path):
            return QIcon(path)
    return QIcon()


# Bekannte Code- & Text-Dateiendungen
CODE_EXTENSIONS = {
    ".html", ".htm", ".css", ".scss", ".sass", ".less", ".js", ".jsx",
    ".ts", ".tsx", ".vue", ".svelte", ".php", ".jsp", ".asp",
    ".py", ".pyw", ".ipynb", ".r", ".rmd", ".jl", ".json", ".yaml", ".yml", ".toml", ".xml",
    ".c", ".h", ".cpp", ".hpp", ".cc", ".hh", ".cxx", ".m", ".mm",
    ".swift", ".java", ".kt", ".kts", ".go", ".rs", ".cs", ".scala",
    ".sh", ".bash", ".zsh", ".fish", ".bat", ".cmd", ".ps1",
    ".ini", ".conf", ".cfg", ".env", ".dockerfile",
    ".sql", ".prisma", ".graphql", ".gql", ".md", ".markdown", ".rst", ".txt", ".csv"
}

IGNORED_DIRS = {
    ".git", ".svn", ".hg", ".venv", "venv", "env", "__pycache__",
    "node_modules", "dist", "build", ".idea", ".vscode", ".next", ".nuxt"
}

IGNORED_EXTS = {
    ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".svg", ".webp",
    ".woff", ".woff2", ".ttf", ".eot", ".zip", ".tar", ".gz", ".dmg",
    ".pkg", ".pyc", ".pyo", ".o", ".so", ".dylib", ".a", ".class", ".exe", ".bin", ".ds_store"
}


def is_pdf_file(filepath: str) -> bool:
    """Prüft, ob es sich um eine reguläre PDF-Datei handelt."""
    basename = os.path.basename(filepath)
    if basename.startswith("."):
        return False
    return os.path.splitext(filepath)[1].lower() == ".pdf"


def is_text_or_code_file(filepath: str) -> bool:
    basename = os.path.basename(filepath)
    if basename.startswith(".") and not basename.startswith(".env"):
        return False
    ext = os.path.splitext(filepath)[1].lower()
    if ext in IGNORED_EXTS:
        return False
    if ext in CODE_EXTENSIONS or basename.lower() in {"dockerfile", "makefile", "gemfile", "pipfile"}:
        return True
    try:
        with open(filepath, "rb") as f:
            chunk = f.read(1024)
            if b"\x00" in chunk:
                return False
        return True
    except Exception:
        return False


def is_supported_file(filepath: str, include_pdfs: bool = True) -> bool:
    """Prüft, ob eine Datei in der GUI unterstützt wird (Code/Text sowie optional PDF)."""
    if include_pdfs and is_pdf_file(filepath):
        return True
    return is_text_or_code_file(filepath)


def get_file_format_key(filepath: str) -> str:
    """Liefert den einheitlichen Format-Schlüssel einer Datei (z.B. 'PDF', 'PY', 'TEXT')."""
    ext = os.path.splitext(filepath)[1].lower()
    return ext[1:].upper() if ext else "TEXT"


def get_pdf_page_count(pdf_path: str) -> str:
    """Liest die Seitenzahl einer bestehenden PDF-Datei aus."""
    try:
        reader = pypdf.PdfReader(pdf_path)
        return str(len(reader.pages))
    except Exception:
        return "Ja"


def scan_directory(dir_path: str, include_pdfs: bool = False) -> List[str]:
    found_files = []
    for root, dirs, files in os.walk(dir_path):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in IGNORED_DIRS)
        for f in sorted(files):
            fp = os.path.join(root, f)
            if is_supported_file(fp, include_pdfs=include_pdfs):
                found_files.append(fp)
    return found_files


class FlowLayout(QLayout):
    """Responsives Flow-Layout für dynamische Format-Toggle-Chips."""

    def __init__(self, parent=None, margin: int = 0, spacing: int = 6):
        super().__init__(parent)
        self.setContentsMargins(margin, margin, margin, margin)
        self._spacing = spacing
        self._items = []

    def __del__(self):
        item = self.takeAt(0)
        while item:
            item = self.takeAt(0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):
        return Qt.Orientations(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        size += QSize(m.left() + m.right(), m.top() + m.bottom())
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        m = self.contentsMargins()
        effective = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x = effective.x()
        y = effective.y()
        line_height = 0

        for item in self._items:
            sz = item.sizeHint()
            next_x = x + sz.width() + self._spacing
            if next_x - self._spacing > effective.right() and line_height > 0:
                x = effective.x()
                y += line_height + self._spacing
                next_x = x + sz.width() + self._spacing
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), sz))
            x = next_x
            line_height = max(line_height, sz.height())

        return y + line_height - rect.y() + m.bottom()


class FormatToggleChip(QWidget):
    """Klickbarer macOS-artiger Toggle-Chip für ein Dateiformat (z. B. PDF, PY, HTML)."""

    toggled = Signal(str, bool)

    def __init__(self, format_key: str, count: int = 0, checked: bool = True, parent=None):
        super().__init__(parent)
        self.format_key = format_key
        self.count = count
        self._checked = checked
        self._hovered = False
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setToolTip(
            f"Dateiformat {format_key}: {'sichtbar' if checked else 'ausgeblendet'} "
            f"(Klicken zum Umschalten)"
        )

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, checked: bool):
        if self._checked != checked:
            self._checked = checked
            self.setToolTip(
                f"Dateiformat {self.format_key}: {'sichtbar' if checked else 'ausgeblendet'} "
                f"(Klicken zum Umschalten)"
            )
            self.update()

    def _label_text(self) -> str:
        return f"{self.format_key} ({self.count})" if self.count > 0 else self.format_key

    def sizeHint(self) -> QSize:
        font = QFont(self.font())
        font.setPointSize(11)
        font.setBold(True)
        from PySide6.QtGui import QFontMetrics
        fm = QFontMetrics(font)
        text_w = fm.horizontalAdvance(self._label_text())
        # Links Padding (8) + Switch (26) + Gap (7) + Text + Rechts Padding (10)
        return QSize(8 + 26 + 7 + text_w + 10, 26)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.setChecked(not self._checked)
            self.toggled.emit(self.format_key, self._checked)
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        rect = self.rect().adjusted(1, 1, -1, -1)
        is_pdf = (self.format_key == "PDF")

        if self._checked:
            accent = QColor("#ef4444") if is_pdf else QColor("#22c55e")
            bg = QColor(accent.red(), accent.green(), accent.blue(), 42 if self._hovered else 28)
            border = QColor(accent.red(), accent.green(), accent.blue(), 170 if self._hovered else 120)
            track = QColor("#22c55e")
        else:
            bg = QColor(148, 163, 184, 34 if self._hovered else 18)
            border = QColor(148, 163, 184, 130 if self._hovered else 75)
            track = QColor("#64748b")

        p.setBrush(bg)
        p.setPen(border)
        p.drawRoundedRect(rect, 12, 12)

        # Toggle-Switch-Kapsel (26x14)
        sw_x = 8
        sw_y = (self.height() - 14) // 2
        p.setPen(Qt.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(sw_x, sw_y, 26, 14, 7, 7)

        # Knob (10x10)
        knob_x = sw_x + 14 if self._checked else sw_x + 2
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(knob_x, sw_y + 2, 10, 10)

        # Format-Text
        font = QFont(self.font())
        font.setPointSize(11)
        font.setBold(self._checked)
        p.setFont(font)

        if self._checked:
            text_color = self.palette().color(self.foregroundRole())
        else:
            text_color = QColor("#94a3b8")
        p.setPen(text_color)

        text_rect = QRect(sw_x + 26 + 7, 0, self.width() - (sw_x + 26 + 15), self.height())
        p.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft, self._label_text())


class ConversionWorker(QThread):
    progress = Signal(int, int, str)
    item_finished = Signal(dict)
    finished_all = Signal(int, int)

    def __init__(self, items: List[Dict[str, Any]], footer_word: str, style_name: str):
        super().__init__()
        self.items = items
        self.footer_word = footer_word
        self.style_name = style_name

    def run(self):
        total = len(self.items)
        success = 0
        for idx, item in enumerate(self.items, start=1):
            src_path = item["path"]
            dest_pdf = src_path + ".pdf"
            self.progress.emit(idx, total, item["name"])
            try:
                out_path, pages = convert_code_file_to_pdf(
                    input_path=src_path,
                    output_path=dest_pdf,
                    footer_word=self.footer_word,
                    style_name=self.style_name
                )
                item["pdf_path"] = out_path
                item["pages"] = str(pages)
                item["status"] = "Konvertiert"
                item["selected"] = True
                success += 1
            except Exception as e:
                item["status"] = f"Fehler: {e}"
            self.item_finished.emit(item)
        self.finished_all.emit(success, total)


class PrintingWorker(QThread):
    progress = Signal(int, int, str)
    item_finished = Signal(dict)
    finished_all = Signal(int, int)

    def __init__(self, items: List[Dict[str, Any]], printer_name: Optional[str], copies: int, duplex: bool):
        super().__init__()
        self.items = items
        self.printer_name = printer_name
        self.copies = copies
        self.duplex = duplex

    def run(self):
        total = len(self.items)
        success = 0
        for idx, item in enumerate(self.items, start=1):
            self.progress.emit(idx, total, item["name"])
            ok, msg = print_pdf(
                pdf_path=item["pdf_path"],
                printer_name=self.printer_name,
                copies=self.copies,
                duplex=self.duplex
            )
            if ok:
                item["status"] = "Gedruckt"
                success += 1
            else:
                item["status"] = "Druckfehler"
            self.item_finished.emit(item)
        self.finished_all.emit(success, total)


class AboutChangelogDialog(QDialog):
    """Zeigt Versionsinformationen, Lizenz und den vollständigen Changelog an."""
    def __init__(self, parent=None, initial_tab=0):
        super().__init__(parent)
        self.setWindowTitle(f"Über {APP_NAME} & Changelog")
        self.setWindowIcon(get_icon("app_icon.svg"))
        self.resize(650, 520)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        # Header mit Icon und Basisinfos
        top_layout = QHBoxLayout()
        icon_lbl = QLabel()
        icon_lbl.setPixmap(get_icon("app_icon.svg").pixmap(56, 56))
        top_layout.addWidget(icon_lbl)

        title_layout = QVBoxLayout()
        title_lbl = QLabel(f"<h2 style='margin:0;'>{APP_NAME} <span style='font-size: 13pt; color: #2563eb;'>v{APP_VERSION}</span></h2>")
        sub_lbl = QLabel(
            f"<b>Autor:</b> {APP_AUTHOR} &nbsp;•&nbsp; <b>Stand:</b> {APP_RELEASE_DATE}<br>"
            f"<b>Lizenz:</b> {APP_LICENSE} &nbsp;•&nbsp; <a href='{APP_GITHUB}'>GitHub Repository</a>"
        )
        sub_lbl.setOpenExternalLinks(True)
        title_layout.addWidget(title_lbl)
        title_layout.addWidget(sub_lbl)
        top_layout.addLayout(title_layout)
        top_layout.addStretch()
        layout.addLayout(top_layout)

        # Registerkarten (Changelog & Über)
        tabs = QTabWidget()

        # Tab 1: Changelog
        tab_changelog = QWidget()
        t_lay1 = QVBoxLayout(tab_changelog)
        txt_change = QTextEdit()
        txt_change.setReadOnly(True)
        txt_change.setMarkdown(CHANGELOG_TEXT)
        t_lay1.addWidget(txt_change)
        tabs.addTab(tab_changelog, get_icon("info.svg"), "Changelog")

        # Tab 2: Über das Programm
        tab_about = QWidget()
        t_lay2 = QVBoxLayout(tab_about)
        txt_about = QTextEdit()
        txt_about.setReadOnly(True)
        about_md = f"""### {APP_NAME} – Version {APP_VERSION}

{APP_DESCRIPTION}

#### Hauptfunktionen:
- **DIN-A4 PDF-Konvertierung:** Quellcodedateien (.py, .html, .css, .js, .ts, .json, etc.) mit Syntax-Highlighting und Zeilenumbruch.
- **Direkte PDF-Unterstützung:** Bestehende PDF-Dateien werden beim Hinzufügen von Dateien oder Ordnern direkt erkannt und können ohne erneute Konvertierung gedruckt werden.
- **Format-Toggles (Filter):** Über interaktive Toggles lässt sich flexibel steuern, welche Dateiformate angezeigt und verarbeitet werden.
- **Kopfzeile:** Automatische Anzeige des vollständigen Ordnerpfads und des Dateinamens.
- **Fußzeile:** Frei wählbares Wort (links) und exakte Nummerierung `Seite X/Gesamte Seiten` (rechts).
- **Direktdruck auf macOS:** Direkte CUPS-Anbindung (`lp`) mit Druckerauswahl, Duplex-Option und Kopienanzahl.
- **Benutzeroberfläche:** Reine SVG-Vektoricons, Retina-optimiert und native macOS Drag & Drop Unterstützung.

#### Lizenz & Bedingungen (CC BY-NC 4.0):
- **Teilen & Bearbeiten:** Gestattet bei Nennung des Urhebers (*Sebastian / mrgoldsmitt*).
- **Nicht-kommerziell:** Eine kommerzielle Nutzung ist ausgeschlossen.
"""
        txt_about.setMarkdown(about_md)
        t_lay2.addWidget(txt_about)
        tabs.addTab(tab_about, get_icon("app_icon.svg"), "Über das Programm")

        tabs.setCurrentIndex(initial_tab)
        layout.addWidget(tabs)

        # Schließen Button
        btn_close = QPushButton("Schließen")
        btn_close.clicked.connect(self.accept)
        btn_box = QHBoxLayout()
        btn_box.addStretch()
        btn_box.addWidget(btn_close)
        layout.addLayout(btn_box)


class VSCtoPDFMainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION} – Code zu DIN-A4 PDF & Direktdruck")
        self.setWindowIcon(get_icon("app_icon.svg"))
        self.resize(1100, 760)
        self.setMinimumSize(880, 560)
        self.setAcceptDrops(True)

        self.settings = QSettings("mrgoldsmitt", "VSCtoPDF")
        saved_disabled = self.settings.value("filter/disabled_formats", [])
        if isinstance(saved_disabled, str):
            saved_disabled = [saved_disabled] if saved_disabled else []
        self.disabled_formats: Set[str] = {str(x).upper() for x in (saved_disabled or []) if x}
        self._auto_hide_new_non_pdf: bool = False
        self.format_chips: Dict[str, FormatToggleChip] = {}

        self.file_items: Dict[str, Dict[str, Any]] = {}
        self.worker: Optional[QThread] = None

        self.setup_ui()
        self.setup_menu()
        self.load_printers()
        self.rebuild_format_toggles()

    def setup_menu(self):
        menu_bar = self.menuBar()

        # -------------------------------------------------------------------
        # Menü: Ablage
        # -------------------------------------------------------------------
        file_menu = menu_bar.addMenu("Ablage")
        
        act_add_files = QAction(get_icon("add_files.svg"), "Dateien hinzufügen...", self)
        act_add_files.setShortcut(QKeySequence.Open)
        act_add_files.triggered.connect(self.add_files_dialog)
        file_menu.addAction(act_add_files)

        act_add_folder = QAction(get_icon("add_folder.svg"), "Ordner hinzufügen...", self)
        act_add_folder.setShortcut(QKeySequence("Ctrl+Shift+O"))
        act_add_folder.triggered.connect(self.add_folder_dialog)
        file_menu.addAction(act_add_folder)

        file_menu.addSeparator()

        act_conv = QAction(get_icon("convert.svg"), "Alle Dateien als PDF konvertieren", self)
        act_conv.setShortcut(QKeySequence("Ctrl+K"))
        act_conv.triggered.connect(self.start_conversion)
        file_menu.addAction(act_conv)

        act_print = QAction(get_icon("print.svg"), "PDFs drucken...", self)
        act_print.setShortcut(QKeySequence.Print)
        act_print.triggered.connect(self.start_printing)
        file_menu.addAction(act_print)

        file_menu.addSeparator()

        act_close = QAction("Fenster schließen", self)
        act_close.setShortcut(QKeySequence.Close)
        act_close.triggered.connect(self.close)
        file_menu.addAction(act_close)

        # -------------------------------------------------------------------
        # Menü: Bearbeiten
        # -------------------------------------------------------------------
        edit_menu = menu_bar.addMenu("Bearbeiten")

        act_sel_all = QAction(get_icon("select_all.svg"), "Alle zum Drucken auswählen", self)
        act_sel_all.setShortcut(QKeySequence.SelectAll)
        act_sel_all.triggered.connect(self.select_all_for_print)
        edit_menu.addAction(act_sel_all)

        act_desel_all = QAction(get_icon("deselect_all.svg"), "Auswahl aufheben", self)
        act_desel_all.setShortcut(QKeySequence("Ctrl+Shift+A"))
        act_desel_all.triggered.connect(self.deselect_all_for_print)
        edit_menu.addAction(act_desel_all)

        edit_menu.addSeparator()

        act_remove = QAction(get_icon("delete.svg"), "Aus Liste entfernen", self)
        act_remove.setShortcut(QKeySequence.Delete)
        act_remove.triggered.connect(self.remove_selected_from_list)
        edit_menu.addAction(act_remove)

        act_clear = QAction(get_icon("clear.svg"), "Liste leeren", self)
        act_clear.triggered.connect(self.clear_list)
        edit_menu.addAction(act_clear)

        # -------------------------------------------------------------------
        # Menü: Hilfe & Version
        # -------------------------------------------------------------------
        help_menu = menu_bar.addMenu("Hilfe")
        
        act_about = QAction(get_icon("info.svg"), f"Über {APP_NAME} (v{APP_VERSION})...", self)
        act_about.setMenuRole(QAction.AboutRole)
        act_about.triggered.connect(lambda: self.open_about_dialog(1))
        help_menu.addAction(act_about)

        act_changelog = QAction(get_icon("changelog.svg"), "Changelog anzeigen...", self)
        act_changelog.triggered.connect(lambda: self.open_about_dialog(0))
        help_menu.addAction(act_changelog)

        help_menu.addSeparator()

        act_git = QAction(get_icon("github.svg"), "GitHub Repository öffnen", self)
        act_git.triggered.connect(lambda: QDesktopServices.openUrl(QUrl(APP_GITHUB)))
        help_menu.addAction(act_git)

        act_rel = QAction(get_icon("download.svg"), "GitHub Releases & Downloads", self)
        act_rel.triggered.connect(lambda: QDesktopServices.openUrl(QUrl(f"{APP_GITHUB}/releases")))
        help_menu.addAction(act_rel)

    def open_about_dialog(self, initial_tab=0):
        dlg = AboutChangelogDialog(self, initial_tab=initial_tab)
        dlg.exec()

    def setup_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(16, 14, 16, 14)
        main_layout.setSpacing(10)

        # -------------------------------------------------------------------
        # 1. Konfigurations-Bereich
        # -------------------------------------------------------------------
        cfg_group = QGroupBox("PDF- & Druck-Einstellungen")
        cfg_layout = QVBoxLayout(cfg_group)
        cfg_layout.setSpacing(8)

        # Zeile 1
        row1 = QHBoxLayout()
        row1.setSpacing(12)

        lbl_footer = QLabel("Fußzeile (links):")
        lbl_footer.setStyleSheet("font-weight: bold;")
        self.txt_footer = QLineEdit("Code-Dokumentation")
        self.txt_footer.setPlaceholderText("z.B. Vertraulich oder Projektname")
        self.txt_footer.setFixedWidth(200)

        lbl_printer = QLabel("Drucker:")
        lbl_printer.setStyleSheet("font-weight: bold;")
        self.combo_printer = QComboBox()
        self.combo_printer.setMinimumWidth(260)

        self.btn_reload_printers = QPushButton()
        self.btn_reload_printers.setIcon(get_icon("refresh.svg"))
        self.btn_reload_printers.setToolTip("Druckerliste aktualisieren")
        self.btn_reload_printers.setFixedSize(30, 30)
        self.btn_reload_printers.clicked.connect(self.load_printers)

        row1.addWidget(lbl_footer)
        row1.addWidget(self.txt_footer)
        row1.addSpacing(16)
        row1.addWidget(lbl_printer)
        row1.addWidget(self.combo_printer)
        row1.addWidget(self.btn_reload_printers)
        row1.addStretch()
        cfg_layout.addLayout(row1)

        # Zeile 2
        row2 = QHBoxLayout()
        row2.setSpacing(12)

        lbl_style = QLabel("Syntax-Farbschema:")
        self.combo_style = QComboBox()
        self.combo_style.addItems(["friendly", "default", "colorful", "bw"])
        self.combo_style.setFixedWidth(120)

        self.chk_duplex = QCheckBox("Beidseitig drucken (Duplex)")
        self.chk_duplex.setChecked(True)

        lbl_copies = QLabel("Kopien:")
        self.spin_copies = QSpinBox()
        self.spin_copies.setRange(1, 99)
        self.spin_copies.setValue(1)
        self.spin_copies.setFixedWidth(65)

        info_box = QHBoxLayout()
        info_box.setSpacing(5)
        lbl_info_icon = QLabel()
        lbl_info_icon.setPixmap(get_icon("info.svg").pixmap(14, 14))
        lbl_info = QLabel("DIN-A4 Kopfzeile enthält automatisch den vollständigen Ordner-Pfad.")
        lbl_info.setStyleSheet("color: #64748b; font-size: 11px;")
        info_box.addWidget(lbl_info_icon)
        info_box.addWidget(lbl_info)

        row2.addWidget(lbl_style)
        row2.addWidget(self.combo_style)
        row2.addSpacing(16)
        row2.addWidget(self.chk_duplex)
        row2.addSpacing(16)
        row2.addWidget(lbl_copies)
        row2.addWidget(self.spin_copies)
        row2.addStretch()
        row2.addLayout(info_box)
        cfg_layout.addLayout(row2)

        main_layout.addWidget(cfg_group)

        # -------------------------------------------------------------------
        # 2. Dateiverwaltungsleiste
        # -------------------------------------------------------------------
        btn_bar = QHBoxLayout()
        btn_bar.setSpacing(8)

        self.btn_add_files = QPushButton("Dateien hinzufügen...")
        self.btn_add_files.setIcon(get_icon("add_files.svg"))
        self.btn_add_files.setIconSize(QSize(18, 18))
        self.btn_add_files.clicked.connect(self.add_files_dialog)

        self.btn_add_folder = QPushButton("Ordner hinzufügen...")
        self.btn_add_folder.setIcon(get_icon("add_folder.svg"))
        self.btn_add_folder.setIconSize(QSize(18, 18))
        self.btn_add_folder.clicked.connect(self.add_folder_dialog)

        self.btn_remove = QPushButton("Aus Liste entfernen")
        self.btn_remove.setIcon(get_icon("delete.svg"))
        self.btn_remove.setIconSize(QSize(18, 18))
        self.btn_remove.clicked.connect(self.remove_selected_from_list)

        self.btn_clear = QPushButton("Liste leeren")
        self.btn_clear.setIcon(get_icon("clear.svg"))
        self.btn_clear.setIconSize(QSize(18, 18))
        self.btn_clear.clicked.connect(self.clear_list)

        dnd_box = QHBoxLayout()
        dnd_box.setSpacing(6)
        lbl_dnd_icon = QLabel()
        lbl_dnd_icon.setPixmap(get_icon("lightbulb.svg").pixmap(16, 16))
        lbl_dnd_hint = QLabel("Dateien oder Ordner einfach per Drag & Drop hier hineinziehen!")
        lbl_dnd_hint.setStyleSheet("color: #2563eb; font-style: italic; font-size: 11px;")
        dnd_box.addWidget(lbl_dnd_icon)
        dnd_box.addWidget(lbl_dnd_hint)

        btn_bar.addWidget(self.btn_add_files)
        btn_bar.addWidget(self.btn_add_folder)
        btn_bar.addSpacing(10)
        btn_bar.addWidget(self.btn_remove)
        btn_bar.addWidget(self.btn_clear)
        btn_bar.addStretch()
        btn_bar.addLayout(dnd_box)
        main_layout.addLayout(btn_bar)

        # -------------------------------------------------------------------
        # 2b. Dateiformat-Toggles (Filter)
        # -------------------------------------------------------------------
        self.filter_group = QGroupBox("Dateiformate anzeigen (Toggles)")
        filter_layout = QVBoxLayout(self.filter_group)
        filter_layout.setContentsMargins(10, 8, 10, 8)
        filter_layout.setSpacing(6)

        filter_top = QHBoxLayout()
        filter_top.setSpacing(6)

        self.btn_filter_all = QPushButton("Alle ein")
        self.btn_filter_all.setToolTip("Alle Dateiformate anzeigen")
        self.btn_filter_all.clicked.connect(self.enable_all_formats)

        self.btn_filter_only_pdf = QPushButton("Nur PDF")
        self.btn_filter_only_pdf.setToolTip("Nur PDF-Dateien anzeigen (alle anderen Formate ausblenden)")
        self.btn_filter_only_pdf.clicked.connect(self.show_only_pdf_format)

        self.btn_filter_no_pdf = QPushButton("Ohne PDF")
        self.btn_filter_no_pdf.setToolTip("PDF-Dateien ausblenden und nur Code-/Textdateien anzeigen")
        self.btn_filter_no_pdf.clicked.connect(self.hide_pdf_format)

        for b in (self.btn_filter_all, self.btn_filter_only_pdf, self.btn_filter_no_pdf):
            b.setStyleSheet("padding: 3px 9px; font-size: 11px;")

        self.lbl_filter_summary = QLabel("Alle Formate aktiv")
        self.lbl_filter_summary.setStyleSheet("color: #64748b; font-size: 11px;")

        filter_top.addWidget(self.btn_filter_all)
        filter_top.addWidget(self.btn_filter_only_pdf)
        filter_top.addWidget(self.btn_filter_no_pdf)
        filter_top.addSpacing(10)
        filter_top.addWidget(self.lbl_filter_summary)
        filter_top.addStretch()
        filter_layout.addLayout(filter_top)

        self.filter_flow_widget = QWidget()
        self.filter_flow_widget.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        self.filter_flow_layout = FlowLayout(self.filter_flow_widget, margin=0, spacing=6)
        filter_layout.addWidget(self.filter_flow_widget)

        main_layout.addWidget(self.filter_group)

        # -------------------------------------------------------------------
        # 3. Datei-Tabelle mit frei anpassbaren Spaltenbreiten
        # -------------------------------------------------------------------
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels([
            "Drucken", "Dateiname", "Dateityp", "Ordner-Name", "Ordner-Pfad", "Seiten", "Status", "PDF-Pfad"
        ])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)

        # Alle Spaltenbreiten mit der Maus stufenlos veränderbar machen
        header = self.table.horizontalHeader()
        for col_idx in range(8):
            header.setSectionResizeMode(col_idx, QHeaderView.Interactive)
        header.setSectionsMovable(True)

        self.table.setColumnWidth(0, 65)   # Checkbox
        self.table.setColumnWidth(1, 170)  # Dateiname
        self.table.setColumnWidth(2, 70)   # Typ
        self.table.setColumnWidth(3, 140)  # Ordner-Name
        self.table.setColumnWidth(4, 250)  # Ordner-Pfad (vollständig sichtbar & vergrößerbar)
        self.table.setColumnWidth(5, 65)   # Seiten
        self.table.setColumnWidth(6, 125)  # Status
        self.table.setColumnWidth(7, 240)  # PDF-Pfad

        self.table.itemClicked.connect(self.on_table_item_clicked)
        self.table.itemDoubleClicked.connect(self.on_table_double_clicked)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.show_context_menu)

        main_layout.addWidget(self.table, 1)

        # -------------------------------------------------------------------
        # 4. Konvertierungsleiste
        # -------------------------------------------------------------------
        conv_bar = QHBoxLayout()
        conv_bar.setSpacing(10)

        self.btn_convert = QPushButton("Alle Dateien als DIN-A4 PDF konvertieren")
        self.btn_convert.setIcon(get_icon("convert.svg"))
        self.btn_convert.setIconSize(QSize(20, 20))
        self.btn_convert.setStyleSheet("font-weight: bold; padding: 6px 12px;")
        self.btn_convert.clicked.connect(self.start_conversion)

        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)

        self.lbl_status = QLabel("Bereit – keine Dateien geladen")
        self.lbl_status.setStyleSheet("color: #475569;")

        conv_bar.addWidget(self.btn_convert)
        conv_bar.addWidget(self.progress_bar, 1)
        conv_bar.addWidget(self.lbl_status)
        main_layout.addLayout(conv_bar)

        # -------------------------------------------------------------------
        # 5. Druckleiste
        # -------------------------------------------------------------------
        print_group = QGroupBox("Druckauswahl & Druckauftrag")
        print_layout = QHBoxLayout(print_group)
        print_layout.setSpacing(8)

        self.btn_sel_all = QPushButton("Alle auswählen")
        self.btn_sel_all.setIcon(get_icon("select_all.svg"))
        self.btn_sel_all.clicked.connect(self.select_all_for_print)

        self.btn_desel_all = QPushButton("Auswahl aufheben")
        self.btn_desel_all.setIcon(get_icon("deselect_all.svg"))
        self.btn_desel_all.clicked.connect(self.deselect_all_for_print)

        # Button: PDFs drucken
        self.btn_print = QPushButton("PDFs drucken")
        self.btn_print.setIcon(get_icon("print.svg"))
        self.btn_print.setIconSize(QSize(18, 18))
        self.btn_print.setStyleSheet("font-weight: bold; padding: 6px 14px;")
        self.btn_print.clicked.connect(self.start_printing)

        self.btn_preview = QPushButton("In Vorschau öffnen")
        self.btn_preview.setIcon(get_icon("preview.svg"))
        self.btn_preview.clicked.connect(self.open_current_in_preview)

        self.btn_finder = QPushButton("Im Finder zeigen")
        self.btn_finder.setIcon(get_icon("finder.svg"))
        self.btn_finder.clicked.connect(self.reveal_current_in_finder)

        # Hinweis "x Dateien zum Drucken" - Reiner weißer Text, sieht NICHT wie ein Button aus
        self.lbl_selection_count = QLabel("0 Dateien zum Drucken")
        self.lbl_selection_count.setStyleSheet(
            "color: #ffffff; font-size: 13px; font-weight: bold; background: transparent; border: none; padding: 0;"
        )

        print_layout.addWidget(self.btn_sel_all)
        print_layout.addWidget(self.btn_desel_all)
        print_layout.addSpacing(10)
        print_layout.addWidget(self.btn_print)
        print_layout.addWidget(self.btn_preview)
        print_layout.addWidget(self.btn_finder)
        print_layout.addStretch()
        print_layout.addWidget(self.lbl_selection_count)

        main_layout.addWidget(print_group)

    # -----------------------------------------------------------------------
    # Drag & Drop Events
    # -----------------------------------------------------------------------
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        paths = []
        for url in event.mimeData().urls():
            local_path = url.toLocalFile()
            if local_path:
                paths.append(local_path)
        if paths:
            self.add_paths(paths)
            event.acceptProposedAction()

    # -----------------------------------------------------------------------
    # Drucker laden
    # -----------------------------------------------------------------------
    def load_printers(self):
        printers, default_p = get_installed_printers()
        self.combo_printer.clear()
        if default_p:
            self.combo_printer.addItem(f"Standard: {default_p}", default_p)
        for p in printers:
            if p != default_p:
                self.combo_printer.addItem(p, p)
        if self.combo_printer.count() == 0:
            self.combo_printer.addItem("Standarddrucker", None)

    def get_selected_printer_name(self) -> Optional[str]:
        data = self.combo_printer.currentData()
        if data:
            return data
        txt = self.combo_printer.currentText()
        if txt.startswith("Standard: "):
            return txt.replace("Standard: ", "").strip()
        if txt == "Standarddrucker":
            return None
        return txt

    # -----------------------------------------------------------------------
    # Dateien & Ordner hinzufügen
    # -----------------------------------------------------------------------
    def add_files_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Code- & PDF-Dateien auswählen",
            "",
            "Alle unterstützten Dateien (*.*);;PDF-Dateien (*.pdf);;Python (*.py);;Web (*.html *.css *.js *.ts);;JSON / YAML (*.json *.yaml *.yml)"
        )
        if files:
            self.add_paths(files)

    def add_folder_dialog(self):
        folder = QFileDialog.getExistingDirectory(self, "Ordner mit Code- oder PDF-Dateien auswählen")
        if folder:
            self.add_paths([folder])

    def add_paths(self, paths: List[str]):
        added = 0
        for p in paths:
            p = os.path.abspath(p)
            if os.path.isdir(p):
                for f in scan_directory(p, include_pdfs=True):
                    if self._add_single_file(f):
                        added += 1
            elif os.path.isfile(p):
                if is_supported_file(p, include_pdfs=True):
                    if self._add_single_file(p):
                        added += 1

        self.rebuild_format_toggles()
        self.apply_format_filter()
        self._update_status_after_change(added=added)

    def _add_single_file(self, file_path: str) -> bool:
        if file_path in self.file_items:
            return False

        is_pdf = is_pdf_file(file_path)
        type_str = get_file_format_key(file_path)
        if self._auto_hide_new_non_pdf and type_str != "PDF":
            self.disabled_formats.add(type_str)

        folder_path = os.path.dirname(file_path)
        folder_name = os.path.basename(folder_path) or folder_path
        name = os.path.basename(file_path)

        if is_pdf:
            pdf_path = file_path
            has_pdf = True
            pages_str = get_pdf_page_count(pdf_path)
            status = "Bereit (PDF)"
        else:
            pdf_path = file_path + ".pdf"
            has_pdf = os.path.exists(pdf_path)
            pages_str = get_pdf_page_count(pdf_path) if has_pdf else "-"
            status = "Bereits konvertiert" if has_pdf else "Bereit"

        selected = True

        row = self.table.rowCount()
        self.table.insertRow(row)

        chk_item = QTableWidgetItem()
        chk_item.setCheckState(Qt.Checked if selected else Qt.Unchecked)
        chk_item.setTextAlignment(Qt.AlignCenter)

        name_item = QTableWidgetItem(name)
        name_item.setData(Qt.UserRole, file_path)
        name_item.setIcon(get_icon("file_pdf.svg" if is_pdf else "file_code.svg"))
        kind_label = "PDF-Datei" if is_pdf else "Datei"
        name_item.setToolTip(f"{kind_label}: {name}\nVollständiger Pfad:\n{file_path}")

        type_item = QTableWidgetItem(type_str)
        type_item.setTextAlignment(Qt.AlignCenter)

        folder_name_item = QTableWidgetItem(folder_name)
        folder_name_item.setIcon(get_icon("folder.svg"))
        folder_name_item.setToolTip(f"Ordner: {folder_name}\nVollständiger Pfad:\n{folder_path}")

        folder_item = QTableWidgetItem(folder_path)
        folder_item.setToolTip(f"Vollständiger Ordner-Pfad:\n{folder_path}")

        pages_item = QTableWidgetItem(pages_str)
        pages_item.setTextAlignment(Qt.AlignCenter)

        status_item = QTableWidgetItem(status)
        status_item.setTextAlignment(Qt.AlignCenter)

        pdf_item = QTableWidgetItem(pdf_path if has_pdf else "-")
        pdf_item.setToolTip(f"Vollständiger PDF-Pfad:\n{pdf_path if has_pdf else 'Noch nicht generiert'}")

        self.table.setItem(row, 0, chk_item)
        self.table.setItem(row, 1, name_item)
        self.table.setItem(row, 2, type_item)
        self.table.setItem(row, 3, folder_name_item)
        self.table.setItem(row, 4, folder_item)
        self.table.setItem(row, 5, pages_item)
        self.table.setItem(row, 6, status_item)
        self.table.setItem(row, 7, pdf_item)

        self.file_items[file_path] = {
            "row": row,
            "path": file_path,
            "folder": folder_path,
            "folder_name": folder_name,
            "name": name,
            "type": type_str,
            "is_pdf": is_pdf,
            "selected": selected,
            "status": status,
            "pages": pages_str,
            "pdf_path": pdf_path if has_pdf else ""
        }
        return True

    def remove_selected_from_list(self):
        selected_rows = sorted(set(idx.row() for idx in self.table.selectedIndexes()), reverse=True)
        if not selected_rows:
            return
        for r in selected_rows:
            name_item = self.table.item(r, 1)
            path_to_remove = name_item.data(Qt.UserRole) if name_item else None
            if not path_to_remove:
                for p, item in self.file_items.items():
                    if item["row"] == r:
                        path_to_remove = p
                        break
            if path_to_remove and path_to_remove in self.file_items:
                del self.file_items[path_to_remove]
            self.table.removeRow(r)

        self._reindex_rows()
        self.rebuild_format_toggles()
        self.apply_format_filter()
        self._update_status_after_change()

    def clear_list(self):
        self.table.setRowCount(0)
        self.file_items.clear()
        self.rebuild_format_toggles()
        self.apply_format_filter()
        self.lbl_status.setText("Liste geleert.")

    def _reindex_rows(self):
        for r in range(self.table.rowCount()):
            name_item = self.table.item(r, 1)
            if name_item:
                p = name_item.data(Qt.UserRole)
                if not p:
                    folder_item = self.table.item(r, 4)
                    if folder_item:
                        p = os.path.join(folder_item.text(), name_item.text())
                if p and p in self.file_items:
                    self.file_items[p]["row"] = r

    # -----------------------------------------------------------------------
    # Dateiformat-Filter & Toggles
    # -----------------------------------------------------------------------
    def _save_filter_settings(self):
        self.settings.setValue("filter/disabled_formats", sorted(self.disabled_formats))

    def is_format_visible(self, item: Dict[str, Any]) -> bool:
        return item["type"] not in self.disabled_formats

    def rebuild_format_toggles(self):
        counts: Dict[str, int] = {}
        for it in self.file_items.values():
            fmt = it["type"]
            counts[fmt] = counts.get(fmt, 0) + 1

        # PDF immer anzeigen, plus alle aktuell geladenen Formate und gespeicherten Deaktivierungen
        all_formats = {"PDF"} | set(counts.keys()) | self.disabled_formats
        sorted_formats = sorted(all_formats, key=lambda x: (0 if x == "PDF" else 1, x))

        # Bestehende Chips entfernen
        while self.filter_flow_layout.count():
            child = self.filter_flow_layout.takeAt(0)
            w = child.widget() if child else None
            if w:
                w.setParent(None)
                w.deleteLater()
        self.format_chips.clear()

        for fmt in sorted_formats:
            cnt = counts.get(fmt, 0)
            is_enabled = fmt not in self.disabled_formats
            chip = FormatToggleChip(fmt, count=cnt, checked=is_enabled, parent=self.filter_flow_widget)
            chip.toggled.connect(self.on_format_toggled)
            self.filter_flow_layout.addWidget(chip)
            self.format_chips[fmt] = chip

        self.filter_flow_widget.updateGeometry()
        self.filter_group.updateGeometry()

    def on_format_toggled(self, fmt: str, is_enabled: bool):
        if is_enabled:
            self.disabled_formats.discard(fmt)
            if fmt != "PDF":
                self._auto_hide_new_non_pdf = False
        else:
            self.disabled_formats.add(fmt)

        self._save_filter_settings()
        self.apply_format_filter()
        self._update_status_after_change()

    def enable_all_formats(self):
        self._auto_hide_new_non_pdf = False
        self.disabled_formats.clear()
        self._save_filter_settings()
        for chip in self.format_chips.values():
            chip.setChecked(True)
        self.apply_format_filter()
        self._update_status_after_change()

    def show_only_pdf_format(self):
        self._auto_hide_new_non_pdf = True
        self.disabled_formats.discard("PDF")
        for fmt in self.format_chips.keys():
            if fmt != "PDF":
                self.disabled_formats.add(fmt)
        for it in self.file_items.values():
            if it["type"] != "PDF":
                it["type"] in self.disabled_formats or self.disabled_formats.add(it["type"])
        self._save_filter_settings()
        for fmt, chip in self.format_chips.items():
            chip.setChecked(fmt == "PDF")
        self.apply_format_filter()
        self._update_status_after_change()

    def hide_pdf_format(self):
        self._auto_hide_new_non_pdf = False
        self.disabled_formats = {"PDF"}
        self._save_filter_settings()
        for fmt, chip in self.format_chips.items():
            chip.setChecked(fmt != "PDF")
        self.apply_format_filter()
        self._update_status_after_change()

    def apply_format_filter(self):
        visible_count = 0
        total_count = len(self.file_items)

        for it in self.file_items.values():
            visible = self.is_format_visible(it)
            self.table.setRowHidden(it["row"], not visible)
            if visible:
                visible_count += 1

        hidden_count = total_count - visible_count
        if total_count == 0:
            if self.disabled_formats:
                hidden_fmts = ", ".join(sorted(self.disabled_formats))
                self.lbl_filter_summary.setText(f"Ausgeblendet: {hidden_fmts}")
                self.lbl_filter_summary.setStyleSheet("color: #f59e0b; font-size: 11px; font-weight: bold;")
            else:
                self.lbl_filter_summary.setText("Alle Formate aktiv")
                self.lbl_filter_summary.setStyleSheet("color: #64748b; font-size: 11px;")
        elif hidden_count > 0:
            self.lbl_filter_summary.setText(
                f"{visible_count} von {total_count} Dateien sichtbar ({hidden_count} ausgeblendet)"
            )
            self.lbl_filter_summary.setStyleSheet("color: #f59e0b; font-size: 11px; font-weight: bold;")
        else:
            self.lbl_filter_summary.setText(f"Alle {total_count} Dateien sichtbar")
            self.lbl_filter_summary.setStyleSheet("color: #22c55e; font-size: 11px;")

        self.update_selection_label()

    def _update_status_after_change(self, added: Optional[int] = None):
        total = len(self.file_items)
        visible = sum(1 for it in self.file_items.values() if self.is_format_visible(it))
        hidden = total - visible

        if total == 0:
            self.lbl_status.setText("Bereit – keine Dateien geladen")
            return

        parts = [f"{visible} von {total} Datei(en) sichtbar"] if hidden > 0 else [f"{total} Datei(en) in der Liste"]
        if added is not None:
            parts.append(f"({added} neu hinzugefügt)")
        elif hidden > 0:
            parts.append(f"({hidden} durch Filter ausgeblendet)")
        self.lbl_status.setText(" ".join(parts) + ".")

    # -----------------------------------------------------------------------
    # Auswahl-Interaktionen
    # -----------------------------------------------------------------------
    def on_table_item_clicked(self, item: QTableWidgetItem):
        if item.column() == 0:
            row = item.row()
            is_checked = (item.checkState() == Qt.Checked)
            for it in self.file_items.values():
                if it["row"] == row:
                    it["selected"] = is_checked
                    break
            self.update_selection_label()

    def select_all_for_print(self):
        for it in self.file_items.values():
            if self.is_format_visible(it):
                it["selected"] = True
                chk = self.table.item(it["row"], 0)
                if chk:
                    chk.setCheckState(Qt.Checked)
        self.update_selection_label()

    def deselect_all_for_print(self):
        for it in self.file_items.values():
            if self.is_format_visible(it):
                it["selected"] = False
                chk = self.table.item(it["row"], 0)
                if chk:
                    chk.setCheckState(Qt.Unchecked)
        self.update_selection_label()

    def update_selection_label(self):
        visible_items = [it for it in self.file_items.values() if self.is_format_visible(it)]
        count = sum(1 for it in visible_items if it["selected"])
        total = len(visible_items)
        self.lbl_selection_count.setText(f"{count} von {total} Dateien zum Drucken")

    # -----------------------------------------------------------------------
    # Vorschau & Finder Integration
    # -----------------------------------------------------------------------
    def on_table_double_clicked(self, item: QTableWidgetItem):
        row = item.row()
        for it in self.file_items.values():
            if it["row"] == row:
                if it["pdf_path"] and os.path.exists(it["pdf_path"]):
                    open_in_preview(it["pdf_path"])
                else:
                    subprocess.run(["open", it["path"]], check=False)
                break

    def open_current_in_preview(self):
        curr_row = self.table.currentRow()
        if curr_row < 0:
            QMessageBox.information(self, "Vorschau", "Bitte wählen Sie eine Zeile in der Tabelle aus.")
            return
        for it in self.file_items.values():
            if it["row"] == curr_row:
                if it["pdf_path"] and os.path.exists(it["pdf_path"]):
                    open_in_preview(it["pdf_path"])
                else:
                    QMessageBox.warning(self, "Nicht konvertiert", f"Für '{it['name']}' existiert noch kein PDF.")
                break

    def reveal_current_in_finder(self):
        curr_row = self.table.currentRow()
        if curr_row < 0:
            return
        for it in self.file_items.values():
            if it["row"] == curr_row:
                target = it["pdf_path"] if (it["pdf_path"] and os.path.exists(it["pdf_path"])) else it["path"]
                reveal_in_finder(target)
                break

    def copy_current_folder_name(self):
        curr_row = self.table.currentRow()
        if curr_row >= 0:
            for it in self.file_items.values():
                if it["row"] == curr_row:
                    fn = it.get("folder_name", os.path.basename(it["folder"]))
                    QApplication.clipboard().setText(fn)
                    self.lbl_status.setText(f"Ordner-Name kopiert: {fn}")
                    break

    def copy_current_folder_path(self):
        curr_row = self.table.currentRow()
        if curr_row >= 0:
            for it in self.file_items.values():
                if it["row"] == curr_row:
                    QApplication.clipboard().setText(it["folder"])
                    self.lbl_status.setText(f"Ordner-Pfad kopiert: {it['folder']}")
                    break

    def copy_current_pdf_path(self):
        curr_row = self.table.currentRow()
        if curr_row >= 0:
            for it in self.file_items.values():
                if it["row"] == curr_row:
                    p = it["pdf_path"] or it["path"]
                    QApplication.clipboard().setText(p)
                    self.lbl_status.setText(f"Pfad kopiert: {p}")
                    break

    def show_context_menu(self, pos):
        item = self.table.itemAt(pos)
        if not item:
            return
        menu = QMenu(self)
        act_preview = QAction(get_icon("preview.svg"), "In Vorschau öffnen", self)
        act_preview.triggered.connect(self.open_current_in_preview)
        act_finder = QAction(get_icon("finder.svg"), "Im Finder zeigen", self)
        act_finder.triggered.connect(self.reveal_current_in_finder)

        act_copy_name = QAction(get_icon("folder.svg"), "Ordner-Name kopieren", self)
        act_copy_name.triggered.connect(self.copy_current_folder_name)

        act_copy_folder = QAction(get_icon("copy.svg"), "Ordner-Pfad kopieren", self)
        act_copy_folder.triggered.connect(self.copy_current_folder_path)

        act_copy_pdf = QAction(get_icon("copy.svg"), "PDF-Pfad kopieren", self)
        act_copy_pdf.triggered.connect(self.copy_current_pdf_path)

        act_remove = QAction(get_icon("delete.svg"), "Aus Liste entfernen", self)
        act_remove.triggered.connect(self.remove_selected_from_list)

        menu.addAction(act_preview)
        menu.addAction(act_finder)
        menu.addSeparator()
        menu.addAction(act_copy_name)
        menu.addAction(act_copy_folder)
        menu.addAction(act_copy_pdf)
        menu.addSeparator()
        menu.addAction(act_remove)
        menu.exec(self.table.viewport().mapToGlobal(pos))

    # -----------------------------------------------------------------------
    # Konvertierung (QThread)
    # -----------------------------------------------------------------------
    def start_conversion(self):
        if not self.file_items:
            QMessageBox.information(self, "Keine Dateien", "Bitte fügen Sie zuerst Code- oder PDF-Dateien oder Ordner hinzu.")
            return

        visible_items = [it for it in self.file_items.values() if self.is_format_visible(it)]
        if not visible_items:
            QMessageBox.information(
                self,
                "Keine sichtbaren Dateien",
                "Durch die aktiven Format-Toggles sind aktuell keine Dateien sichtbar.\n"
                "Bitte aktivieren Sie mindestens ein Dateiformat."
            )
            return

        to_convert = [it for it in visible_items if not it.get("is_pdf", False)]
        if not to_convert:
            QMessageBox.information(
                self,
                "Bereits PDF",
                "Alle aktuell sichtbaren Dateien sind bereits PDFs – es muss nichts konvertiert werden.\n"
                "Sie können die gewünschten PDFs direkt über „PDFs drucken“ ausdrucken."
            )
            return

        footer_word = self.txt_footer.text().strip()
        style_name = self.combo_style.currentText().strip()

        self.btn_convert.setEnabled(False)
        self.btn_print.setEnabled(False)
        self.filter_group.setEnabled(False)
        self.progress_bar.setValue(0)

        self.worker = ConversionWorker(to_convert, footer_word, style_name)
        self.worker.progress.connect(self._on_conv_progress)
        self.worker.item_finished.connect(self._on_conv_item_finished)
        self.worker.finished_all.connect(self._on_conv_finished)
        self.worker.start()

    def _on_conv_progress(self, current: int, total: int, filename: str):
        self.lbl_status.setText(f"Konvertiere {current} von {total}: {filename}...")
        pct = int((current / total) * 100)
        self.progress_bar.setValue(pct)

    def _on_conv_item_finished(self, item: Dict[str, Any]):
        r = item["row"]
        # Spalte 0 (Checkbox)
        chk = self.table.item(r, 0)
        if chk:
            chk.setCheckState(Qt.Checked if item["selected"] else Qt.Unchecked)
        # Spalte 5 (Seiten)
        p_item = self.table.item(r, 5)
        if p_item:
            p_item.setText(item["pages"])
        # Spalte 6 (Status)
        s_item = self.table.item(r, 6)
        if s_item:
            s_item.setText(item["status"])
        # Spalte 7 (PDF-Pfad)
        pdf_item = self.table.item(r, 7)
        if pdf_item:
            pdf_item.setText(item["pdf_path"])
            pdf_item.setToolTip(f"Vollständiger PDF-Pfad:\n{item['pdf_path']}")
        self.update_selection_label()

    def _on_conv_finished(self, success: int, total: int):
        self.btn_convert.setEnabled(True)
        self.btn_print.setEnabled(True)
        self.filter_group.setEnabled(True)
        self.progress_bar.setValue(100)
        self.lbl_status.setText(f"Fertig: {success} von {total} Dateien als PDF konvertiert!")
        QMessageBox.information(
            self,
            "Konvertierung abgeschlossen",
            f"{success} von {total} Dateien wurden erfolgreich als DIN-A4 PDF im Quellordner gespeichert.\n\n"
            "Wählen Sie nun die Dateien aus, die Sie direkt drucken möchten."
        )

    # -----------------------------------------------------------------------
    # Drucken (QThread)
    # -----------------------------------------------------------------------
    def start_printing(self):
        selected_visible = [
            it for it in self.file_items.values()
            if self.is_format_visible(it) and it["selected"] and it["pdf_path"] and os.path.exists(it["pdf_path"])
        ]
        to_print = []
        seen_pdfs: Set[str] = set()
        for it in selected_visible:
            norm_pdf = os.path.abspath(it["pdf_path"])
            if norm_pdf not in seen_pdfs:
                seen_pdfs.add(norm_pdf)
                to_print.append(it)

        if not to_print:
            QMessageBox.warning(
                self,
                "Keine druckbereiten PDFs",
                "Es sind keine druckbereiten PDFs in den aktuell sichtbaren Zeilen ausgewählt.\n"
                "Bitte konvertieren Sie zuerst Code-Dateien oder wählen Sie vorhandene PDFs mit den Checkboxen aus."
            )
            return

        printer_name = self.get_selected_printer_name()
        printer_display = printer_name if printer_name else "Standarddrucker"
        copies = self.spin_copies.value()
        duplex = self.chk_duplex.isChecked()
        duplex_str = "Beidseitig (Duplex)" if duplex else "Einseitig"

        ret = QMessageBox.question(
            self,
            "Druckauftrag bestätigen",
            f"Möchten Sie {len(to_print)} PDF-Datei(en) drucken?\n\n"
            f"• Drucker: {printer_display}\n"
            f"• Modus: {duplex_str}\n"
            f"• Kopien: {copies}\n\n"
            "Jetzt drucken?",
            QMessageBox.Yes | QMessageBox.No
        )
        if ret != QMessageBox.Yes:
            return

        self.btn_print.setEnabled(False)
        self.btn_convert.setEnabled(False)
        self.filter_group.setEnabled(False)
        self.lbl_status.setText(f"Drucke {len(to_print)} Datei(en)...")

        self.worker = PrintingWorker(to_print, printer_name, copies, duplex)
        self.worker.progress.connect(lambda cur, tot, fn: self.lbl_status.setText(f"Drucke {cur}/{tot}: {fn}..."))
        self.worker.item_finished.connect(self._on_print_item_finished)
        self.worker.finished_all.connect(self._on_print_finished)
        self.worker.start()

    def _on_print_item_finished(self, item: Dict[str, Any]):
        norm_pdf = os.path.abspath(item["pdf_path"]) if item.get("pdf_path") else ""
        for it in self.file_items.values():
            if it["row"] == item["row"] or (norm_pdf and it.get("pdf_path") and os.path.abspath(it["pdf_path"]) == norm_pdf):
                it["status"] = item["status"]
                s_item = self.table.item(it["row"], 6)
                if s_item:
                    s_item.setText(item["status"])

    def _on_print_finished(self, success: int, total: int):
        self.btn_print.setEnabled(True)
        self.btn_convert.setEnabled(True)
        self.filter_group.setEnabled(True)
        self.lbl_status.setText(f"Druck abgeschlossen: {success} von {total} Aufträgen gesendet.")
        QMessageBox.information(
            self,
            "Druck abgeschlossen",
            f"{success} von {total} Druckaufträgen wurden erfolgreich an den Drucker übermittelt."
        )


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("VSCtoPDF")
    window = VSCtoPDFMainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
