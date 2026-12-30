"""Read FlashThemes exports without extracting archive paths. Build a reviewable import."""

from __future__ import annotations
import subprocess, copy, hashlib, io, json, os, re, secrets, shutil, tempfile, zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from lxml import etree as ET
from PIL import Image
from components import Catalogue, READY, WARN, UNKNOWN
from mutagen.mp3 import MP3
from mutagen import MutagenError

TYPES = {
    "prop": "file",
    "bg": "file",
    "sound": "sfile",
    "char": "action",
    "effectAsset": "file",
    "effect": "file",
}
IMAGES = ("png", "jpg", "jpeg")
STORE = "3a981f5cb2739137"
PENDING = "Pending"
KEEP = "Keep reference"
DROP = "Remove element"
USE = "Import"
SKIP = "Skip"
ORIGINAL = "Use cleaned original"


def xml(data):
    data = data.strip()
    if data.startswith(b"0<"):
        data = data[1:]
    node = ET.fromstring(
        data, ET.XMLParser(resolve_entities=False, no_network=True, strip_cdata=False)
    )
    if node.getroottree().docinfo.doctype:
        raise ValueError("Unexpected XML doctype")
    return node


def digest(data):
    return hashlib.sha256(data).hexdigest()


def png(data):
    if not data:
        return b""
    with Image.open(io.BytesIO(data)) as im:
        if im.width * im.height > 40000000:
            raise ValueError("Image too large")
        out = io.BytesIO()
        im.convert("RGBA").save(out, "PNG")
        return out.getvalue()


def read(z, n):
    if n not in z.NameToInfo:
        return b""
    if z.getinfo(n).file_size > 512 * 1024**2:
        raise ValueError(f"Oversized archive entry {n}")
    return z.read(n)


def archive(source):
    z = zipfile.ZipFile(source)
    if (
        len(z.filelist) != len(z.NameToInfo)
        or sum(i.file_size for i in z.filelist) > 6 * 1024**3
    ):
        z.close()
        raise ValueError("Duplicate names or oversized archive")
    return z


def references(root):
    for elem in root.iter():
        if elem.tag in TYPES:
            node = elem.find(TYPES[elem.tag])
            if node is not None and node.text:
                yield elem, node, node.text.strip()


def store_file(folder, kind, ref):
    if not re.fullmatch(r"[\w .-]+", ref) or ".." in ref:
        return None
    bits = ref.split(".")
    if len(bits) < 3:
        return None
    return folder / bits[0] / kind / Path(*bits[1:-2]) / (bits[-2] + "." + bits[-1])


def metadata(kind, title, attrs):
    info = dict(type=kind, title=title, subtype="0")
    if kind == "char":
        info["themeId"] = attrs.get("cc_theme_id", "family")
    if kind == "prop":
        info["ptype"] = next(
            (x for x in ("holdable", "headable", "wearable") if attrs.get(x) == "1"),
            "placeable",
        )
        if attrs.get("subtype") == "video":
            info.update(
                subtype="video",
                width=attrs.get("width", "0"),
                height=attrs.get("height", "0"),
            )
    if kind == "sound":
        info.update(
            subtype=attrs.get("subtype") or "soundeffect",
            duration=int(float(attrs.get("duration") or 0)),
        )
    if attrs.get("tags"):
        info["tags"] = attrs["tags"]
    return info


@dataclass
class Item:
    key: str
    kind: str
    title: str
    info: dict = field(default_factory=dict)
    data: bytes = b""
    ext: str = ""
    preview: bytes = b""
    original: bytes = b""
    status: str = ""
    choice: str = USE
    uses: dict = field(default_factory=dict)
    poses: dict = field(default_factory=dict)
    sound_type: str = ""


@dataclass
class Movie:
    title: str
    starter: bool
    root: object
    thumb: bytes
    refs: dict = field(default_factory=dict)
    selected: bool = True


class Project:
    def __init__(self, source, target, store=None):
        self.target = Path(target)
        self.dbfile = self.target / "_SAVED/database.json"
        self.before = self.dbfile.read_bytes()
        self.db = json.loads(self.before)
        if self.db.get("version") != "2.1.0" or not (self.target / "_ASSETS").is_dir():
            raise ValueError(
                "Choose a Wrapper Offline 2.1.0 folder with _SAVED and _ASSETS."
            )
        if any(
            (self.target / d).resolve().parent != self.target.resolve()
            for d in ("_ASSETS", "_SAVED")
        ):
            raise ValueError("Linked data directories are unsupported")
        self.store = Path(store) if store else None
        if self.store and not (self.store / "common/theme.xml").is_file():
            raise ValueError("Choose the store hash folder containing common/theme.xml")
        self.catalogue = Catalogue(self.store)
        self.items = {}
        self.movies = []
        self.notes = []
        self.by_hash = {}
        self.existing = {}
        for v in self.db["assets"]:
            name = v["id"]
            kind = v["type"]
            if kind not in ("char", "prop", "bg", "sound") or not re.fullmatch(
                r"[\w.-]+", name
            ):
                continue
            path = self.target / "_ASSETS" / (name + ".xml" if kind == "char" else name)
            if path.is_file():
                self.existing["Existing " + name] = Item(
                    name,
                    kind,
                    v.get("title", ""),
                    v,
                    data=path.read_bytes() if kind == "char" else b"",
                    ext=path.suffix[1:],
                )
        with archive(source) as z:
            if "movie.xml" in z.NameToInfo:
                self.movie(z, False, {})
            else:
                self.library(z)
                for name in z.namelist():
                    if not name.startswith(
                        ("videos/", "Starters/")
                    ) or not name.endswith(".zip"):
                        continue
                    match = re.search(r"/\[([^\]]+)\]", name)
                    token = match[1] if match else ""
                    orig = read(z, "originals/" + token + ".zip")
                    aliases = {}
                    with archive(io.BytesIO(read(z, name))) as package:
                        if orig:
                            with archive(io.BytesIO(orig)) as old:

                                def ids(zipfile):
                                    return [
                                        x.text.split(".")[1]
                                        for x in xml(read(zipfile, "movie.xml")).iter(
                                            "action"
                                        )
                                        if (x.text or "").startswith("ugc.")
                                    ]

                                a, b = ids(package), ids(old)
                                if len(a) == len(b) and len(set(zip(a, b))) == len(
                                    set(a)
                                ):
                                    aliases = dict(zip(a, b))
                        self.movie(
                            package,
                            name.startswith("Starters/"),
                            aliases,
                            read(z, "thumbs/" + token + ".png"),
                        )
        if not self.movies and not self.items:
            raise ValueError("No FlashThemes movies, starters or assets found in this ZIP.")
        for idx, m in enumerate(self.movies):
            for elem in m.root.iter("char"):
                ref = elem.findtext("action", "").strip()
                key = m.refs.get(("char", ref))
                if not key:
                    continue
                poses = self.items[key].poses.setdefault(idx, set())
                if "." in ref:
                    poses.add(("action", ref.split(".")[-2]))
                for head in elem.findall("head/file"):
                    if head.text and ".head." in head.text:
                        poses.add(("facial", head.text.split(".")[-2]))
        self.stock_sounds = {}
        if self.store:
            self.index_sounds()
        for i in [*self.items.values(), *self.existing.values()]:
            if i.kind == "char" and i.data:
                self.health(i)
        if self.store and not (self.store / "cc_store").is_dir():
            self.notes.append(
                "No cc_store folder found. Character parts are unverified."
            )
        if not self.store:
            self.notes.append(
                "Stock references outside Stickly Business are unverified. Select the local store to check files."
            )

    def character(self, data, name):
        if not data:
            return b""
        try:
            root = xml(data)
            if root.tag != "cc_char":
                raise ValueError("Expected cc_char")
            return ET.tostring(root)
        except (ValueError, ET.XMLSyntaxError):
            self.notes.append("Invalid character XML ignored: " + name)
            return b""

    def add(self, kind, name, data, attrs, thumb=b"", original=b""):
        ext = name.rsplit(".", 1)[-1].lower() if kind != "char" else "xml"
        if kind == "char":
            data = self.character(data, name) or original
        if kind == "char" and data:
            root = xml(data)
            if root.tag != "cc_char":
                raise ValueError("Invalid character " + name)
            attrs = dict(attrs)
            attrs.setdefault(
                "cc_theme_id",
                root.findtext("theme_id")
                or root.xpath('string(./component[@type="bodyshape"]/@theme_id)')
                or "family",
            )
            if (
                attrs["cc_theme_id"] not in ("family", "cctoonadventure")
                and root.get("version") is None
            ):
                root.set("version", "2.0")
            data = ET.tostring(root)
        if kind == "sound" and data and not attrs.get("duration"):
            try:
                attrs = dict(
                    attrs, duration=round(1000 * MP3(io.BytesIO(data)).info.length)
                )
            except MutagenError:
                self.notes.append("Unknown duration for " + name)
        if data:
            signature = (kind, digest(data), name if kind == "char" else "")
            if signature in self.by_hash:
                return self.by_hash[signature]
        key = kind + " " + name
        if key in self.items:
            key += " " + digest(data)[:10]
        title = attrs.get("name") or attrs.get("title") or name
        item = Item(
            key, kind, title, metadata(kind, title, attrs), data, ext, thumb, original
        )
        if ext in IMAGES:
            item.preview = data
        if kind == "char" and data:
            item.status = item.info["themeId"]
        if (
            not data
            or ext
            not in {
                "char": ("xml",),
                "sound": ("mp3",),
                "prop": IMAGES + ("flv",),
                "bg": IMAGES,
            }[kind]
        ):
            item.status = "Missing or unsupported file"
            item.choice = DROP
        elif ext == "flv" and (not thumb or not data.startswith(b"FLV")):
            item.status = "Video needs conversion or replacement"
            item.choice = DROP
        if ext in ("mp4", "flv") and data[4:8] == b"ftyp" and thumb:
            item.status = "Convert MP4 to FLV with FFmpeg"
            item.choice = USE if shutil.which("ffmpeg") else DROP
            item.ext = "flv"
        self.items[key] = item
        if data:
            self.by_hash[signature] = key
        return key

    def library(self, z):
        index = json.loads(read(z, "imports/index.json") or b"{}").get("categories", {})
        uploads = {}
        for group, kind in [
            ("Backdrops", "bg"),
            ("Props", "prop"),
            ("Sound", "sound"),
            ("Videos", "prop"),
        ]:
            for row in index.get(group, []):
                n = row.get("file", "")
                attrs = row["meta"]
                if n:
                    uploads[n] = (kind, attrs)
        for n in z.namelist():
            if n.startswith("uploads/") and not n.endswith(("/", ".sha256")):
                uploads.setdefault(n, ("sound" if n.endswith(".mp3") else "prop", {}))
        for n, (kind, attrs) in uploads.items():
            self.add(
                kind,
                n.split("/")[-1],
                read(z, n),
                attrs,
                (
                    read(z, n.rsplit(".", 1)[0] + ".png")
                    if attrs.get("subtype") == "video"
                    else b""
                ),
            )
        chars = json.loads(read(z, "Characters/index.json") or b"{}").get(
            "characters", {}
        )
        for folder in sorted(
            {
                n.rsplit("/", 1)[0]
                for n in z.namelist()
                if n.startswith("Characters/") and n.endswith(".xml")
            }
        ):
            name = folder.split("/")[-1]
            old = self.character(
                read(z, folder + "/original.xml"), folder + "/original.xml"
            )
            self.add(
                "char",
                name,
                read(z, folder + "/ugc.char." + name + ".xml") or old,
                chars.get(name, {}).get("meta", {}),
                read(z, folder + "/thumbnail.png"),
                old,
            )
        if index.get("Text"):
            self.notes.append(
                "Custom font files excluded. Choose an Arial fallback for captions if needed."
            )

    def movie(self, z, starter, aliases, thumb=b""):
        root = xml(read(z, "movie.xml"))
        if root.tag != "film":
            raise ValueError("Expected a film")
        idx = len(self.movies)
        movie = Movie(
            root.findtext("meta/title") or "Untitled",
            starter,
            root,
            read(z, "thumbnail.png") or thumb,
        )
        self.movies.append(movie)
        meta = {}
        themes = {}
        if "ugc.xml" in z.NameToInfo:
            for node in xml(read(z, "ugc.xml")):
                meta[
                    ("bg" if node.tag == "background" else node.tag, node.get("id"))
                ] = dict(node.attrib)
        for elem, node, ref in references(root):
            kind = "effect" if elem.tag == "effectAsset" else elem.tag
            if (kind, ref) in movie.refs:
                continue
            theme, _, name = ref.partition(".")
            if theme == "ugc":
                if kind == "char":
                    name = name.split(".")[0]
                original = aliases.get(name, name)
                key = kind + " " + original
                if kind != "char" or key not in self.items:
                    filename = f"ugc.{kind}.{name}" + (".xml" if kind == "char" else "")
                    data = read(z, filename)
                    if kind == "effect":
                        self.items[key] = Item(
                            key,
                            kind,
                            ref,
                            status="Missing supported effect",
                            choice=DROP,
                        )
                        movie.refs[kind, ref] = key
                        self.items[key].uses.setdefault(idx, "")
                        continue
                    attrs = meta.get((kind, name), {})
                    preview = (
                        read(z, filename[:-3] + "png") if name.endswith(".flv") else b""
                    )
                    key = self.add(kind, original, data, attrs, preview)
            else:
                key = kind + " " + ref
                if key not in self.items:
                    if theme not in themes:
                        manifest = read(z, theme + ".xml")
                        themes[theme] = xml(manifest) if manifest else []
                    tag = "background" if kind == "bg" else kind
                    attrs = next(
                        (
                            x.attrib
                            for x in themes[theme]
                            if x.tag == tag
                            and x.get("id") in (name, name.split(".")[0])
                        ),
                        {},
                    )
                    path = store_file(self.store, kind, ref) if self.store else None
                    missing = (
                        not (path and path.is_file())
                        if self.store
                        else theme == "sticklybiz"
                    )
                    status = (
                        ("Missing" if self.store else "Absent in stock 2.1.0")
                        if missing
                        else ("Installed" if self.store else "Unverified")
                    )
                    item = Item(
                        key,
                        kind,
                        attrs.get("name", name),
                        sound_type=attrs.get("subtype", "") if kind == "sound" else "",
                        status=status,
                        choice=DROP if missing else KEEP,
                    )
                    if name.lower().endswith((".png", ".jpg", ".jpeg")):
                        item.preview = read(z, f"{theme}.{kind}.{name}")
                    self.items[key] = item
            movie.refs[kind, ref] = key
            self.items[key].uses.setdefault(idx, "")

    def index_sounds(self):
        # Keep the installed catalog separate so it never inflates the import list.
        for folder in self.store.glob("*/sound"):
            theme = folder.parent.name
            if not folder.is_dir() or theme == "ugc":
                continue
            catalog = {}
            manifest = folder.parent / "theme.xml"
            if manifest.is_file():
                try:
                    catalog = {
                        e.get("id", "").casefold(): dict(e.attrib)
                        for e in xml(manifest.read_bytes()).iter("sound")
                    }
                except (OSError, ValueError, ET.XMLSyntaxError):
                    self.notes.append(
                        f"Could not read {theme} sound names. Using filenames."
                    )
            for path in folder.iterdir():
                if path.suffix.lower() not in (".mp3", ".swf") or not path.is_file():
                    continue
                ref = theme + "." + path.name
                # Wrapper expands dots in references into path separators.
                if store_file(self.store, "sound", ref) != path:
                    continue
                key = "sound " + ref
                attrs = catalog.get(path.name.casefold(), {})
                entry = self.items.get(key)
                if entry is None:
                    entry = Item(
                        key,
                        "sound",
                        attrs.get("name") or path.name,
                        status="Installed",
                        choice=KEEP,
                    )
                    self.stock_sounds[key] = entry
                entry.sound_type = attrs.get("subtype") or entry.sound_type

    def destination(self, key):
        return (
            self.existing.get(key) or self.items.get(key) or self.stock_sounds.get(key)
        )

    def stock(self, kind, path):
        # Only reference resources that are already installed in the chosen store.
        parts = Path(path).resolve().relative_to(self.store.resolve()).parts
        if len(parts) < 3 or parts[1] != kind or kind not in ("bg", "prop", "sound"):
            raise ValueError("Choose a file in the matching theme subfolder")
        ref = ".".join((parts[0], *parts[2:]))
        expected = store_file(self.store, kind, ref)
        if (
            not expected
            or not expected.is_file()
            or expected.resolve() != Path(path).resolve()
        ):
            raise ValueError("Unsupported stock filename")
        key = kind + " " + ref
        if kind == "sound":
            if expected.suffix.lower() not in (".mp3", ".swf"):
                raise ValueError("Choose an installed MP3 or SWF sound")
            if key not in self.items:
                self.stock_sounds.setdefault(
                    key, Item(key, kind, expected.name, status="Installed", choice=KEEP)
                )
            return key
        if key not in self.items:
            self.items[key] = Item(key, kind, ref, status="Installed", choice=KEEP)
            if parts[-1].lower().endswith((".png", ".jpg", ".jpeg")):
                self.items[key].preview = expected.read_bytes()
        return key

    def preview(self, choice):
        if choice in self.existing:
            i = self.existing[choice]
            name = i.key
            if i.kind == "char":
                name += ".png"
            elif i.ext == "flv":
                name = name[:-3] + "png"
            elif i.ext not in IMAGES:
                return b""
            path = self.target / "_ASSETS" / name
            return path.read_bytes() if path.is_file() else b""
        return self.items[choice].preview if choice in self.items else b""

    def health(self, item, choice=None, scope=None):
        """Check the effective target against the source movie's required poses."""
        choice = choice or item.choice
        dest = self.destination(choice) or item
        if choice == PENDING:
            return WARN, "Waiting for a decision"
        if choice in (DROP, SKIP):
            _, reason = self.health(item, USE if item.info else KEEP, scope)
            return WARN, choice + " • " + reason
        if dest.status.startswith("Convert") and not shutil.which("ffmpeg"):
            return WARN, "FFmpeg is unavailable for video conversion"
        if dest.kind == "char" and dest.info:
            poses = frozenset(
                pair
                for n, pairs in item.poses.items()
                if scope is None or n == scope
                for pair in pairs
            )
            return self.catalogue.check(
                dest.original if choice == ORIGINAL else dest.data,
                dest.info.get("themeId", "family"),
                poses,
            )
        if dest.status == "Unverified":
            return UNKNOWN, "Select the theme store to verify this reference"
        if dest.status.startswith(("Missing", "Absent", "Video needs")):
            return WARN, dest.status
        return READY, dest.status or "Available"

    def assessment(self, item):
        result = self.health(item)
        if not any(item.uses.values()):
            return result
        checks = [self.health(item, c or item.choice, n) for n, c in item.uses.items()]
        if item.choice in (USE, ORIGINAL):
            checks.append(self.health(item, item.choice, -1))
        return max(checks, key=lambda x: {READY: 0, UNKNOWN: 1, WARN: 2}[x[0]])

    def options(self, item):
        choices = [SKIP, DROP, PENDING]
        if item.original:
            choices.append(ORIGINAL)
        if not item.info:
            choices.append(KEEP)
        elif (
            item.data
            and not item.status.startswith(("Missing", "Video needs"))
            and (not item.status.startswith("Convert") or shutil.which("ffmpeg"))
        ):
            choices.append(USE)
        for key, i in self.existing.items():
            if i.kind == item.kind:
                choices.append(key)
        for key, i in self.items.items():
            if i.kind != item.kind or i is item:
                continue
            if i.status == "Installed" and i.kind in ("bg", "prop", "sound"):
                choices.append(key)
            elif i.data and (i.ext in IMAGES or i.ext in ("mp3", "xml")):
                choices.append(key)
        if item.kind == "sound":
            choices.extend(self.stock_sounds)
        return choices

    def plan(self, include_library=True, arial=False):
        return Plan(self, include_library, arial)


def convert(data):
    with tempfile.TemporaryDirectory() as folder:
        src = Path(folder) / "video.mp4"
        src.write_bytes(data)
        out = src.with_suffix(".flv")
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-f",
                "mov",
                "-i",
                str(src),
                "-ar",
                "44100",
                str(out),
            ],
            check=True,
            timeout=900,
        )
        return out.read_bytes()


class Plan:
    def __init__(self, p, include_library, arial):
        self.p = p
        self.db = copy.deepcopy(p.db)
        self.files = {}
        self.ids = {}
        self.pending = []
        self.log = list(p.notes)
        for item in p.items.values():
            if item.kind != "char":
                continue
            level, message = p.assessment(item)
            if level != READY and (
                include_library or any(p.movies[n].selected for n in item.uses)
            ):
                self.log.append(f"{level} • {item.key} • {message}")
        if arial:
            self.log.append("All editable text uses Arial")
        self.used = {
            Path(x.name).stem.lower()
            for folder in ["_ASSETS", "_SAVED"]
            for x in (p.target / folder).iterdir()
        }
        self.used.update(
            v["id"].split(".")[0] for k in ["assets", "movies"] for v in self.db[k]
        )
        self.counts = defaultdict(int)
        for idx, m in enumerate(p.movies):
            if not m.selected:
                continue
            choices = {
                key: p.items[key].uses[idx] or p.items[key].choice
                for key in m.refs.values()
            }
            unresolved = [key for key, c in choices.items() if c in (SKIP, PENDING)]
            if unresolved:
                self.pending.append(f"{idx+1}. {m.title} — " + ", ".join(unresolved))
                continue
            root = copy.deepcopy(m.root)
            removed = set()
            for elem, node, ref in list(references(root)):
                kind = "effect" if elem.tag == "effectAsset" else elem.tag
                key = m.refs.get((kind, ref))
                if not key:
                    continue
                choice = choices[key]
                if choice == KEEP:
                    continue
                if choice == DROP:
                    if elem.get("id"):
                        removed.add(elem.get("id"))
                    elem.getparent().remove(elem)
                    self.log.append(
                        f"{idx+1}. {m.title}: removed {ref} ({p.items[key].title}, {elem.get('id','')})"
                    )
                    continue
                if choice in p.existing:
                    dest = p.existing[choice]
                    new = "ugc." + dest.key
                else:
                    dest = p.destination(key if choice in (USE, ORIGINAL) else choice)
                    if choice in p.stock_sounds:
                        path = store_file(p.store, "sound", choice.split(" ", 1)[1])
                        if not path or not path.is_file():
                            raise ValueError(
                                "Installed sound changed. Rescan " + choice
                            )
                    new = (
                        "ugc." + self.asset(dest, choice == ORIGINAL)
                        if dest.data
                        else dest.key.split(" ", 1)[1]
                    )
                if kind == "char":
                    prefix = ".".join(ref.split(".")[:2]) + "."
                    for part in elem.iter():
                        if part.text and part.text.startswith(prefix):
                            suffix = part.text[len(prefix) :]
                            if not ref.startswith("ugc."):
                                suffix = re.sub(r"\.swf$", ".xml", suffix)
                            part.text = new + "." + suffix
                else:
                    node.text = new
                    if kind == "prop":
                        if dest.info.get("subtype") == "video":
                            elem.set("subtype", "video")
                        elif elem.get("subtype") == "video":
                            del elem.attrib["subtype"]
                if choice != USE:
                    self.log.append(f"{m.title}: {ref} → {new} ({choice})")
            for link in list(root.iter("linkage")):
                if removed.intersection(re.findall(r"[\w-]+", link.text or "")):
                    link.getparent().remove(link)
            for text in root.iter():
                font = text.get("font", "")
                if font and (arial or font.startswith("ugc.")):
                    text.set("font", "Arial")
            id = self.newid()
            seconds = int(float(root.get("duration") or 0))
            info = dict(
                id=id,
                title=m.title,
                date=datetime.now(timezone.utc)
                .isoformat(timespec="milliseconds")
                .replace("+00:00", "Z"),
                duration=f"{seconds//60:02}:{seconds%60:02}",
                sceneCount=len(root.findall("scene")),
            )
            if m.starter:
                info["type"] = "movie"
            self.db["assets" if m.starter else "movies"].insert(0, info)
            self.counts["starters" if m.starter else "movies"] += 1
            # Wrapper reads title and duration from the serialized XML.
            title = root.find("meta/title")
            if title is not None:
                title.text = ET.CDATA(m.title)
            self.files["_SAVED/" + id + ".xml"] = ET.tostring(root, encoding="utf-8")
            if m.thumb:
                self.files["_SAVED/" + id + ".png"] = png(m.thumb)
            else:
                self.log.append("No thumbnail for " + m.title)
            self.log.append(f"{id}  {m.title}")
        if include_library:
            for item in p.items.values():
                if item.choice in (USE, ORIGINAL):
                    self.asset(item, item.choice == ORIGINAL)
                elif item.info and item.choice in (PENDING, SKIP, DROP):
                    self.log.append("Skipped " + item.key)

    def newid(self):
        while True:
            id = secrets.token_hex(4)
            if id not in self.used:
                self.used.add(id)
                return id

    def asset(self, item, original):
        key = (item.key, original)
        if key in self.ids:
            return self.ids[key]
        if not item.data:
            raise ValueError("Missing " + item.key)
        stem = self.newid()
        filename = stem + "." + item.ext
        id = stem if item.kind == "char" else filename
        self.ids[key] = id
        data = item.original if original else item.data
        if item.ext == "flv" and not data.startswith(b"FLV"):
            data = convert(data)
        self.files["_ASSETS/" + filename] = data
        if item.kind == "char" or item.ext == "flv":
            if item.preview:
                self.files["_ASSETS/" + stem + ".png"] = png(item.preview)
            else:
                self.log.append("No preview for " + item.key)
        self.db["assets"].insert(0, dict(item.info, id=id))
        self.counts[item.kind] += 1
        self.log.append(f"{item.key} → {id}")
        return id

    def report(self):
        return "\n".join(
            [
                ", ".join(f"{k}: {v}" for k, v in self.counts.items()),
                f"Pending movies/starters: {len(self.pending)}",
                *self.pending,
                *self.log,
            ]
        )

    def commit(self):
        p = self.p
        if not self.files:
            raise ValueError("Nothing selected for import")

        def check():
            if p.dbfile.read_bytes() != p.before:
                raise RuntimeError("Database changed. Close Wrapper and scan again.")

        check()
        backup = Path(tempfile.mkdtemp(prefix="FlashThemes-backup-", dir=p.target))
        (backup / "database.json").write_bytes(p.before)
        (backup / "report.txt").write_text(self.report(), encoding="utf8")
        (backup / "created.json").write_text(
            json.dumps(list(self.files)), encoding="utf8"
        )
        tmp = backup / "next.json"
        tmp.write_text(
            json.dumps(self.db, ensure_ascii=False, indent=2), encoding="utf8"
        )
        created = []
        try:
            for rel, data in self.files.items():
                dest = p.target / rel
                with dest.open("xb") as f:
                    created.append(dest)
                    f.write(data)
            check()
            os.replace(tmp, p.dbfile)
        except BaseException:
            for path in created:
                path.unlink(missing_ok=True)
            raise
        return backup
