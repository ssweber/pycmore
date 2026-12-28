"""The object types that pycmore can write. Each module has one family of similar types.

To add a type:

1. Add a module here, or add the type to the module of its family. Give a module a plural name,
   so that it differs from the name of a function.
2. Write the dataclass. It extends `StyledObject`, and its name is that of the EA9 type. It has
   a field for each setting, and the class attributes `SETTINGS` and `ROLES`. The methods `look`
   and `face` say how a role and the preview look. `StyledObject` describes the other attributes
   and methods. Override them only if the type needs them:

   - `tag_types` says which tags a field accepts, if that depends on another setting.
   - `is_on` says when a setting that needs a tag is on, if the setting is not a flag.
   - `problems` checks what the type needs from the project, such as the screens.
   - `ignored` says why a setting has no effect with the other settings.
   - `standard_height` adds room to the standard size, if a part has no room under a high label.
     `text_height` already adds what the line breaks in the text and the label need.
   - `standard_width` does the same for the width, if what the object shows can be long. If it does,
     `ways_narrower` can say what makes the object narrower.
   - `is_round` says if C-more draws the object as a circle, if `object_style` does not say it.
     `round_size` then chooses the standard size, and `round_faces` returns what the circle shows.
     `flat_look` says what a caller passes for a rectangle, if that is not ``look="rectangle"``.
   - `draw` replaces the preview of a control, for a shape or a picture.
   - `pressed_box` returns what an operator can press, if that is less than the part inside the label
     and the frame.
   - `size_problem` says why the object cannot have a size, because it would show something wrong or
     nothing at all. `size_warning` says what is only ugly or hard to use at a size, such as a list with
     room for only one alarm.
   - `NO_LOOK`, `EXTRA_NAMES`, `REFUSED_EXTRA` and `FIXED` describe the settings that have no field.

3. Write the function, with `adds` above it. Its `size` is for larger panels, and its `small` for a
   4 inch panel. The docstring of `pycmore.ea9._sizes` has the grid of the small sizes.
   Start it with `Call`, pass each argument to `text`,
   `label`, `tag` or `set`, and end with `place`. Report a wrong value with `wrong`. A problem
   that you add this way gets the line of the caller. The arguments of `Common` need no code. If
   the function takes one of several groups of arguments, name them in `forms` of `adds`. If it adds one
   of several types, pass all of them to `adds`, and set `Call.cls` before you pass the arguments on.
   `Call.other_type` can say which argument gives an object a setting that only another type has.
   If the object has a field of `OPTIONS` in `pycmore.ea9._schema`, give the function that argument, such
   as `look`, and pass it on to `Call`. The function needs no other code for it. If a word of `look` sets
   more than `object_style`, or adds another type of object, also pass a `Looks` to `adds`, as `box` and
   `clock` do.
   `settings=` must not contradict an argument. `set` keeps it from the fields that you set. If the
   function uses a value in a calculation and does not set its field, call `decide` for the field.
4. List the class and the function in `__all__` of the module, and add the module to the imports
   below. Run `devtools/gen_settings.py`, which writes the type of `settings=`. Name that type in
   the signature, as the other functions do.
5. Write `tests/test_ea9_<module>.py`. `tests/ea9_types.py` has the checks that compare the class
   with `devtools/ea9_settings.json`. `tests/test_ea9_feel.py` finds the function itself. If it
   refuses a word, that word is not in the table of the words that all functions share. Ask before
   you add one.
6. Add one test for each function that passes every argument with its own value, and that compares
   the object with the whole object that you expect. The feel test cannot see that a function writes
   *tag* and *lamp* into each other's fields, or the lowest limit into `range.maximum`.

`SETTINGS` has rows of shared groups from `_schema`, such as `NAME` and `LABEL`, and own rows::

    *rows(("action", 0x2673, choice(ButtonAction)))

A tag has the rule `TagRef`, with the data types that it accepts. `Each` holds a tuple with a value
for each button or state, and `One` a single value that the file holds as an array. `ON_OFF` is a
flag that can be on when the file does not have it. A number from a list of the project, such as a
picture, needs a `Ref` and a table of numbers in `Maps`. If a setting depends on the project, such as
on the type of a tag, set it in `fitted`.

`TagRef.needed` says when an object needs the tag: always, never, or while an option is on. The type
needs no other check for that. `TagRef.writes` says whether C-more writes to the tag, such as when
an operator presses the object. If it does, pycmore refuses a read-only address. A time has the rule
`Seconds`.

`press_effect` says what a press writes into each of these tags. The checks of a Stop and of a window ask it.
Without your own method, the answer is that the operator chooses the value, as with a number. If a press does
one certain thing, override it, set `ROLES` to `BUTTONS` of `themes` and give the function *role*. If the operator can
see the state of such a tag on the object, override `seen_tags` too.

An object can show the number of a tag, or compare a number with it. If the tag holds whole numbers, another
object can put a point into the same number. `tag_points` says where this type puts the point, or that it shows
the number in another way. `IN_TAG` lists the numbers that are those of a tag, such as 505 for 50.5.
`pycmore.ea9._tag_numbers` compares the objects of a panel.

A choice from a list of C-more has the rule `choice` with an enum. A caller writes the name of a member in
small letters, and the rule accepts it, so the function needs no code for it. If an argument sets such a
field, give it a `Literal` with the words, such as `ActionName`. Read a value of `settings=` with
`Call.setting`, which returns the member. A message names a member with `shown`, or by its word in quotes.

`write_micro` refuses the type until `TYPES` in `pycmore.ea9._micro` has a row for it. The docstring of
that module says when a row is not enough.
"""

from __future__ import annotations

from .._calls import KINDS
from .._object import StyledObject
from ._scales import *
from .buttons import *
from .clocks import *
from .lamps import *
from .language_buttons import *
from .messages import *
from .meters import *
from .numbers import *
from .pictures import *
from .popup_windows import *
from .qr_codes import *
from .recipe_buttons import *
from .recipe_table_buttons import *
from .screen_buttons import *
from .selectors import *
from .shapes import *
from .sliders import *
from .states import *
from .strings import *
from .system_controls import *
from .texts import *
from .trends import *
from .up_downs import *
from .valves import *

CLASSES: dict[str, type[StyledObject]] = {
    name: item
    for name, item in list(globals().items())
    if isinstance(item, type) and issubclass(item, StyledObject) and item is not StyledObject
}
"""The dataclass of each EA9 type, by the name of the type."""
FUNCTIONS = tuple(KINDS)
"""The names of the functions that add an object to a screen."""
