"""Visual replacement picker. Keep the original asset keys even for identical titles."""

from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QIcon, QPixmap, QPainter, QColor
from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QListView,
    QCheckBox,
    QComboBox,
    QFrame,
    QPlainTextEdit,
)
from components import ICONS, READY, UNKNOWN, WARN

ROLE = Qt.ItemDataRole.UserRole


class Portraits:
    """Decode each portrait once per scan. Only borrow from matching XML."""

    def __init__(self, project):
        self.project = project
        self.cache = {}
        self.matches = {}
        self.keys = {}
        for group in (project.items, project.existing):
            for key, item in group.items():
                if item.kind != "char":
                    continue
                self.keys[key] = item
                if item.data:
                    self.matches.setdefault(item.data, []).append(key)

    def direct(self, key):
        if key not in self.cache:
            pix = QPixmap()
            try:
                data = self.project.preview(key)
            except OSError:
                data = None
            if data and pix.loadFromData(data):
                pix = pix.scaled(
                    260,
                    320,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            self.cache[key] = pix
        return self.cache[key]

    def get(self, key):
        pix = self.direct(key)
        if pix.isNull() and key in self.keys:
            for other in self.matches.get(self.keys[key].data, []):
                pix = self.direct(other)
                if not pix.isNull():
                    self.cache[key] = pix
                    break
        return pix

    def icon(self, key):
        return QIcon(self.get(key))

    def display(self, widget, key):
        widget.clear()
        if not key:
            return
        pix = self.get(key)
        if pix.isNull():
            widget.setText("No picture available")
        else:
            widget.setPixmap(
                pix.scaled(
                    QSize(200, 180),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )

    def card(self, key):
        pix = self.get(key)
        tile = QPixmap(138, 134)
        tile.fill(QColor("#e7eaef"))
        painter = QPainter(tile)
        if pix.isNull():
            painter.setPen(QColor("#505961"))
            painter.drawText(tile.rect(), Qt.AlignmentFlag.AlignCenter, "No picture")
        else:
            image = pix.scaled(
                132,
                128,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            painter.drawPixmap(
                (138 - image.width()) // 2, (134 - image.height()) // 2, image
            )
        painter.end()
        return QIcon(tile)


def caption(text):
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


class Gallery(QDialog):
    def __init__(self, parent, portraits, source, scope, current):
        super().__init__(parent)
        self.setWindowTitle("Choose a character replacement")
        self.resize(1010, 685)
        self.portraits = portraits
        project = portraits.project
        self.records = {}
        layout = QVBoxLayout(self)
        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by name, ID, theme or movie")
        self.origin = QComboBox()
        self.origin.addItems(["All characters", "Wrapper", "Export"])
        self.ready = QCheckBox("Ready only")
        self.pictures = QCheckBox("Pictures only")
        for control in (self.search, self.origin, self.ready, self.pictures):
            filters.addWidget(control)
        layout.addLayout(filters)
        body = QHBoxLayout()
        layout.addLayout(body, 1)
        self.grid = QListWidget()
        self.grid.setViewMode(QListView.ViewMode.IconMode)
        self.grid.setMovement(QListView.Movement.Static)
        self.grid.setResizeMode(QListView.ResizeMode.Adjust)
        self.grid.setIconSize(QSize(138, 134))
        self.grid.setGridSize(QSize(170, 206))
        self.grid.setUniformItemSizes(True)
        self.grid.setWordWrap(False)
        self.grid.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        body.addWidget(self.grid, 1)
        rail = QFrame()
        rail.setFixedWidth(224)
        panel = QVBoxLayout(rail)
        body.addWidget(rail)
        panel.addWidget(caption("Source • " + source.key))
        self.sourcepic = self.picture(panel, source.key)
        panel.addWidget(caption("Replacement"))
        self.destpic = self.picture(panel, None)
        self.description = QPlainTextEdit()
        self.description.setReadOnly(True)
        self.description.setMaximumHeight(120)
        panel.addWidget(self.description)
        panel.addStretch()
        self.count = caption("")
        layout.addWidget(self.count)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.choose = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.choose.setText("Use selection")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        for key in project.options(source):
            item = portraits.keys.get(key)
            if not item:
                continue
            level, note = project.health(source, key, scope)
            origin = "Wrapper" if key in project.existing else "Export"
            ident = item.key.removeprefix("char ")
            theme = item.info.get("themeId", "")
            title = item.title or "Untitled"
            available = not portraits.get(key).isNull()
            label = f"{ICONS[level]} {title}\n{ident}\n{origin} · {theme}"
            detail = f"{title} [{ident}]\n{level} • {note}"
            terms = " ".join(
                [key, title, theme, origin]
                + [project.movies[n].title for n in item.uses]
            ).casefold()
            rank = (
                {READY: 0, UNKNOWN: 1, WARN: 2}[level],
                theme != source.info.get("themeId"),
                not available,
                title.casefold(),
                ident,
            )
            self.records[key] = (rank, label, detail, terms, origin, level, available)
        for key, record in sorted(self.records.items(), key=lambda pair: pair[1][0]):
            entry = QListWidgetItem(portraits.card(key), record[1])
            entry.setData(ROLE, key)
            entry.setToolTip(record[2])
            entry.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
            self.grid.addItem(entry)
            if key == current:
                self.grid.setCurrentItem(entry)
        self.grid.currentItemChanged.connect(self.update_preview)
        self.grid.itemDoubleClicked.connect(lambda *_: self.accept())
        self.search.textChanged.connect(self.filter)
        self.origin.currentIndexChanged.connect(self.filter)
        self.ready.toggled.connect(self.filter)
        self.pictures.toggled.connect(self.filter)
        self.filter()
        self.search.setFocus()

    def picture(self, panel, key):
        widget = caption("")
        widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
        widget.setFixedSize(202, 182)
        panel.addWidget(widget)
        self.portraits.display(widget, key)
        return widget

    def selected_key(self):
        entry = self.grid.currentItem()
        return entry.data(ROLE) if entry and not entry.isHidden() else None

    def update_preview(self, *_):
        key = self.selected_key()
        self.portraits.display(self.destpic, key)
        self.description.setPlainText(
            self.records[key][2] if key else "No matching characters"
        )
        self.choose.setEnabled(bool(key))

    def filter(self, *_):
        query = self.search.text().strip().casefold()
        visible = []
        for n in range(self.grid.count()):
            entry = self.grid.item(n)
            _, _, _, terms, origin, level, available = self.records[entry.data(ROLE)]
            show = (
                query in terms
                and (
                    self.origin.currentIndex() == 0
                    or origin == self.origin.currentText()
                )
                and (not self.ready.isChecked() or level == READY)
                and (not self.pictures.isChecked() or available)
            )
            entry.setHidden(not show)
            if show:
                visible.append(entry)
        if not self.selected_key():
            self.grid.setCurrentItem(visible[0] if visible else None)
        if self.selected_key():
            self.grid.scrollToItem(self.grid.currentItem())
        self.count.setText(
            f"{len(visible)} of {self.grid.count()} characters • Double-click a picture to select it, then click Apply choice in the main window."
        )
        self.update_preview()
