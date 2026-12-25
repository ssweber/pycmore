"""The sizes of the panels, in pixels."""

from __future__ import annotations

from dataclasses import dataclass, replace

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
    """

    width: int
    height: int
    touch: int = TOUCH
    micro: bool = False
    small: bool = False

    @property
    def portrait(self) -> PanelSize:
        """This panel in portrait, such as ``PANEL_10IN.portrait``."""
        if not (is_whole(self.width, 1) and is_whole(self.height, 1)):
            return self  # `panel` names the mistake.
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
