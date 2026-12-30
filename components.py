"""Inspect Wrapper 2.1.0's local cc_store. No network or SWF execution."""

from collections import defaultdict
from pathlib import Path
import re
from lxml import etree as ET

READY = "Ready"
WARN = "Needs attention"
UNKNOWN = "Unverified"
ICONS = {READY: "✅", WARN: "⚠️", UNKNOWN: "❔"}
NAMES = {
    "upper_body": "Shirt",
    "lower_body": "Bottoms",
    "GoUpper": "Shirt",
    "GoLower": "Bottoms",
    "faceshape": "Face",
    "bodyshape": "Body shape",
    "GoHands": "Hands",
}


def safe(value):
    return bool(value and re.fullmatch(r"[\w.-]+", value) and value not in (".", ".."))


class Catalogue:
    def __init__(self, store):
        self.root = Path(store) / "cc_store" if store else None
        self.themes = {}
        self.files = {}
        self.results = {}

    def theme(self, name):
        if not self.root or not safe(name):
            return None
        if name not in self.themes:
            try:
                root = ET.parse(
                    str(self.root / name / "cc_theme.xml"),
                    ET.XMLParser(resolve_entities=False, no_network=True),
                ).getroot()
                if root.tag != "cc_theme" or root.get("id", name) != name:
                    raise ValueError()
                index = {}
                for part in root.iter(
                    "bodyshape", "component", "library", "facial", "action"
                ):
                    if not part.get("id"):
                        continue
                    body = next(part.iterancestors("bodyshape"), None)
                    key = (
                        body.get("id") if body is not None else None,
                        part.tag,
                        part.get("type"),
                        part.get("id"),
                    )
                    index[key] = part
                self.themes[name] = index
            except (OSError, ValueError, ET.XMLSyntaxError):
                self.themes[name] = None
        return self.themes[name]

    def exists(self, *bits):
        if bits not in self.files:
            try:
                path = self.root.joinpath(*bits)
                self.files[bits] = (
                    all(map(safe, bits)) and path.is_file() and path.stat().st_size > 0
                )
            except OSError:
                self.files[bits] = False
        return self.files[bits]

    def check(self, data, theme, poses=frozenset()):
        key = data, theme, poses
        if key not in self.results:
            self.results[key] = self.inspect(data, theme, poses)
        return self.results[key]

    def inspect(self, data, theme, poses):
        if not data:
            return WARN, "Missing character XML"
        try:
            root = ET.fromstring(
                data, ET.XMLParser(resolve_entities=False, no_network=True)
            )
        except ET.XMLSyntaxError:
            return WARN, "Invalid character XML"
        body = root.find('component[@type="bodyshape"]')
        if body is None or not body.get("component_id"):
            return WARN, "Missing body shape"
        shape = body.get("component_id")
        theme = body.get("theme_id") or theme
        if not self.root:
            return UNKNOWN, "Select the Wrapper theme store to check character parts"
        problems = []
        unknown = set()
        states = defaultdict(set)
        base = self.theme(theme)
        if base is None:
            unknown.add(theme)
        else:
            bodydef = base.get((None, "bodyshape", None, shape))
            if bodydef is None:
                problems.append(f"Body shape {shape} absent from {theme}")
            else:
                requests = set(poses)
                if bodydef.get("default_action"):
                    requests.add(("action", bodydef.get("default_action")))
                for kind, pose in sorted(requests):
                    node = base.get(
                        (shape if kind == "action" else None, kind, None, pose)
                    )
                    if node is None:
                        problems.append(
                            f"{kind.title()} {pose} absent from {theme}/{shape}"
                        )
                        continue
                    self.selections(node, states)
                    for facial in node.findall("selection[@facial_id]"):
                        face = base.get((None, "facial", None, facial.get("facial_id")))
                        if face is not None:
                            self.selections(face, states)
        count = 0
        for part in root.iter("component", "library"):
            typ = part.get("type", "")
            ident = part.get("component_id", "")
            if typ == "bodyshape":
                continue
            origin = part.get("theme_id") or theme
            index = self.theme(origin)
            if index is None:
                unknown.add(origin)
                continue
            label = f"{NAMES.get(typ,typ.title())} {ident}"
            definition = index.get((shape, part.tag, typ, ident))
            if definition is None:
                definition = index.get((None, part.tag, typ, ident))
            if definition is None:
                problems.append(f"{label} absent from {origin}/{typ}")
                continue
            count += 1
            path = definition.get("path") or ident
            if part.tag == "library":
                filename = path if path.endswith(".swf") else path + ".swf"
                if not self.exists(origin, typ, filename):
                    problems.append(f"{label} missing {origin}/{typ}/{filename}")
                continue
            files = {
                s.get("id"): s.get("filename")
                for s in definition.findall("state")
                if s.get("filename")
            }
            if not files:
                if typ != "freeaction":
                    problems.append(f"{label} has no state files")
                continue
            selected = states[typ].copy()
            if "default" in files:
                selected.add("default")
            if not selected:
                selected.add(next(iter(files)))
            for state in sorted(selected):
                filename = files.get(state)
                if not filename:
                    problems.append(f"{label} lacks state {state}")
                elif not self.exists(origin, typ, path, filename):
                    problems.append(f"{label} missing {origin}/{typ}/{path}/{filename}")
        if unknown:
            problems.append(
                "Cannot read cc_theme.xml for " + ", ".join(sorted(unknown))
            )
        if problems:
            return (UNKNOWN if unknown and len(problems) == 1 else WARN), "\n".join(
                dict.fromkeys(problems)
            )
        if not count:
            return WARN, "No character parts found"
        return READY, f"{theme} • {count} parts checked for {shape}"

    @staticmethod
    def selections(node, states):
        for s in node.findall("selection[@state_id]"):
            states[s.get("type")].add(s.get("state_id"))
