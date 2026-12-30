"""Search replacement audio without reading or copying installed media."""

import re
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QComboBox,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QLabel,
)

TYPES = {
    "bgmusic": "Music",
    "soundeffect": "Sound effects",
    "voiceover": "Voiceover",
    "tts": "Text-to-speech",
}
ROLE = Qt.ItemDataRole.UserRole


def category(item):
    kind = item.sound_type or item.info.get("subtype", "")
    return TYPES.get(kind, kind or "Uncategorized")


def words(text):
    return " ".join(
        re.findall(
            r"\w+",
            re.sub(r"([a-z])([A-Z])", r"\1 \2", text).replace("_", " ").casefold(),
        )
    )


def rank(source, dest):
    def title(i):
        return words(
            re.sub(r"\s*\((high|low|standard) quality\)", "", i.title, flags=re.I)
        )

    def stem(i):
        return (
            re.sub(r"(high|main|low)$", "", i.key.split(".")[-2].casefold())
            if "." in i.key
            else ""
        )

    same_name = title(source) == title(dest)
    same_stem = bool(stem(source)) and stem(source) == stem(dest)
    ext = source.key.split(".")[-1].lower() == dest.key.split(".")[-1].lower()
    return (
        not same_name,
        not same_stem,
        category(source) != category(dest),
        not ext,
        dest.title.casefold(),
        dest.key,
    )


class SoundSearch(QWidget):
    picked = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        line = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("Search sounds by title or filename")
        self.kind = QComboBox()
        self.origin = QComboBox()
        self.origin.addItems(["All sources", "Theme store", "Wrapper", "Export"])
        for w in (self.search, self.kind, self.origin):
            line.addWidget(w)
        layout.addLayout(line)
        self.list = QListWidget()
        self.list.setMinimumHeight(136)
        layout.addWidget(self.list)
        self.count = QLabel()
        layout.addWidget(self.count)
        self.search.textChanged.connect(self.filter)
        self.kind.currentIndexChanged.connect(self.filter)
        self.origin.currentIndexChanged.connect(self.filter)
        self.list.currentItemChanged.connect(self.pick)
        self.list.itemClicked.connect(self.pick)
        self.search.returnPressed.connect(self.pick_first)
        self.hide()

    def load(self, p, source, keys):
        self.list.clear()
        self.search.clear()
        self.origin.setCurrentIndex(0)
        kinds = set()
        self.list.setUpdatesEnabled(False)
        for key in keys:
            dest = p.destination(key)
            if not dest:
                continue
            origin = (
                "Wrapper"
                if key in p.existing
                else ("Theme store" if dest.status == "Installed" else "Export")
            )
            kind = category(dest)
            kinds.add(kind)
            label = f"{dest.title}   •   {key.removeprefix('sound ')}   •   {kind}   •   {origin}"
            item = QListWidgetItem(label)
            item.setToolTip(label)
            item.setData(
                ROLE, (key, kind, origin, label.casefold() + " " + words(label))
            )
            self.list.addItem(item)
        self.list.setUpdatesEnabled(True)
        self.kind.blockSignals(True)
        self.kind.clear()
        self.kind.addItems(["All types", *sorted(kinds)])
        self.kind.blockSignals(False)
        self.filter()

    def filter(self, *args):
        terms = self.search.text().casefold().split()
        count = 0
        self.list.blockSignals(True)
        for j in range(self.list.count()):
            item = self.list.item(j)
            key, kind, origin, haystack = item.data(ROLE)
            show = (
                (not self.kind.currentIndex() or kind == self.kind.currentText())
                and (
                    not self.origin.currentIndex()
                    or origin == self.origin.currentText()
                )
                and all(t in haystack for t in terms)
            )
            item.setHidden(not show)
            count += int(show)
        self.list.blockSignals(False)
        self.list.scrollToTop()
        self.count.setText(
            f"{count} matches • Select a sound, then click Apply choice."
            if count
            else "No matches. Try All types or a shorter filename."
        )

    def pick(self, item, *_):
        if item and not item.isHidden():
            self.picked.emit(item.data(ROLE)[0])

    def pick_first(self):
        for j in range(self.list.count()):
            item = self.list.item(j)
            if not item.isHidden():
                self.list.setCurrentItem(item)
                self.pick(item)
                return

    def highlight(self, key):
        self.list.blockSignals(True)
        self.list.setCurrentRow(-1)
        for j in range(self.list.count()):
            item = self.list.item(j)
            if item.data(ROLE)[0] == key and not item.isHidden():
                self.list.setCurrentRow(j)
                break
        self.list.blockSignals(False)
