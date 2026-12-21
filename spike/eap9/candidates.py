"""Write test projects from C-more's sample_alarms_events.eap9 to DIR.

uv run python spike/eap9/candidates.py DIR
"""

import sys
from dataclasses import replace
from pathlib import Path

import eap9

SAMPLE = Path(
    r"C:\Program Files (x86)\AutomationDirect\C-more_EA9_V6\Project\sample_alarms_events.eap9"
)


def build(edit, title="Intro") -> bytes:
    """Change the objects of one screen, and keep every other part as it is."""
    sections, screens = eap9.split(SAMPLE.read_bytes())
    for i, data in enumerate(screens):
        if eap9.get_string(data, 302)[0] == title:
            screen = eap9.read_screen(data)
            screens[i] = eap9.write_screen(replace(screen, objects=edit(screen.objects)))
    return eap9.join(sections, screens)


def move(objects):
    return tuple(o.moved(40, 0) if o.name == "StaticText2" else o for o in objects)


def add(objects):
    (old,) = [o for o in objects if o.name == "StaticText2"]
    was, now = ("Sample Project".encode("utf-16le"), "Python Project".encode("utf-16le"))
    if old.props.count(was) != 1:
        raise ValueError("The text is not there once.")
    new = replace(old.renamed("PyText100"), rect=(120, 440, 520, 500))
    return (*objects, replace(new, props=new.props.replace(was, now)))


def edit(objects):
    """Keep the size of the file. Change a width, a text and the tag of a NumericDisplay."""
    result = []
    for o in objects:
        if o.name == "StaticText4":
            a, b, c, d = o.rect
            o = replace(o, rect=(a, b, c + 7, d))
        elif o.name == "NumericDisplay1":
            # Key 0x65 with type 3 (16 bits) holds the tag ID. 7 is EXAMPLE DATA TAG, 8 its TAG2.
            old, new = bytes.fromhex("65300700"), bytes.fromhex("65300800")
            text, other = "Example Data 1".encode("utf-16le"), "Example Data 9".encode("utf-16le")
            if o.props.count(old) != 1 or o.props.count(text) != 1:
                raise ValueError("Expected one tag and one text.")
            o = replace(o, props=o.props.replace(old, new).replace(text, other))
        result.append(o)
    return tuple(result)


def grow(objects):
    return tuple(o.renamed("StaticText2Longer") if o.name == "StaticText2" else o for o in objects)


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True)
    for name, change in (("same", tuple), ("move", move), ("add", add)):
        (out / f"{name}.eap9").write_bytes(build(change))
    (out / "edit.eap9").write_bytes(build(edit, "Alarms"))
    (out / "grow.eap9").write_bytes(build(grow))
    assert (out / "same.eap9").read_bytes() == SAMPLE.read_bytes()
