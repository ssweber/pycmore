"""The sizes of the panels, in pixels."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from ._sizes import TOUCH
from ._values import is_whole


@dataclass(frozen=True)
class PanelSize:
    """The size of a panel in pixels, and the smallest size that an operator can press.

    `micro` says that the panel is a C-more Micro. An object may cover another one there only if it has a
    ``visible=`` that the other one does not have, also with ``on_top=True``. A group, or a shape without a
    fill or a condition, may lie behind any object.

    `small` says that the objects, the gaps and the fonts are those for a 4 inch panel, which are smaller.
    pycmore does not guess that from the number of pixels.

    `ea9` says that the panel is an EA9 panel, for the texts about what the operator sees. Two sizes that differ
    only in it are equal.

    `exponents` is False if the panel shows no number with an exponent. `Panel` sets it if it gets the argument,
    and `read_ea9` sets it from the file. Two sizes that differ only in it are equal. A C-more Micro never shows an
    exponent, whatever it says.
    """

    width: int
    height: int
    touch: int = TOUCH
    micro: bool = False
    small: bool = False
    ea9: bool = field(default=False, compare=False, repr=False)
    exponents: bool = field(default=True, compare=False, repr=False)

    @property
    def portrait(self) -> PanelSize:
        """This panel in portrait, such as ``PANEL_10IN.portrait``."""
        if not (is_whole(self.width, 1) and is_whole(self.height, 1)):
            return self  # `Panel` names the mistake.
        short, long = sorted((self.width, self.height))
        return replace(self, width=short, height=long)


PANEL_4IN = PanelSize(480, 272, small=True)
"""The CM5-T4W, a 4 inch panel of 480 x 272 pixels, in landscape."""
PANEL_7IN = PanelSize(800, 480)
"""The CM5-T7W, a 7 inch panel of 800 x 480 pixels, in landscape."""
PANEL_10IN = PanelSize(1024, 600)
"""The CM5-T10W, a 10 inch panel of 1024 x 600 pixels, in landscape."""
PANEL_12IN = PanelSize(1280, 800)
"""The CM5-T12W, a 12 inch panel of 1280 x 800 pixels, in landscape."""
PANEL_15IN = PanelSize(1366, 768)
"""The CM5-T15W, a 15 inch panel of 1366 x 768 pixels, in landscape."""
PANEL_22IN = PanelSize(1920, 1080)
"""The CM5-T22W, a 22 inch panel of 1920 x 1080 pixels, in landscape."""
PANEL_RHMI = PanelSize(1920, 1080)
"""The CM5-RHMI, which has no screen of its own. A project for it has 1920 x 1080 pixels."""
CM5_PANELS = (PANEL_4IN, PANEL_7IN, PANEL_10IN, PANEL_12IN, PANEL_15IN, PANEL_22IN, PANEL_RHMI)
RHMI_SIZES = ((1280, 800), (1280, 720), (1024, 768), (720, 480), (640, 480))
"""What else a CM5-RHMI project can have if C-more 9.03 converted it from an EA9-RHMI project."""
PANEL_EA3_4IN = PanelSize(480, 272, micro=True, small=True)
"""The EA3-T4CL, a C-more Micro of 480 x 272 pixels, in landscape. `write_micro` writes its screens."""
PANEL_EA3_6IN = PanelSize(320, 240, touch=40, micro=True, small=True)
"""The EA3-T6CL, a C-more Micro of 320 x 240 pixels, in landscape. `write_micro` writes its screens.

Its pixels are almost twice as large as those of the EA3-T4CL, so it has the sizes for a 4 inch panel. The
smallest side of a control is 40 pixels here, about 14 mm. 60 pixels of the EA3-T4CL are about 12 mm. These
numbers are calculated from the size of the display. Nobody has tried them on a panel."""
PANEL_EA9_6IN = PanelSize(320, 240, touch=40, small=True, ea9=True)
"""The EA9-T6CL, a 6 inch panel of 320 x 240 pixels, in landscape.

It has the pixels of the EA3-T6CL and a display of the same size, so it has the same sizes of the objects."""
PANEL_EA9_7IN = PanelSize(800, 480, ea9=True)
"""The EA9-T7CL, a 7 inch panel of 800 x 480 pixels, in landscape."""
PANEL_EA9_8IN = PanelSize(800, 600, ea9=True)
"""The EA9-T8CL, an 8 inch panel of 800 x 600 pixels, in landscape."""
PANEL_EA9_10IN = PanelSize(800, 600, ea9=True)
"""The EA9-T10CL, a 10 inch panel of 800 x 600 pixels, in landscape."""
PANEL_EA9_10IN_WIDE = PanelSize(1024, 600, ea9=True)
"""The EA9-T10WCL, a wide 10 inch panel of 1024 x 600 pixels, in landscape."""
PANEL_EA9_12IN = PanelSize(800, 600, ea9=True)
"""The EA9-T12CL, a 12 inch panel of 800 x 600 pixels, in landscape."""
PANEL_EA9_15IN = PanelSize(1024, 768, ea9=True)
"""The EA9-T15CL, a 15 inch panel of 1024 x 768 pixels, in landscape."""
PANEL_EA9_RHMI = PanelSize(1280, 720, ea9=True)
"""The EA9-RHMI, which has no screen of its own. A blank project for it has 1280 x 720 pixels."""
EA9_PANELS = {
    "PANEL_EA9_6IN": PANEL_EA9_6IN,
    "PANEL_EA9_7IN": PANEL_EA9_7IN,
    "PANEL_EA9_8IN": PANEL_EA9_8IN,
    "PANEL_EA9_10IN": PANEL_EA9_10IN,
    "PANEL_EA9_10IN_WIDE": PANEL_EA9_10IN_WIDE,
    "PANEL_EA9_12IN": PANEL_EA9_12IN,
    "PANEL_EA9_15IN": PANEL_EA9_15IN,
    "PANEL_EA9_RHMI": PANEL_EA9_RHMI,
}
EA9_MODELS = {
    100: ("EA9-RHMI", "PANEL_EA9_RHMI"),
    101: ("EA9-T6CL-R", "PANEL_EA9_6IN"),
    102: ("EA9-T6CL", "PANEL_EA9_6IN"),
    103: ("EA9-T8CL", "PANEL_EA9_8IN"),
    104: ("EA9-T10CL", "PANEL_EA9_10IN"),
    105: ("EA9-T12CL", "PANEL_EA9_12IN"),
    106: ("EA9-T15CL", "PANEL_EA9_15IN"),
    107: ("EA9-T7CL-R", "PANEL_EA9_7IN"),
    108: ("EA9-T7CL", "PANEL_EA9_7IN"),
    109: ("EA9-T10WCL", "PANEL_EA9_10IN_WIDE"),
    110: ("EA9-T15CL-R", "PANEL_EA9_15IN"),
}
"""The model and its constant for the number of a panel in an `.eap9` file. The editor 6.80 wrote these numbers."""
