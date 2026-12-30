"""Desktop review and import for Wrapper Offline 2.1.0."""

import os, sys
from pathlib import Path
from PyQt6.QtCore import QSize, Qt, QThread, pyqtSignal
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QLineEdit,
    QFileDialog,
    QTabWidget,
    QListWidget,
    QListWidgetItem,
    QComboBox,
    QCheckBox,
    QMessageBox,
    QPlainTextEdit,
    QDialog,
    QDialogButtonBox,
    QSplitter,
)
from sounds import SoundSearch, rank as audio_rank, category
from gallery import Portraits, Gallery
from components import ICONS, READY, WARN, UNKNOWN
from importer import Project, DROP, PENDING, USE, SKIP, KEEP, ORIGINAL, png, STORE


class Job(QThread):
    success = pyqtSignal(object)
    error = pyqtSignal(str)

    def run(self):
        try:
            self.success.emit(self.fn())
        except Exception as exc:
            self.error.emit(str(exc) or type(exc).__name__)


def row(layout, *widgets):
    line = QHBoxLayout()
    layout.addLayout(line)
    for widget in widgets:
        line.addWidget(widget)


def button(name, action):
    b = QPushButton(name)
    b.clicked.connect(action)
    return b


def picture():
    label = QLabel()
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setMinimumSize(180, 145)
    return label


def show_image(label, data):
    pix = QPixmap()
    if data and pix.loadFromData(data):
        label.setPixmap(
            pix.scaled(
                240,
                160,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
    else:
        label.setText("No preview available")


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("FlashThemes Importer  •  Wrapper Offline 2.1.0")
        self.resize(1150, 790)
        panel = QWidget()
        self.setCentralWidget(panel)
        layout = QVBoxLayout(panel)
        self.project = None
        self.job = None
        self.source = QLineEdit()
        self.target = QLineEdit()
        self.store = QLineEdit()
        default = (
            Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming"))
            / "wrapper-offline"
        )
        if (default / "_SAVED/database.json").is_file():
            self.target.setText(str(default))
        self.store.setPlaceholderText(
            "Optional • resources/static/store/"
            + STORE
            + " to check character parts and stock files"
        )
        for name, edit in [
            ("Export ZIP", self.source),
            ("Data folder", self.target),
            ("Theme store", self.store),
        ]:
            row(
                layout,
                QLabel(name),
                edit,
                button("Browse…", lambda _, e=edit: self.browse(e)),
            )
            edit.textChanged.connect(self.invalidate)
        self.status = QLabel(
            "Select a full export or a single movie ZIP. Close Wrapper before importing."
        )
        row(layout, button("Scan export", self.scan), self.status)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        movies = QWidget()
        v = QVBoxLayout(movies)
        self.movies = QListWidget()
        self.moviepic = picture()
        self.movies.currentRowChanged.connect(self.movie_changed)
        row(
            v,
            button("Select all", lambda: self.select(True)),
            button("Clear", lambda: self.select(False)),
            button("Movies only", lambda: self.select(True, False)),
            button("Starters only", lambda: self.select(True, True)),
        )
        row(v, self.movies, self.moviepic)
        self.tabs.addTab(movies, "Movies and starters")
        assets = QWidget()
        v = QVBoxLayout(assets)
        self.filter = QComboBox()
        self.filter.addItems(
            [WARN, "All", READY, UNKNOWN, "char", "prop", "bg", "sound", "effect"]
        )
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search names, IDs or movie titles")
        self.filter.currentIndexChanged.connect(self.refresh)
        self.search.textChanged.connect(self.refresh)
        row(v, self.filter, self.search)
        split = QSplitter()
        v.addWidget(split)
        self.assets = QListWidget()
        self.assets.setIconSize(QSize(44, 54))
        split.addWidget(self.assets)
        self.assets.currentItemChanged.connect(self.asset_changed)
        side = QWidget()
        split.addWidget(side)
        split.setSizes([450, 600])
        controls = QVBoxLayout(side)
        self.details = QLabel()
        self.details.setWordWrap(True)
        self.details.setTextFormat(Qt.TextFormat.PlainText)
        controls.addWidget(self.details)
        self.reason = QPlainTextEdit()
        self.reason.setReadOnly(True)
        self.reason.setMaximumHeight(104)
        controls.addWidget(self.reason)
        self.left = picture()
        self.right = picture()
        self.images = QWidget()
        images = QVBoxLayout(self.images)
        images.setContentsMargins(0, 0, 0, 0)
        row(images, QLabel("Source"), QLabel("Replacement"))
        row(images, self.left, self.right)
        controls.addWidget(self.images)
        self.sounds = SoundSearch()
        controls.addWidget(self.sounds, 1)
        self.scope = QComboBox()
        self.scope.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.scope.currentIndexChanged.connect(self.sync)
        row(controls, QLabel("Apply to"), self.scope)
        self.choices = QComboBox()
        self.choices.currentIndexChanged.connect(self.preview)
        self.sounds.picked.connect(
            lambda key: self.choices.setCurrentIndex(self.choices.findData(key))
        )
        self.choices.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.gallery_button = button("Browse characters…", self.browse_characters)
        row(controls, self.choices, self.gallery_button)
        self.gallery_button.hide()
        self.custom = button("Choose image…", self.image)
        self.stock_button = button("Installed file…", self.stock)
        row(
            controls, self.custom, self.stock_button, button("Apply choice", self.apply)
        )
        self.help = QLabel(
            "Remove element omits each occurrence. Skip holds back dependent movies. Character actions are preserved where possible. Check same-theme replacements first."
        )
        self.help.setWordWrap(True)
        controls.addWidget(self.help)
        controls.addStretch()
        self.tabs.addTab(assets, "Assets and replacements")
        self.library = QCheckBox("Include unused library assets")
        self.library.setChecked(True)
        self.arial = QCheckBox("Use Arial for all editable text")
        self.review = button("Review import…", self.plan)
        row(layout, self.library, self.arial, self.review)
        self.invalidate()

    def browse_characters(self):
        i = self.current()
        if not i or i.kind != "char":
            return
        n = self.scope.currentData()
        dialog = Gallery(
            self, self.portraits, i, None if n == -1 else n, self.choices.currentData()
        )
        if dialog.exec() and dialog.selected_key():
            self.choices.setCurrentIndex(self.choices.findData(dialog.selected_key()))
        dialog.deleteLater()

    def invalidate(self):
        self.portraits = None
        self.gallery_button.hide()
        self.project = None
        self.tabs.setEnabled(False)
        self.review.setEnabled(False)
        self.movies.clear()
        self.assets.clear()
        self.left.clear()
        self.right.clear()
        self.moviepic.clear()
        self.reason.clear()
        self.details.clear()
        self.scope.clear()
        self.choices.clear()

    def browse(self, e):
        path = (
            QFileDialog.getOpenFileName(self, "Open a FlashThemes export or movie ZIP", "", "ZIP (*.zip)")[0]
            if e is self.source
            else QFileDialog.getExistingDirectory(self, "Select folder", e.text())
        )
        if path:
            e.setText(path)

    def closeEvent(self, event):
        if self.job and self.job.isRunning():
            event.ignore()
        else:
            super().closeEvent(event)

    def run_job(self, msg, fn, done):
        self.centralWidget().setEnabled(False)
        self.status.setText(msg)
        self.job = Job(self)
        self.job.fn = fn
        self.done = done
        self.job.success.connect(self.completed)
        self.job.error.connect(self.failed)
        self.job.start()

    def completed(self, obj):
        self.job.wait()
        self.job.fn = None
        self.centralWidget().setEnabled(True)
        self.status.setText("Ready")
        self.done(obj)

    def failed(self, msg):
        self.job.wait()
        self.job.fn = None
        self.centralWidget().setEnabled(True)
        self.status.setText("Stopped")
        QMessageBox.warning(self, "Import stopped", msg)

    def scan(self):
        self.invalidate()
        args = [
            e.text().strip().strip('"') for e in (self.source, self.target, self.store)
        ]
        self.run_job(
            "Reading archives and checking references…",
            lambda: Project(*args),
            self.loaded,
        )

    def loaded(self, p):
        self.project = p
        self.portraits = Portraits(p)
        self.tabs.setEnabled(True)
        self.review.setEnabled(True)
        for n, m in enumerate(p.movies):
            item = QListWidgetItem(
                f"{n+1}. " + ("Starter" if m.starter else "Movie") + " • " + m.title
            )
            item.setCheckState(Qt.CheckState.Checked)
            self.movies.addItem(item)
        self.movies.setCurrentRow(0)
        self.update_summary()
        self.filter.setCurrentIndex(0)
        self.search.clear()
        self.refresh()
        self.tabs.setCurrentIndex(1)

    def select(self, yes, starter=None):
        for n, m in enumerate(self.project.movies):
            self.movies.item(n).setCheckState(
                Qt.CheckState.Checked
                if yes and starter in (None, m.starter)
                else Qt.CheckState.Unchecked
            )

    def movie_changed(self, n):
        if self.project and n >= 0:
            show_image(self.moviepic, self.project.movies[n].thumb)

    def update_summary(self):
        p = self.project
        levels = [p.assessment(i)[0] for i in p.items.values()]
        self.status.setText(
            f"{len(p.movies)} movies and starters   •   "
            + "    ".join(
                f"{ICONS[k]} {levels.count(k)} {k.lower()}"
                for k in (READY, WARN, UNKNOWN)
            )
        )
        for idx, m in enumerate(p.movies):
            level = max(
                (
                    p.health(
                        p.items[k], p.items[k].uses[idx] or p.items[k].choice, idx
                    )[0]
                    for k in set(m.refs.values())
                ),
                key=lambda v: {READY: 0, UNKNOWN: 1, WARN: 2}[v],
                default=READY,
            )
            item = self.movies.item(idx)
            item.setText(
                f"{ICONS[level]} {idx+1}. {'Starter' if m.starter else 'Movie'} • {m.title}"
            )
            item.setToolTip(level + " • referenced assets")

    def label(self, i):
        level, message = self.project.assessment(i)
        suffix = ""
        if level == WARN and i.kind == "char":
            suffix = "  •  " + message.splitlines()[0]
        return (
            f'{ICONS[level]}  {i.choice}{" *" if any(i.uses.values()) else ""}   •   {i.title}   [{i.key}]'
            + suffix
        )

    def refresh(self, *args):
        if not self.project:
            return
        self.assets.clear()
        f = self.filter.currentText()
        query = self.search.text().lower()
        for i in sorted(
            self.project.items.values(),
            key=lambda i: (i.choice != DROP, i.kind, i.title),
        ):
            level, message = self.project.assessment(i)
            if f in ICONS:
                if level != f:
                    continue
            elif f not in ("All", i.kind):
                continue
            if (
                query
                and query
                not in (
                    " ".join(
                        [i.key, i.title, message]
                        + [self.project.movies[n].title for n in i.uses]
                    )
                ).lower()
            ):
                continue
            entry = QListWidgetItem(self.label(i))
            if i.kind == "char":
                entry.setIcon(self.portraits.icon(i.key))
            entry.setToolTip(level + " • " + message)
            entry.setData(Qt.ItemDataRole.UserRole, i.key)
            self.assets.addItem(entry)
        self.assets.setCurrentRow(0)
        if not self.assets.count():
            self.custom.setEnabled(False)
            self.stock_button.setEnabled(False)
            self.details.setText(
                "No items need attention. Check Unverified for assets that could not be checked."
                if f == WARN and not query
                else "No matching assets."
            )
            self.reason.clear()

    def current(self):
        entry = self.assets.currentItem()
        if self.project and entry:
            return self.project.items[entry.data(Qt.ItemDataRole.UserRole)]

    def asset_changed(self, *args):
        i = self.current()
        self.scope.clear()
        self.choices.clear()
        self.gallery_button.setVisible(bool(i and i.kind == "char"))
        sound = bool(i and i.kind == "sound")
        self.images.setVisible(not sound)
        self.sounds.setVisible(sound)
        self.custom.setVisible(not sound)
        self.help.setVisible(not sound)
        if not i:
            self.details.clear()
            self.left.clear()
            self.right.clear()
            return
        self.details.setText(
            f'{i.title}  [{i.key}]\n{i.status or "User asset"} • Used in {len(i.uses)} movies/starters'
        )
        self.custom.setEnabled(i.kind in ("prop", "bg"))
        self.stock_button.setEnabled(
            bool(self.project.store) and i.kind in ("prop", "bg", "sound")
        )
        self.choices.setIconSize(QSize(38, 46) if i.kind == "char" else QSize(16, 16))
        if i.kind == "char":
            self.portraits.display(self.left, i.key)
        else:
            show_image(self.left, i.preview)
        self.scope.blockSignals(True)
        self.scope.addItem("Whole export", -1)
        for n in i.uses:
            level, _ = self.project.health(i, i.uses[n] or i.choice, n)
            self.scope.addItem(
                f"{ICONS[level]} {n+1}. {self.project.movies[n].title}", n
            )
        self.scope.blockSignals(False)
        self.choices.blockSignals(True)
        options = self.project.options(i)
        if i.kind == "char":

            def rank(key):
                dest = self.project.destination(key)
                if not dest:
                    return (-1, False)
                return (
                    {READY: 0, UNKNOWN: 1, WARN: 2}[self.project.health(i, key)[0]],
                    dest.info.get("themeId") != i.info.get("themeId"),
                )

            options.sort(key=rank)
        if sound:

            def order(key):
                dest = self.project.destination(key)
                return (1, audio_rank(i, dest)) if dest else (0,)

            options.sort(key=order)
            self.sounds.load(self.project, i, options)
            self.details.setText(
                f"{i.title}  [{i.key}]\n{category(i)} • {i.status or 'User asset'} • Used in {len(i.uses)} movies/starters"
            )
        for key in options:
            dest = self.project.destination(key)
            text = (
                key
                if not dest
                else f'{key} • {dest.info.get("themeId","")} {dest.title}'
            )
            if dest:
                level, note = self.project.health(i, key)
                text = ICONS[level] + " " + text
            if dest and i.kind == "char":
                icon = self.portraits.icon(key)
                self.choices.addItem(
                    icon, text + (" • No picture" if icon.isNull() else ""), key
                )
            else:
                self.choices.addItem(text, key)
        self.choices.blockSignals(False)
        self.sync()

    def sync(self, *args):
        i = self.current()
        n = self.scope.currentData()
        if not i or n is None:
            return
        self.choices.setCurrentIndex(self.choices.findData(i.uses.get(n) or i.choice))
        self.preview()

    def preview(self, *args):
        if self.project:
            key = self.choices.currentData()
            i = self.current()
            if i and i.kind == "sound":
                self.sounds.highlight(key)
            elif i and i.kind == "char" and key in self.portraits.keys:
                self.portraits.display(self.right, key)
            else:
                show_image(self.right, self.project.preview(key) if key else b"")
            if i and key:
                n = self.scope.currentData()
                level, message = self.project.health(i, key, None if n == -1 else n)
                source, details = self.project.health(
                    i, USE if i.info else KEEP, None if n == -1 else n
                )
                lines = [f"{ICONS[source]} Source • {details}"]
                if key not in (USE, KEEP, DROP, SKIP):
                    lines.append(f"{ICONS[level]} {key} • {message}")
                self.reason.setPlainText("\n".join(lines))

    def apply(self):
        i = self.current()
        key = self.choices.currentData()
        n = self.scope.currentData()
        if not i or not key:
            return
        if n == -1:
            i.choice = key
        else:
            i.uses[n] = "" if key == i.choice else key
        row = self.assets.currentRow()
        self.update_summary()
        self.refresh()
        for j in range(self.assets.count()):
            if self.assets.item(j).data(Qt.ItemDataRole.UserRole) == i.key:
                self.assets.setCurrentRow(j)
                break
        else:
            self.assets.setCurrentRow(min(row, self.assets.count() - 1))

    def stock(self):
        path = QFileDialog.getOpenFileName(
            self,
            "Installed replacement",
            str(self.project.store),
            (
                "Sounds (*.mp3 *.swf)"
                if self.current().kind == "sound"
                else "Assets (*.swf *.png *.jpg *.jpeg)"
            ),
        )[0]
        if not path:
            return
        try:
            i = self.current()
            n = self.scope.currentIndex()
            key = self.project.stock(i.kind, path)
            self.asset_changed()
            self.scope.setCurrentIndex(n)
            self.choices.setCurrentIndex(
                self.choices.findData(KEEP if key == i.key else key)
            )
        except Exception as exc:
            QMessageBox.warning(self, "Installed asset", str(exc))

    def image(self):
        path = QFileDialog.getOpenFileName(
            self, "Replacement image", "", "Images (*.png *.jpeg *.jpg *.webp)"
        )[0]
        if not path:
            return
        try:
            i = self.current()
            n = self.scope.currentIndex()
            key = self.project.add(
                i.kind, Path(path).stem + ".png", png(Path(path).read_bytes()), {}
            )
            if key == i.key:
                key = USE
            self.asset_changed()
            self.scope.setCurrentIndex(n)
            self.choices.setCurrentIndex(self.choices.findData(key))
        except Exception as exc:
            QMessageBox.warning(self, "Image", str(exc))

    def plan(self):
        p = self.project
        for n, m in enumerate(p.movies):
            m.selected = self.movies.item(n).checkState() == Qt.CheckState.Checked
        args = (self.library.isChecked(), self.arial.isChecked())
        self.run_job(
            "Preparing files and report. No database changes yet…",
            lambda: p.plan(*args),
            self.confirm,
        )

    def confirm(self, plan):
        box = QDialog(self)
        box.resize(820, 550)
        box.setWindowTitle("Review import")
        v = QVBoxLayout(box)
        v.addWidget(
            QLabel(
                "Close Wrapper Offline before continuing. Import creates new entries and backs up the database."
            )
        )
        report = QPlainTextEdit()
        report.setReadOnly(True)
        report.setPlainText(plan.report())
        v.addWidget(report)
        controls = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        controls.button(QDialogButtonBox.StandardButton.Ok).setText("Import now")
        controls.accepted.connect(box.accept)
        controls.rejected.connect(box.reject)
        v.addWidget(controls)
        if box.exec():
            self.run_job("Writing files…", plan.commit, self.finished)
        box.deleteLater()

    def finished(self, path):
        self.invalidate()
        self.status.setText("Import complete")
        QMessageBox.information(
            self, "Import complete", f"Backup and report saved in\n{path}"
        )


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = Window()
    window.show()
    if "--smoke-test" in sys.argv:
        app.processEvents()
        window.close()
        sys.exit(0)
    sys.exit(app.exec())
