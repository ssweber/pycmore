"""The types of `settings=`: a `TypedDict` for each function, with its names and their words.

`devtools/gen_settings.py` writes this file. Do not change it by hand. A name that starts with `_`
is a group of settings that several functions share, or the rest of the settings of one function.

Only a type checker imports this file. So `typing.get_type_hints` of a function such as `button`
raises a `NameError`, unless you pass `localns=vars(_settings)`.
"""

from typing import Literal, TypedDict

from ..tags import Tag
from ._fonts import Font
from ._images import Picture
from ._schema import FrameName

AlarmColumn = Literal["row_number", "cursor_icon", "status_icon", "activated", "alarm_number", "message", "confirm_text", "deactivated", "confirmed"]
AlarmFilter = Literal["show_all_alarms", "show_active_alarms_only", "show_deactivated_alarms_only", "show_confirmed_alarms_only", "show_unconfirmed_alarms_only"]
Alignment = Literal["top_left", "top_center", "top_right", "left", "center", "right", "bottom_left", "bottom_center", "bottom_right"]
BandSource = Literal["static", "tag"]
BarStyle = Literal["up", "down", "right", "left", "circle_1", "circle_2", "circle_3", "circle_4"]
BoxLook = Literal["rectangle", "rounded", "trapezoid", "parallelogram", "polygon", "triangle"]
ButtonOrder = Literal["across", "down"]
ClockDate = Literal["dd_mmm_yy", "dd_mm_yy", "mm_dd_yy", "yy_mm_dd"]
ClockLook = Literal["digital", "analog"]
ClockStyle = Literal["time", "date", "time_and_date"]
ClockTime = Literal["hours_24_seconds", "hours_24", "hours_12_seconds", "hours_12"]
Condition = Literal["equal", "not_equal", "less", "greater", "less_or_equal", "greater_or_equal"]
DivisionPosition = Literal["left_top", "right_bottom"]
EntryStyle = Literal["keypad", "no_keypad"]
FillEffect = Literal["solid", "horizontal_1", "horizontal_2", "horizontal_3", "horizontal_4", "horizontal_1a", "horizontal_2a", "horizontal_3a", "horizontal_4a", "vertical_1", "vertical_2", "vertical_3", "vertical_4", "vertical_1a", "vertical_2a", "vertical_3a", "vertical_4a", "diagonal_up_1", "diagonal_up_2", "diagonal_up_3", "diagonal_up_4", "diagonal_up_1a", "diagonal_up_2a", "diagonal_up_3a", "diagonal_up_4a", "diagonal_down_1", "diagonal_down_2", "diagonal_down_3", "diagonal_down_4", "diagonal_down_1a", "diagonal_down_2a", "diagonal_down_3a", "diagonal_down_4a", "corner_1", "corner_2", "corner_3", "corner_4", "corner_1a", "corner_2a", "corner_3a", "corner_4a", "center_1", "center_2", "center_1a", "center_2a", "mixed_1", "mixed_2", "mixed_3", "mixed_4", "mixed_5", "mixed_1a", "mixed_2a", "mixed_3a", "mixed_4a", "mixed_5a"]
GaugeEffect = Literal["none", "effect_1", "effect_2"]
GaugeStyle = Literal["style_1", "style_2", "style_3", "style_4", "style_5", "style_6", "style_7", "style_8"]
IntervalUnit = Literal["seconds", "minutes", "hours"]
Justify = Literal["leading_zeros", "leading_spaces", "trailing_spaces"]
LabelAlignment = Literal["left", "center", "right"]
LabelPosition = Literal["top", "bottom"]
LampLook = Literal["rectangle", "round", "power", "power_dark", "pilot", "indicator", "led", "lock", "contact", "face", "sun", "chicken", "blue_lamp", "green_lamp", "red_lamp", "white_lamp", "yellow_lamp", "blue_dome", "green_dome", "red_dome", "white_dome", "yellow_dome", "blue_square", "green_square", "red_square", "white_square", "yellow_square", "blue_framed_square", "green_framed_square", "red_framed_square", "white_framed_square", "yellow_framed_square", "blue_led", "green_led", "red_led", "white_led", "yellow_led", "blue_shiny_led", "green_shiny_led", "red_shiny_led", "white_shiny_led", "yellow_shiny_led"]
LineEnds = Literal["none", "end", "start", "both"]
LineStart = Literal["top_left", "top_right", "bottom_left", "bottom_right"]
LineStyle = Literal["solid", "dash", "dot"]
Movement = Literal["clockwise", "counter_clockwise"]
NeedleStyle = Literal["thin_line", "needle"]
NumberFormat = Literal["signed", "unsigned", "octal", "hex", "bcd", "floating_point"]
ObjectStyle = Literal["rectangle", "round"]
OtherNumber = Literal["error_message", "nothing", "last_text"]
OtherValue = Literal["error_message", "nothing", "last_picture"]
QrCorrection = Literal["low", "medium", "quartile", "high"]
RecipeAccess = Literal["edit", "look", "load"]
SampleBy = Literal["time", "tag"]
ScreenListStyle = Literal["row", "column", "grid"]
ScreenListText = Literal["screen_number", "screen_name", "screen_number_and_name"]
ScreenListType = Literal["static", "popup"]
SelectedRow = Literal["rectangle", "underline", "fill", "none"]
SelectorStyle = Literal["row", "column", "round_row", "round_column"]
SliderInput = Literal["on_demand", "direct"]
SliderStyle = Literal["up", "down", "right", "left"]
SortItem = Literal["activated", "alarm_number", "message", "confirm_text", "confirmed", "deactivated"]
SortOrder = Literal["ascending", "descending"]
SoundType = Literal["beep"]
StepOperation = Literal["add", "subtract"]
SwitchStyle = Literal["rotary", "slide_across", "slide_up", "lever_across", "lever_up", "rocker_across", "rocker_up"]
TextPosition = Literal["top", "bottom", "left", "right", "on_object"]
ThumbwheelStyle = Literal["popup", "enter", "direct"]
TrendDate = Literal["dd_mmm_yy", "dd_mm_yy", "mm_dd_yy", "yy_mm_dd"]
TrendLine = Literal["thin_solid", "thin_dashed", "thin_dotted", "thick_solid", "thick_dashed", "thick_dotted"]
TrendPoint = Literal["none", "circle", "triangle", "square"]
TrendTime = Literal["hours_12", "hours_12_seconds", "hours_24", "hours_24_seconds"]
UpDownStyle = Literal["one_button", "up_down"]
ValveStyle = Literal["up", "down", "right", "left"]
WheelFrame = Literal["frame", "line", "none"]
WheelMark = Literal["triangle", "plus_minus"]
YearDate = Literal["dd_mmm_yy", "yyyy_mm_dd_dashes", "yy_mm_dd_dashes", "mm_dd_yy_dashes", "dd_mm_yy_dashes", "mm_dd_dashes", "yyyy_mm_dd", "yy_mm_dd", "mm_dd_yy", "dd_mm_yy", "mm_dd"]

_AlarmListSettings = TypedDict("_AlarmListSettings", {
    "frame": FrameName,
    "summary": AlarmFilter,
    "date_format": YearDate,
    "time_format": ClockTime,
    "column_order": tuple[AlarmColumn | None, ...],
    "locked": bool,
    "description": str,
}, total=False)
_Header = TypedDict("_Header", {
    "header.shown": bool,
    "header.title": bool,
    "header.text_color": int,
    "header.back_color": int,
    "header.font": Font,
}, total=False)
_Rows = TypedDict("_Rows", {
    "rows.back_color": int,
    "rows.font": Font,
    "rows.characters": int,
    "rows.auto_expand": bool,
    "rows.grid": bool,
    "rows.grid_color": int,
    "rows.touch": bool,
    "rows.selected": SelectedRow,
    "rows.selected_text_color": int,
    "rows.selected_back_color": int,
}, total=False)
_Active = TypedDict("_Active", {
    "active.text_color": int,
    "active.back_color": int,
    "active.text_blink": bool,
}, total=False)
_ActiveConfirmed = TypedDict("_ActiveConfirmed", {
    "active_confirmed.text_color": int,
    "active_confirmed.back_color": int,
    "active_confirmed.text_blink": bool,
}, total=False)
_Inactive = TypedDict("_Inactive", {
    "inactive.text_color": int,
    "inactive.back_color": int,
    "inactive.text_blink": bool,
}, total=False)
_Columns = TypedDict("_Columns", {
    "columns.cursor_icon": bool,
    "columns.status_icon": bool,
    "columns.row_number": bool,
    "columns.alarm_number": bool,
    "columns.activated": bool,
    "columns.confirm_text": bool,
    "columns.deactivated": bool,
    "columns.confirmed": bool,
}, total=False)
_Buttons = TypedDict("_Buttons", {
    "buttons.shown": bool,
    "buttons.each": tuple[bool | None, ...],
    "buttons.font": Font,
}, total=False)
_Sort = TypedDict("_Sort", {
    "sort.enabled": bool,
    "sort.item": SortItem,
    "sort.order": SortOrder,
    "sort.touch_header": bool,
}, total=False)
_Visibility = TypedDict("_Visibility", {
    "visibility.enabled": bool,
    "visibility.tag": str | Tag,
    "visibility.condition": Condition,
    "visibility.value": float,
}, total=False)
_BarSettings = TypedDict("_BarSettings", {
    "frame": FrameName,
    "look": BarStyle,
    "bar_color": int,
    "bar_effect": FillEffect,
    "bar_blink": bool,
    "track_color": int,
    "track_blink": bool,
    "back_color": int,
    "back_blink": bool,
    "start_angle": int,
    "sweep": int,
    "bar_width": int,
    "locked": bool,
    "description": str,
}, total=False)
_Bipolar = TypedDict("_Bipolar", {
    "bipolar.enabled": bool,
    "bipolar.value": float,
}, total=False)
_Target = TypedDict("_Target", {
    "target.enabled": bool,
    "target.source": BandSource,
    "target.value": float,
    "target.tag": str | Tag,
    "target.color": int,
    "target.colors_above": bool,
    "target.bar_color": int,
    "target.track_color": int,
}, total=False)
_Divisions = TypedDict("_Divisions", {
    "divisions.shown": bool,
    "divisions.position": DivisionPosition,
    "divisions.major": int,
    "divisions.minor": int,
    "divisions.color": int,
    "divisions.tick_numbers": bool,
    "divisions.decimals": int,
    "divisions.font": Font,
}, total=False)
_Display = TypedDict("_Display", {
    "display.shown": bool,
    "display.justify": Justify,
    "display.total_digits": int,
    "display.fractional_digits": int,
    "display.text_color": int,
    "display.back_color": int,
    "display.font": Font,
}, total=False)
_Label = TypedDict("_Label", {
    "label.text_color": int,
    "label.back_color": int,
    "label.back_effect": FillEffect,
    "label.font": Font,
    "label.alignment": LabelAlignment,
    "label.position": LabelPosition,
}, total=False)
_Scaling = TypedDict("_Scaling", {
    "scaling.enabled": bool,
    "scaling.plc1": float,
    "scaling.plc2": float,
    "scaling.display1": float,
    "scaling.display2": float,
}, total=False)
_BoxSettings = TypedDict("_BoxSettings", {
    "advanced": bool,
    "line_width": int,
    "line_color": int,
    "line_style": LineStyle,
    "look": BoxLook,
    "sides": Literal[4, 5, 6, 8],
    "angle": int,
    "fill": bool,
    "on_color": int,
    "off_color": int,
    "locked": bool,
    "description": str,
    "corner": float,
}, total=False)
_BrightnessSettings = TypedDict("_BrightnessSettings", {
    "frame": FrameName,
    "locked": bool,
    "description": str,
}, total=False)
_Value = TypedDict("_Value", {
    "value.text_color": int,
    "value.font": Font,
    "value.text_blink": bool,
    "value.back_color": int,
    "value.back_effect": FillEffect,
    "value.back_blink": bool,
}, total=False)
_ButtonSettings = TypedDict("_ButtonSettings", {
    "frame": FrameName,
    "look": ObjectStyle,
    "label": str | tuple[str, ...],
    "press_delay": float,
    "release_delay": float,
    "sound": SoundType,
    "locked": bool,
    "description": str,
}, total=False)
_On = TypedDict("_On", {
    "on.text_color": int,
    "on.back_color": int,
    "on.back_effect": FillEffect,
    "on.font": Font,
    "on.alignment": Alignment,
    "on.text_blink": bool,
    "on.back_blink": bool,
}, total=False)
_Off = TypedDict("_Off", {
    "off.text_color": int,
    "off.back_color": int,
    "off.back_effect": FillEffect,
    "off.font": Font,
    "off.alignment": Alignment,
    "off.text_blink": bool,
    "off.back_blink": bool,
}, total=False)
_CircleSettings = TypedDict("_CircleSettings", {
    "advanced": bool,
    "line_width": int,
    "line_color": int,
    "line_style": LineStyle,
    "ellipse": bool,
    "fill": bool,
    "on_color": int,
    "off_color": int,
    "locked": bool,
    "description": str,
}, total=False)
_ClockSettings = TypedDict("_ClockSettings", {
    "frame": FrameName,
    "content": ClockStyle,
    "hours_24": bool,
    "seconds": bool,
    "date_format": ClockDate,
    "locked": bool,
    "description": str,
    "look": ClockLook,
    "second_hand": bool,
    "back_color": int,
    "back_effect": FillEffect,
    "digit_color": int,
    "hand_color": int,
    "second_hand_color": int,
}, total=False)
_Value2 = TypedDict("_Value2", {
    "value.font": Font,
    "value.text_color": int,
    "value.back_color": int,
    "value.back_effect": FillEffect,
    "value.text_blink": bool,
    "value.back_blink": bool,
}, total=False)
_GaugeSettings = TypedDict("_GaugeSettings", {
    "frame": FrameName,
    "look": GaugeStyle,
    "movement": Movement,
    "needle_style": NeedleStyle,
    "needle_color": int,
    "back_color": int,
    "back_effect": FillEffect,
    "fill_effect": GaugeEffect,
    "start_angle": int,
    "sweep": int,
    "normal_color": int,
    "locked": bool,
    "description": str,
}, total=False)
_Divisions2 = TypedDict("_Divisions2", {
    "divisions.shown": bool,
    "divisions.major": int,
    "divisions.minor": int,
    "divisions.color": int,
    "divisions.tick_numbers": bool,
    "divisions.decimals": int,
    "divisions.font": Font,
}, total=False)
_Display2 = TypedDict("_Display2", {
    "display.shown": bool,
    "display.justify": Justify,
    "display.total_digits": int,
    "display.fractional_digits": int,
    "display.text_color": int,
    "display.font": Font,
}, total=False)
_LowLow = TypedDict("_LowLow", {
    "low_low.enabled": bool,
    "low_low.color": int,
    "low_low.source": BandSource,
    "low_low.value": float,
    "low_low.tag": str | Tag,
}, total=False)
_Low = TypedDict("_Low", {
    "low.enabled": bool,
    "low.color": int,
    "low.source": BandSource,
    "low.value": float,
    "low.tag": str | Tag,
}, total=False)
_High = TypedDict("_High", {
    "high.enabled": bool,
    "high.color": int,
    "high.source": BandSource,
    "high.value": float,
    "high.tag": str | Tag,
}, total=False)
_HighHigh = TypedDict("_HighHigh", {
    "high_high.enabled": bool,
    "high_high.color": int,
    "high_high.source": BandSource,
    "high_high.value": float,
    "high_high.tag": str | Tag,
}, total=False)
_LampSettings = TypedDict("_LampSettings", {
    "frame": FrameName,
    "look": LampLook,
    "locked": bool,
    "description": str,
}, total=False)
_LanguageButtonSettings = TypedDict("_LanguageButtonSettings", {
    "frame": FrameName,
    "look": ObjectStyle,
    "label": str | tuple[str, ...],
    "locked": bool,
    "description": str,
}, total=False)
_Content = TypedDict("_Content", {
    "content.text_color": int,
    "content.back_color": int,
    "content.back_effect": FillEffect,
    "content.font": Font,
    "content.alignment": Alignment,
    "content.text_blink": bool,
    "content.back_blink": bool,
}, total=False)
_LineSettings = TypedDict("_LineSettings", {
    "advanced": bool,
    "line_width": int,
    "line_color": int,
    "line_style": LineStyle,
    "ends": LineEnds,
    "fixed": bool,
    "on_color": int,
    "off_color": int,
    "locked": bool,
    "description": str,
    "turn": LineStart,
}, total=False)
_NumericDisplaySettings = TypedDict("_NumericDisplaySettings", {
    "frame": FrameName,
    "justify": Justify,
    "total_digits": int,
    "fractional_digits": int,
    "comma_separator": bool,
    "prefix": str,
    "suffix": str,
    "use_decimal_point_tag": bool,
    "decimal_point_tag": str | Tag,
    "locked": bool,
    "description": str,
}, total=False)
_NumericEntrySettings = TypedDict("_NumericEntrySettings", {
    "frame": FrameName,
    "object_style": EntryStyle,
    "keypad": int,
    "justify": Justify,
    "total_digits": int,
    "fractional_digits": int,
    "comma_separator": bool,
    "prefix": str,
    "suffix": str,
    "use_display_tag": bool,
    "display_tag": str | Tag,
    "use_decimal_point_tag": bool,
    "decimal_point_tag": str | Tag,
    "locked": bool,
    "description": str,
}, total=False)
_Range = TypedDict("_Range", {
    "range.enabled": bool,
    "range.minimum": float,
    "range.maximum": float,
}, total=False)
_Focus = TypedDict("_Focus", {
    "focus.enabled": bool,
    "focus.tag": str | Tag,
    "focus.condition": Condition,
    "focus.value": float,
}, total=False)
_Notification = TypedDict("_Notification", {
    "notification.enabled": bool,
    "notification.tag": str | Tag,
    "notification.handshake_tag": str | Tag,
    "notification.timeout": int,
}, total=False)
_PictureSettings = TypedDict("_PictureSettings", {
    "angle": int,
    "back_color": int,
    "back_effect": FillEffect,
    "alignment": Alignment,
    "locked": bool,
    "description": str,
    "frame": FrameName,
    "back_colors": tuple[int | None, ...],
    "other_value": OtherValue,
}, total=False)
_On2 = TypedDict("_On2", {
    "on.back_color": int,
}, total=False)
_Off2 = TypedDict("_Off2", {
    "off.back_color": int,
}, total=False)
_PictureButtonSettings = TypedDict("_PictureButtonSettings", {
    "frame": FrameName,
    "label": str | tuple[str, ...],
    "press_delay": float,
    "release_delay": float,
    "sound": SoundType,
    "locked": bool,
    "description": str,
}, total=False)
_QrSettings = TypedDict("_QrSettings", {
    "frame": FrameName,
    "back_color": int,
    "back_effect": FillEffect,
    "alignment": Alignment,
    "error_correction": QrCorrection,
    "version": int,
    "mask": int,
    "label": str | tuple[str, ...],
    "locked": bool,
    "description": str,
}, total=False)
_RecipeButtonSettings = TypedDict("_RecipeButtonSettings", {
    "frame": FrameName,
    "use_load_tag": bool,
    "load_tag": str | Tag,
    "look": ObjectStyle,
    "label": str | tuple[str, ...],
    "locked": bool,
    "description": str,
}, total=False)
_RecipeTableButtonSettings = TypedDict("_RecipeTableButtonSettings", {
    "frame": FrameName,
    "access": RecipeAccess,
    "title_bar": bool,
    "insert_buttons": bool,
    "read_button": bool,
    "sheet_rows": int,
    "sheet_columns": int,
    "sheet_color": int,
    "sheet_color_2": int,
    "sheet_font": Font,
    "look": ObjectStyle,
    "label": str | tuple[str, ...],
    "locked": bool,
    "description": str,
}, total=False)
_ScreenListSettings = TypedDict("_ScreenListSettings", {
    "frame": FrameName,
    "object_type": ScreenListType,
    "button_text": ScreenListText,
    "look": ScreenListStyle,
    "button_columns": int,
    "button_rows": int,
    "button_order": ButtonOrder,
    "popup_style": ObjectStyle,
    "label": str | tuple[str, ...],
    "locked": bool,
    "description": str,
}, total=False)
_Off3 = TypedDict("_Off3", {
    "off.text_color": int,
    "off.back_color": int,
    "off.back_effect": FillEffect,
}, total=False)
_Content2 = TypedDict("_Content2", {
    "content.text": str | tuple[str, ...],
    "content.text_color": int,
    "content.back_color": int,
    "content.back_effect": FillEffect,
    "content.font": Font,
    "content.alignment": Alignment,
    "content.text_blink": bool,
    "content.back_blink": bool,
}, total=False)
_SelectorSettings = TypedDict("_SelectorSettings", {
    "frame": FrameName,
    "look": SelectorStyle,
    "back_color": int,
    "back_effect": FillEffect,
    "on_texts": tuple[str | tuple[str, ...] | None, ...],
    "press_delay": float,
    "sound": SoundType,
    "locked": bool,
    "description": str,
    "font": Font,
    "alignment": Alignment,
}, total=False)
_SliderSettings = TypedDict("_SliderSettings", {
    "frame": FrameName,
    "look": SliderStyle,
    "input_type": SliderInput,
    "track_color": int,
    "track_blink": bool,
    "back_color": int,
    "back_effect": FillEffect,
    "back_blink": bool,
    "locked": bool,
    "description": str,
}, total=False)
_SwitchSettings = TypedDict("_SwitchSettings", {
    "frame": FrameName,
    "look": SwitchStyle,
    "back_color": int,
    "press_delay": float,
    "sound": SoundType,
    "locked": bool,
    "description": str,
}, total=False)
_On3 = TypedDict("_On3", {
    "on.text_color": int,
    "on.font": Font,
    "on.text_blink": bool,
}, total=False)
_Off4 = TypedDict("_Off4", {
    "off.text_color": int,
    "off.font": Font,
    "off.text_blink": bool,
}, total=False)
_TextSettings = TypedDict("_TextSettings", {
    "frame": FrameName,
    "advanced": bool,
    "transparent": bool,
    "locked": bool,
    "description": str,
}, total=False)
_TextDisplaySettings = TypedDict("_TextDisplaySettings", {
    "frame": FrameName,
    "byte_swap": bool,
    "alignment": Alignment,
    "locked": bool,
    "description": str,
    "other_number": OtherNumber,
    "text_colors": tuple[int | None, ...],
    "back_colors": tuple[int | None, ...],
    "back_effects": tuple[FillEffect | None, ...],
    "fonts": tuple[Font | None, ...],
    "text_blinks": tuple[bool | None, ...],
    "back_blinks": tuple[bool | None, ...],
}, total=False)
_TextEntrySettings = TypedDict("_TextEntrySettings", {
    "frame": FrameName,
    "byte_swap": bool,
    "object_style": EntryStyle,
    "keypad": int,
    "alignment": Alignment,
    "locked": bool,
    "description": str,
}, total=False)
_TextLookupSettings = TypedDict("_TextLookupSettings", {
    "frame": FrameName,
    "alignment": Alignment,
    "locked": bool,
    "description": str,
}, total=False)
_ThumbwheelSettings = TypedDict("_ThumbwheelSettings", {
    "frame": FrameName,
    "object_style": ThumbwheelStyle,
    "wheels": int,
    "data_type": NumberFormat,
    "back_color": int,
    "back_effect": FillEffect,
    "back_blink": bool,
    "mark": WheelMark,
    "rollover": bool,
    "locked": bool,
    "description": str,
}, total=False)
_Up = TypedDict("_Up", {
    "up.mark_color": int,
    "up.back_color": int,
    "up.back_effect": FillEffect,
    "up.frame": WheelFrame,
    "up.frame_color": int,
}, total=False)
_Number = TypedDict("_Number", {
    "number.text_color": int,
    "number.back_color": int,
    "number.back_effect": FillEffect,
    "number.font": Font,
    "number.text_blink": bool,
    "number.frame": WheelFrame,
    "number.frame_color": int,
}, total=False)
_Down = TypedDict("_Down", {
    "down.mark_color": int,
    "down.back_color": int,
    "down.back_effect": FillEffect,
    "down.frame": WheelFrame,
    "down.frame_color": int,
}, total=False)
_TrendSettings = TypedDict("_TrendSettings", {
    "frame": FrameName,
    "line_names": tuple[str | tuple[str, ...] | None, ...],
    "line_colors": tuple[int | None, ...],
    "line_styles": tuple[TrendLine | None, ...],
    "point_styles": tuple[TrendPoint | None, ...],
    "legend": bool,
    "hide_lines": bool,
    "decimals": int,
    "points": int,
    "stored_points": int,
    "sample_by": SampleBy,
    "interval": int,
    "interval_unit": IntervalUnit,
    "trigger_tag": str | Tag,
    "trigger_state": int,
    "times": bool,
    "time_format": TrendTime,
    "date_format": TrendDate,
    "record_tag": str | Tag,
    "clear_tag": str | Tag,
    "back_color": int,
    "chart_color": int,
    "chart_effect": FillEffect,
    "axis_color": int,
    "grid_color": int,
    "number_color": int,
    "number_font": Font,
    "label": str | tuple[str, ...],
    "locked": bool,
    "description": str,
}, total=False)
_XAxis = TypedDict("_XAxis", {
    "x_axis.shown": bool,
    "x_axis.major": int,
    "x_axis.minor": int,
    "x_axis.grid": bool,
    "x_axis.tick_numbers": bool,
    "x_axis.title": str | tuple[str, ...],
    "x_axis.title_color": int,
}, total=False)
_YAxis = TypedDict("_YAxis", {
    "y_axis.shown": bool,
    "y_axis.major": int,
    "y_axis.minor": int,
    "y_axis.grid": bool,
    "y_axis.tick_numbers": bool,
    "y_axis.title": str | tuple[str, ...],
    "y_axis.title_color": int,
}, total=False)
_Buttons2 = TypedDict("_Buttons2", {
    "buttons.scroll": bool,
    "buttons.pause": bool,
    "buttons.stop": bool,
    "buttons.clear": bool,
}, total=False)
_UpDownSettings = TypedDict("_UpDownSettings", {
    "frame": FrameName,
    "read_tag": str | Tag,
    "object_style": UpDownStyle,
    "data_type": NumberFormat,
    "operation": StepOperation,
    "rollover": bool,
    "locked": bool,
    "description": str,
}, total=False)
_ValveSettings = TypedDict("_ValveSettings", {
    "frame": FrameName,
    "opened": str | Tag,
    "closed": str | Tag,
    "look": ValveStyle,
    "text_position": TextPosition,
    "texts": tuple[str | tuple[str, ...] | None, ...],
    "text_colors": tuple[int | None, ...],
    "back_colors": tuple[int | None, ...],
    "text_font": Font,
    "text_blink": tuple[bool | None, ...],
    "back_blink": tuple[bool | None, ...],
    "transparent": bool,
    "locked": bool,
    "description": str,
}, total=False)
_Value3 = TypedDict("_Value3", {
    "value.back_color": int,
    "value.back_effect": FillEffect,
    "value.back_blink": bool,
}, total=False)


class AlarmListSettings(_AlarmListSettings, _Header, _Rows, _Active, _ActiveConfirmed, _Inactive, _Columns, _Buttons, _Sort, _Visibility):
    """The settings of `alarm_list`."""


class BarSettings(_Visibility, _BarSettings, _Bipolar, _Target, _Divisions, _Display, _Label, _Scaling):
    """The settings of `bar`."""


class BoxSettings(_Visibility, _BoxSettings):
    """The settings of `box`."""


class BrightnessSettings(_Visibility, _Label, _BrightnessSettings, _Value):
    """The settings of `brightness`."""


class ButtonSettings(_Visibility, _Label, _ButtonSettings, _On, _Off):
    """The settings of `button`."""


class CircleSettings(_Visibility, _CircleSettings):
    """The settings of `circle`."""


class ClockSettings(_Visibility, _Label, _ClockSettings, _Value2):
    """The settings of `clock`."""


class GaugeSettings(_Visibility, _Label, _Scaling, _GaugeSettings, _Divisions2, _Display2, _LowLow, _Low, _High, _HighHigh):
    """The settings of `gauge`."""


class LampSettings(_Visibility, _Label, _On, _Off, _LampSettings):
    """The settings of `lamp`."""


class LanguageButtonSettings(_Visibility, _Label, _LanguageButtonSettings, _Content):
    """The settings of `language_button`."""


class LineSettings(_Visibility, _LineSettings):
    """The settings of `line`."""


class NumericDisplaySettings(_Visibility, _Label, _Scaling, _Value2, _NumericDisplaySettings):
    """The settings of `numeric_display`."""


class NumericEntrySettings(_Visibility, _Label, _Scaling, _Value2, _NumericEntrySettings, _Range, _Focus, _Notification):
    """The settings of `numeric_entry`."""


class PictureSettings(_Visibility, _PictureSettings, _On2, _Off2):
    """The settings of `picture`."""


class PictureButtonSettings(_Visibility, _Label, _On2, _Off2, _PictureButtonSettings):
    """The settings of `picture_button`."""


class QrSettings(_Visibility, _Label, _QrSettings):
    """The settings of `qr`."""


class RecipeButtonSettings(_Visibility, _Label, _Content, _Notification, _RecipeButtonSettings):
    """The settings of `recipe_button`."""


class RecipeTableButtonSettings(_Visibility, _Label, _Content, _RecipeTableButtonSettings):
    """The settings of `recipe_table_button`."""


class ScreenButtonSettings(_Visibility, _BrightnessSettings, _Content):
    """The settings of `screen_button`."""


class ScreenListSettings(_Visibility, _Label, _On, _ScreenListSettings, _Off3, _Content2):
    """The settings of `screen_list`."""


class SelectorSettings(_Visibility, _Label, _On, _Off, _SelectorSettings):
    """The settings of `selector`."""


class SliderSettings(_Visibility, _Divisions, _Display, _Label, _Scaling, _SliderSettings):
    """The settings of `slider`."""


class SwitchSettings(_Visibility, _Label, _SwitchSettings, _On3, _Off4):
    """The settings of `switch`."""


class SystemButtonSettings(_Visibility, _Label, _LanguageButtonSettings, _Content):
    """The settings of `system_button`."""


class TextSettings(_Visibility, _Content, _TextSettings):
    """The settings of `text`."""


class TextDisplaySettings(_Visibility, _Label, _On, _Off, _Value2, _TextDisplaySettings):
    """The settings of `text_display`."""


class TextEntrySettings(_Visibility, _Label, _Value2, _Focus, _TextEntrySettings):
    """The settings of `text_entry`."""


class TextLookupSettings(_Visibility, _Label, _TextLookupSettings):
    """The settings of `text_lookup`."""


class ThumbwheelSettings(_Visibility, _Label, _ThumbwheelSettings, _Up, _Number, _Down):
    """The settings of `thumbwheel`."""


class TrendSettings(_Visibility, _Label, _TrendSettings, _XAxis, _YAxis, _Buttons2):
    """The settings of `trend`."""


class UpDownSettings(_Visibility, _Label, _Range, _Content2, _UpDownSettings):
    """The settings of `up_down`."""


class ValveSettings(_Visibility, _Label, _ValveSettings):
    """The settings of `valve`."""


class VolumeSettings(_Visibility, _Label, _BrightnessSettings, _Value3):
    """The settings of `volume`."""
