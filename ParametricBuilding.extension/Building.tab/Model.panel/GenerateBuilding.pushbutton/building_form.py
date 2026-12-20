# -*- coding: utf-8 -*-
# UI layer for the parametric building generator.
# Single responsibility: collect user input through a window and return a validated
# models.BuildingInputs. It knows nothing about how building_generator.py or revit_interface.py
# use that data afterwards. Two optional callbacks, supplied by script.py, feed the live preview:
#   profile_info(name)        -> models.ProfileDimensions of a Revit profile (decides which options apply)
#   preview_geometry(inputs)  -> models.BuildingGeometry (the generator output, drawn in the preview)
# Without them the window still works, just without the previews.
#
# UI technology: System.Windows.Forms through clr / pythonnet. The other two options were ruled
# out on pyRevit's CPython engine: pyrevit.forms.WPFWindow (explicitly disabled there) and tkinter
# (the bundled Python ships without Tcl/Tk). The previews are painted with GDI+ into a Bitmap
# (drawing commands come from preview.py), so no WPF is needed for custom drawing.
#
# Layout: nothing is positioned by hand. TableLayoutPanels compute every size, hidden rows collapse,
# and the window can be resized. Left: four tabs with the inputs. Right: preview of the building.
# Bottom: summary line and the Generate / Cancel buttons.

import clr
clr.AddReference('System.Windows.Forms')
clr.AddReference('System.Drawing')

from System import Array
from System.Windows.Forms import (
    Form, Label, TextBox, ComboBox, Button, Panel, FlowLayoutPanel, TableLayoutPanel,
    TabControl, TabPage, PictureBox, RadioButton, RowStyle, ColumnStyle, SizeType, AutoSizeMode,
    AnchorStyles, DockStyle, FlowDirection, Padding, Screen, ComboBoxStyle, FormBorderStyle,
    FormStartPosition, Appearance, FlatStyle, PictureBoxSizeMode, MessageBox, MessageBoxButtons,
    MessageBoxIcon,
)
from System.Drawing import (
    Size, Font, FontStyle, GraphicsUnit, Color, Bitmap, Graphics, Pen, SolidBrush, PointF,
)
from System.Drawing.Drawing2D import SmoothingMode
from System.Drawing.Text import TextRenderingHint

from Autodesk.Revit.DB import FilteredElementCollector, FamilySymbol, BuiltInCategory

import models
import brace_sections
import preview

# ---------------------------------------------------------------------------------------
# Choices shown to the user  (label -> enum name / enum member)
# ---------------------------------------------------------------------------------------

ROOF_TYPES = [("Gable (two slopes)", "GABLE"), ("Mono-pitch (one slope)", "MONO_PITCH"), ("Flat", "FLAT")]
LOW_SIDES = [("Left", "left"), ("Right", "right")]
LATERAL_MODES = [("None", "NONE"), ("End bays", "END_BAYS"), ("End bays + central bay(s)", "END_AND_MIDDLE_BAYS")]
ROOF_MODES = [
    ("None", "NONE"),
    ("End bays", "END_BAYS"),
    ("End bays + edge cells", "END_BAYS_PLUS_BORDERS"),
    ("End bays + central bay(s)", "END_AND_MIDDLE_BAYS"),
    ("End bays + central bay(s) + edge cells", "END_AND_MIDDLE_BAYS_PLUS_BORDERS"),
    ("All bays", "ALL_BAYS"),
]
PATTERNS = [("X (St. Andrew's cross)", "X"), ("K (converging at mid-bay)", "K")]
ARRANGEMENTS = [
    ("Single profile", models.BraceArrangement.SINGLE),
    ("Double L - T shape (back to back)", models.BraceArrangement.DOUBLE_L_T),
    ("Double L - X shape (opposite corners)", models.BraceArrangement.DOUBLE_L_X),
]
CONTINUOUS = [("Diagonal A continuous (B split)", models.DiagonalChoice.A),
              ("Diagonal B continuous (A split)", models.DiagonalChoice.B)]
GRID_CORNERS = [("Bottom-left (x = 0, y = 0)", models.GridCorner.BOTTOM_LEFT),
                ("Bottom-right (x = width, y = 0)", models.GridCorner.BOTTOM_RIGHT),
                ("Top-left (x = 0, y = length)", models.GridCorner.TOP_LEFT),
                ("Top-right (x = width, y = length)", models.GridCorner.TOP_RIGHT)]
WEBS = [("Web in the bracing plane", models.WebOrientation.IN_PLANE),
        ("Web perpendicular to the plane", models.WebOrientation.PERPENDICULAR)]
FLANGES = [("Flanges up", models.FlangeSide.UP), ("Flanges down", models.FlangeSide.DOWN)]   # single L (back to back) and T
VARIANTS = [("Variant A", models.XVariant.A), ("Variant B (mirrored)", models.XVariant.B)]

NO_PURLINS_LABEL = "(no purlins)"
PURLIN_WEBS = [("Web toward the low side (eave)", models.PurlinWebSide.LOW),
               ("Web toward the high side (ridge)", models.PurlinWebSide.HIGH)]

FORM_SIZE = Size(1200, 780)
FORM_MIN_SIZE = Size(1000, 640)
LEFT_WIDTH = 620
SECTION_PREVIEW = Size(176, 200)
LABEL_WIDTH = 168
SLATE = (30, 41, 59)
MUTED = (100, 116, 139)
SURFACE = (248, 250, 252)


def _labels(choices):
    return [label for label, _ in choices]


def _lookup(choices, label):
    for text, value in choices:
        if text == label:
            return value
    return choices[0][1]


def _list_profile_names(doc, category, family_name=None):
    """Sorted, de-duplicated names of the FamilySymbols of a structural category loaded in the
    document. If family_name is given, only the types of that family."""
    names = set()
    collector = FilteredElementCollector(doc).OfClass(FamilySymbol).OfCategory(category)
    for symbol in collector:
        if family_name is not None and symbol.Family.Name != family_name:
            continue
        names.add(symbol.Name)
    return sorted(names)


def _list_framing_by_family(doc):
    """{family name: [type names]} of the structural framing types loaded in the document."""
    result = {}
    collector = FilteredElementCollector(doc).OfClass(FamilySymbol).OfCategory(BuiltInCategory.OST_StructuralFraming)
    for symbol in collector:
        result.setdefault(symbol.Family.Name, set()).add(symbol.Name)
    return {family: sorted(names) for family, names in result.items()}


def _color(rgb):
    return Color.FromArgb(rgb[0], rgb[1], rgb[2])


# ---------------------------------------------------------------------------------------
# GDI+ painter for preview.py commands
# ---------------------------------------------------------------------------------------

class GdiCanvas:
    """Paints preview.py commands into a Bitmap."""
    def __init__(self, width, height):
        self.width, self.height = max(int(width), 20), max(int(height), 20)
        self.bitmap = Bitmap(self.width, self.height)
        self.graphics = Graphics.FromImage(self.bitmap)
        self.graphics.SmoothingMode = SmoothingMode.AntiAlias
        self.graphics.TextRenderingHint = TextRenderingHint.AntiAliasGridFit
        self._pens, self._brushes, self._fonts = {}, {}, {}

    def _pen(self, color, width):
        key = (color, round(width, 2))
        if key not in self._pens:
            self._pens[key] = Pen(_color(color), float(max(width, 0.5)))
        return self._pens[key]

    def _brush(self, color):
        if color not in self._brushes:
            self._brushes[color] = SolidBrush(_color(color))
        return self._brushes[color]

    def _font(self, size):
        if size not in self._fonts:
            self._fonts[size] = Font("Segoe UI", float(size), FontStyle.Regular, GraphicsUnit.Pixel)
        return self._fonts[size]

    def paint(self, commands):
        g = self.graphics
        for command in commands:
            kind = command[0]
            if kind == "line":
                _, x1, y1, x2, y2, color, width = command
                g.DrawLine(self._pen(color, width), float(x1), float(y1), float(x2), float(y2))
            elif kind == "poly":
                _, points, fill, outline, width = command
                array = Array[PointF]([PointF(float(x), float(y)) for x, y in points])
                if fill is not None:
                    g.FillPolygon(self._brush(fill), array)
                if outline is not None:
                    g.DrawPolygon(self._pen(outline, width), array)
            elif kind == "circle":
                _, cx, cy, radius, fill, outline, width = command
                x, y, d = float(cx - radius), float(cy - radius), float(2 * radius)
                if fill is not None:
                    g.FillEllipse(self._brush(fill), x, y, d, d)
                if outline is not None:
                    g.DrawEllipse(self._pen(outline, width), x, y, d, d)
            elif kind == "text":
                _, x, y, text, color, size, align = command
                font = self._font(size)
                measured = g.MeasureString(text, font)
                left = float(x) - (0.0 if align == "l" else measured.Width / 2 if align == "c" else measured.Width)
                g.DrawString(text, font, self._brush(color), float(left), float(y) - measured.Height / 2)

    def finish(self):
        self.graphics.Dispose()
        return self.bitmap


def _show_commands(picture_box, commands):
    """Paints commands into a new bitmap sized like the PictureBox and swaps it in."""
    canvas = GdiCanvas(picture_box.Width, picture_box.Height)
    canvas.paint(commands)
    old = picture_box.Image
    picture_box.Image = canvas.finish()
    if old is not None:
        old.Dispose()


# ---------------------------------------------------------------------------------------
# The window
# ---------------------------------------------------------------------------------------

class BuildingForm(Form):
    def __init__(self, doc, profile_info=None, preview_geometry=None):
        Form.__init__(self)
        self.doc = doc
        self.profile_info = profile_info
        self.preview_geometry = preview_geometry
        self.result = None
        self.ready = False
        self.entries = {}
        self.labels = {}
        self._dims_cache = {}
        self._building = True
        self._current_view = "3D"

        self.column_profiles = _list_profile_names(doc, BuiltInCategory.OST_StructuralColumns)
        self.beam_profiles = _list_profile_names(doc, BuiltInCategory.OST_StructuralFraming)
        framing = _list_framing_by_family(doc)
        self.purlin_profiles = framing.get(models.ROOF_PURLIN_FAMILY_NAME, [])
        # bracing profiles: angles first (the usual choice), then everything else
        angles = framing.get(models.BRACE_L_FAMILY_NAME, [])
        self.brace_profiles = angles + [n for n in self.beam_profiles if n not in angles]

        if not self.column_profiles:
            MessageBox.Show(u"No structural column profiles are loaded in the document.",
                            u"No profiles", MessageBoxButtons.OK, MessageBoxIcon.Error)
            return
        if not self.beam_profiles:
            MessageBox.Show(u"No structural framing profiles are loaded in the document.",
                            u"No profiles", MessageBoxButtons.OK, MessageBoxIcon.Error)
            return

        self._build_ui()
        self.ready = True

    # --- UI construction ---

    def _build_ui(self):
        self.Text = "Parametric Industrial Building"
        self.Font = Font("Segoe UI", 9.0)
        self.BackColor = _color(SURFACE)
        self.FormBorderStyle = FormBorderStyle.Sizable
        self.StartPosition = FormStartPosition.CenterScreen
        self.MaximizeBox = True
        self.MinimizeBox = False
        self.MinimumSize = FORM_MIN_SIZE
        work = Screen.PrimaryScreen.WorkingArea
        self.ClientSize = Size(min(FORM_SIZE.Width, work.Width - 40), min(FORM_SIZE.Height, work.Height - 100))

        root = TableLayoutPanel()
        root.Dock = DockStyle.Fill
        root.ColumnCount = 1
        root.RowCount = 2
        root.ColumnStyles.Add(ColumnStyle(SizeType.Percent, 100.0))
        root.RowStyles.Add(RowStyle(SizeType.Percent, 100.0))
        root.RowStyles.Add(RowStyle(SizeType.Absolute, 56.0))
        self.Controls.Add(root)

        main = TableLayoutPanel()
        main.Dock = DockStyle.Fill
        main.ColumnCount = 2
        main.RowCount = 1
        main.ColumnStyles.Add(ColumnStyle(SizeType.Absolute, float(LEFT_WIDTH)))
        main.ColumnStyles.Add(ColumnStyle(SizeType.Percent, 100.0))
        main.RowStyles.Add(RowStyle(SizeType.Percent, 100.0))
        main.Padding = Padding(10, 10, 10, 0)
        root.Controls.Add(main, 0, 0)

        # ---- left: tabs ----
        self.tabs = TabControl()
        self.tabs.Dock = DockStyle.Fill
        main.Controls.Add(self.tabs, 0, 0)

        self._build_geometry_tab()
        self._build_profiles_tab()
        self._build_bracing_tab()
        self._build_purlins_tab()

        # ---- right: preview ----
        right = TableLayoutPanel()
        right.Dock = DockStyle.Fill
        right.ColumnCount = 1
        right.RowCount = 3
        right.ColumnStyles.Add(ColumnStyle(SizeType.Percent, 100.0))
        right.RowStyles.Add(RowStyle(SizeType.AutoSize))
        right.RowStyles.Add(RowStyle(SizeType.Percent, 100.0))
        right.RowStyles.Add(RowStyle(SizeType.AutoSize))
        right.Padding = Padding(12, 0, 0, 0)
        main.Controls.Add(right, 1, 0)

        selector = FlowLayoutPanel()
        selector.AutoSize = True
        selector.Dock = DockStyle.Fill
        selector.Margin = Padding(0, 0, 0, 6)
        right.Controls.Add(selector, 0, 0)
        self.view_buttons = {}
        for view in preview.VIEWS:
            button = RadioButton()
            button.Text = view
            button.Appearance = Appearance.Button
            button.FlatStyle = FlatStyle.System
            button.AutoSize = False
            button.Size = Size(88, 28)
            button.Margin = Padding(0, 0, 4, 0)
            button.Checked = (view == self._current_view)
            button.CheckedChanged += self._on_view_changed
            selector.Controls.Add(button)
            self.view_buttons[view] = button

        self.preview_box = PictureBox()
        self.preview_box.Dock = DockStyle.Fill
        self.preview_box.BackColor = Color.White
        self.preview_box.SizeMode = PictureBoxSizeMode.Normal
        self.preview_box.Resize += self._on_preview_resized
        right.Controls.Add(self.preview_box, 0, 1)

        self.status_label = Label()
        self.status_label.AutoSize = True
        self.status_label.Dock = DockStyle.Fill
        self.status_label.Margin = Padding(0, 6, 0, 0)
        self.status_label.MaximumSize = Size(900, 0)
        self.status_label.ForeColor = _color(MUTED)
        right.Controls.Add(self.status_label, 0, 2)

        # ---- bottom bar ----
        bar = TableLayoutPanel()
        bar.Dock = DockStyle.Fill
        bar.ColumnCount = 2
        bar.RowCount = 1
        bar.ColumnStyles.Add(ColumnStyle(SizeType.Percent, 100.0))
        bar.ColumnStyles.Add(ColumnStyle(SizeType.AutoSize))
        bar.RowStyles.Add(RowStyle(SizeType.Percent, 100.0))
        bar.Padding = Padding(12, 8, 12, 8)
        root.Controls.Add(bar, 0, 1)

        self.summary_label = Label()
        self.summary_label.Dock = DockStyle.Fill
        self.summary_label.AutoSize = False
        self.summary_label.TextAlign = _middle_left()
        self.summary_label.ForeColor = _color(SLATE)
        bar.Controls.Add(self.summary_label, 0, 0)

        buttons = FlowLayoutPanel()
        buttons.AutoSize = True
        buttons.FlowDirection = FlowDirection.RightToLeft
        buttons.Dock = DockStyle.Fill
        bar.Controls.Add(buttons, 1, 0)

        self.btn_generate = Button()
        self.btn_generate.Text = "Generate"
        self.btn_generate.Size = Size(110, 32)
        self.btn_generate.Click += self._on_generate
        buttons.Controls.Add(self.btn_generate)

        self.btn_cancel = Button()
        self.btn_cancel.Text = "Cancel"
        self.btn_cancel.Size = Size(90, 32)
        self.btn_cancel.Click += self._on_cancel
        buttons.Controls.Add(self.btn_cancel)

        self.AcceptButton = self.btn_generate
        self.CancelButton = self.btn_cancel

        self._building = False
        self._update_visibility()
        self.Shown += self._on_shown

    # -- tab pages --

    def _new_tab(self, title):
        page = TabPage(title)
        page.Padding = Padding(4)
        scroll = Panel()
        scroll.Dock = DockStyle.Fill
        scroll.AutoScroll = True
        page.Controls.Add(scroll)
        table = _field_table()
        scroll.Controls.Add(table)
        self.tabs.TabPages.Add(page)
        return table

    def _build_geometry_tab(self):
        t = self._new_tab("Geometry")
        self._heading(t, "Building")
        self._entry(t, "eave_height", "Eave height [m]", "6.0")
        self._entry(t, "width", "Width between column axes [m]", "20.0")
        self._entry(t, "bay_spacing", "Bay spacing [m]", "5.0")
        self._entry(t, "bay_count", "Number of bays", "4")
        self._combo(t, "grid_corner", "Grid numbering starts at", _labels(GRID_CORNERS), GRID_CORNERS[0][0])
        self._heading(t, "Roof")
        self._combo(t, "roof_type", "Roof type", _labels(ROOF_TYPES), ROOF_TYPES[0][0])
        self._entry(t, "roof_angle", "Roof angle [deg]", "10.0")
        self._combo(t, "low_side", "Low side", _labels(LOW_SIDES), LOW_SIDES[0][0])
        self._entry(t, "low_column_height", "Low-side height [m] (empty = from angle)", "")

    def _build_profiles_tab(self):
        t = self._new_tab("Profiles")
        self._heading(t, "Frame")
        self._combo(t, "column_profile", "Column", self.column_profiles, self.column_profiles[0])
        self._combo(t, "beam_profile", "Main beam (rafter)", self.beam_profiles, self.beam_profiles[0])
        self._heading(t, "Secondary members")
        self._combo(t, "girt_profile", "Girt (lateral strut)", self.beam_profiles, self.beam_profiles[0])
        self._entry(t, "girt_bay_count", "Girt divisions per face (rows)", "3")
        self._combo(t, "roof_strut_profile", "Roof strut", self.beam_profiles, self.beam_profiles[0])
        self._entry(t, "roof_strut_bay_count", "Roof strut divisions across the width", "4")
        self._entry(t, "base_offset", "Base offset of the lowest row [m]", "0.0")

    def _build_bracing_tab(self):
        page = TabPage("Primary bracing")
        page.Padding = Padding(4)
        scroll = Panel()
        scroll.Dock = DockStyle.Fill
        scroll.AutoScroll = True
        page.Controls.Add(scroll)
        stack = TableLayoutPanel()
        stack.Dock = DockStyle.Top
        stack.AutoSize = True
        stack.AutoSizeMode = AutoSizeMode.GrowAndShrink
        stack.ColumnCount = 1
        stack.ColumnStyles.Add(ColumnStyle(SizeType.Percent, 100.0))
        stack.Padding = Padding(4, 0, 4, 8)
        scroll.Controls.Add(stack)
        self.tabs.TabPages.Add(page)

        self.section_boxes = {}
        for group, title in (("lat", "Lateral faces"), ("roof", "Roof (always X)")):
            header = Label()
            header.Text = title
            header.AutoSize = True
            header.Font = Font("Segoe UI", 9.5, FontStyle.Bold)
            header.Margin = Padding(0, 10, 0, 4)
            stack.Controls.Add(header)

            pair = TableLayoutPanel()
            pair.AutoSize = True
            pair.AutoSizeMode = AutoSizeMode.GrowAndShrink
            pair.Dock = DockStyle.Top
            pair.ColumnCount = 2
            pair.RowCount = 1
            pair.ColumnStyles.Add(ColumnStyle(SizeType.Percent, 100.0))
            pair.ColumnStyles.Add(ColumnStyle(SizeType.Absolute, float(SECTION_PREVIEW.Width + 8)))
            stack.Controls.Add(pair)

            fields = _field_table(label_width=122)
            pair.Controls.Add(fields, 0, 0)
            box = PictureBox()
            box.Size = SECTION_PREVIEW
            box.BackColor = Color.White
            box.Anchor = AnchorStyles.Top | AnchorStyles.Left
            pair.Controls.Add(box, 1, 0)
            self.section_boxes[group] = box

            if group == "lat":
                self._combo(fields, "lat_mode", "Bracing", _labels(LATERAL_MODES), LATERAL_MODES[0][0])
                self._combo(fields, "lat_pattern", "Pattern", _labels(PATTERNS), PATTERNS[0][0])
            else:
                self._combo(fields, "roof_mode", "Bracing", _labels(ROOF_MODES), ROOF_MODES[0][0])
            default_profile = self.brace_profiles[0]
            self._combo(fields, group + "_profile", "Profile", self.brace_profiles, default_profile)
            self._combo(fields, group + "_arrangement", "Arrangement", _labels(ARRANGEMENTS), ARRANGEMENTS[0][0])
            self._combo(fields, group + "_web", "Web orientation", _labels(WEBS), WEBS[0][0])
            self._combo(fields, group + "_flange", "Flanges", _labels(FLANGES), FLANGES[0][0])
            self._combo(fields, group + "_variant", "X variant", _labels(VARIANTS), VARIANTS[0][0])
            self._combo(fields, group + "_continuous", "X crossing", _labels(CONTINUOUS), CONTINUOUS[0][0])
            self._entry(fields, group + "_plate", "Gusset plate S [mm]", "10")
            self._entry(fields, group + "_tie", "Tie plate S2 [mm]", "10")

    def _build_purlins_tab(self):
        t = self._new_tab("Roof purlins")
        self._heading(t, "Purlins (C sections along the slope)")
        self._combo(t, "roof_purlin_profile", "Purlin profile", [NO_PURLINS_LABEL] + self.purlin_profiles,
                    self.purlin_profiles[0] if self.purlin_profiles else NO_PURLINS_LABEL)
        self._combo(t, "roof_purlin_web", "Web orientation", _labels(PURLIN_WEBS), PURLIN_WEBS[0][0])
        self._entry(t, "roof_purlin_max_spacing", "Maximum axis spacing along the slope [m]", "1.5")
        self._entry(t, "roof_purlin_edge_offset", "Offset from the column face [mm]", "150")
        self._entry(t, "roof_purlin_ridge_offset", "Offset from the ridge [mm]", "150")

    # -- field helpers (every field is one row: label | control) --

    def _heading(self, table, title):
        label = Label()
        label.Text = title
        label.AutoSize = True
        label.Font = Font("Segoe UI", 9.5, FontStyle.Bold)
        label.Margin = Padding(0, 12, 0, 4)
        row = _next_row(table)
        table.Controls.Add(label, 0, row)
        table.SetColumnSpan(label, 2)

    def _add_row(self, table, key, label_text, control):
        label = Label()
        label.Text = label_text
        label.AutoSize = True
        label.Anchor = AnchorStyles.Left
        label.Margin = Padding(0, 6, 6, 0)
        control.Dock = DockStyle.Fill
        control.Margin = Padding(0, 2, 0, 2)
        row = _next_row(table)
        table.Controls.Add(label, 0, row)
        table.Controls.Add(control, 1, row)
        self.entries[key] = control
        self.labels[key] = label

    def _entry(self, table, key, label_text, default):
        box = TextBox()
        box.Text = default
        box.TextChanged += self._on_changed
        self._add_row(table, key, label_text, box)

    def _combo(self, table, key, label_text, options, default):
        combo = ComboBox()
        combo.DropDownStyle = ComboBoxStyle.DropDownList
        for option in options:
            combo.Items.Add(option)
        combo.DropDownWidth = 320            # long labels must stay readable in the drop-down list
        combo.SelectedItem = default
        combo.SelectedIndexChanged += self._on_changed
        self._add_row(table, key, label_text, combo)

    def _value(self, key):
        """Current value of a control, whether it is a TextBox or a ComboBox."""
        control = self.entries[key]
        if isinstance(control, ComboBox):
            return control.SelectedItem
        return control.Text

    def _set_visible(self, key, visible):
        self.entries[key].Visible = visible
        self.labels[key].Visible = visible

    # --- events ---

    def _on_changed(self, sender, args):
        if self._building:
            return
        self._update_visibility()

    def _on_view_changed(self, sender, args):
        if sender.Checked:
            self._current_view = sender.Text
            self._refresh_preview()

    def _on_preview_resized(self, sender, args):
        if not self._building:
            self._refresh_preview()

    def _on_shown(self, sender, args):
        self._refresh_preview()
        self._refresh_sections()

    def _on_generate(self, sender, args):
        try:
            self.result = self._build_inputs()
        except ValueError as error:
            MessageBox.Show(str(error), u"Invalid input", MessageBoxButtons.OK, MessageBoxIcon.Error)
            return
        self.Close()

    def _on_cancel(self, sender, args):
        self.result = None
        self.Close()

    # --- visibility rules ---

    def _dims(self, name):
        """ProfileDimensions of a profile (cached), or None when unknown / no callback."""
        if not name or self.profile_info is None:
            return None
        if name not in self._dims_cache:
            try:
                self._dims_cache[name] = self.profile_info(name)
            except Exception:
                self._dims_cache[name] = None
        return self._dims_cache[name]

    def _update_visibility(self):
        roof_name = _lookup(ROOF_TYPES, self._value("roof_type"))
        is_flat = roof_name == "FLAT"
        self._set_visible("roof_angle", not is_flat)
        self._set_visible("low_side", roof_name == "MONO_PITCH")
        self._set_visible("low_column_height", roof_name == "MONO_PITCH")

        purlins_on = self._value("roof_purlin_profile") != NO_PURLINS_LABEL
        self._set_visible("roof_purlin_web", purlins_on and not is_flat)
        self._set_visible("roof_purlin_max_spacing", purlins_on)
        self._set_visible("roof_purlin_edge_offset", purlins_on)
        self._set_visible("roof_purlin_ridge_offset", purlins_on and roof_name == "GABLE")

        for group in ("lat", "roof"):
            active = _lookup(LATERAL_MODES if group == "lat" else ROOF_MODES, self._value(group + "_mode")) != "NONE"
            if group == "lat":
                self._set_visible("lat_pattern", active)
            self._set_visible(group + "_profile", active)
            self._set_visible(group + "_arrangement", active)
            dims = self._dims(self._value(group + "_profile"))
            kind = dims.kind if dims is not None else models.PROFILE_KIND_L
            is_l = kind == models.PROFILE_KIND_L
            arrangement_combo = self.entries[group + "_arrangement"]
            arrangement_combo.Enabled = is_l
            if not is_l and arrangement_combo.SelectedItem != ARRANGEMENTS[0][0]:
                arrangement_combo.SelectedItem = ARRANGEMENTS[0][0]
            arrangement = _lookup(ARRANGEMENTS, self._value(group + "_arrangement"))
            single = arrangement == models.BraceArrangement.SINGLE
            self._set_visible(group + "_web", active and single and kind == models.PROFILE_KIND_RECT)
            self._set_visible(group + "_flange", active and is_l and arrangement != models.BraceArrangement.DOUBLE_L_X)
            is_x_pattern = group == "roof" or _lookup(PATTERNS, self._value("lat_pattern")) == "X"
            self._set_visible(group + "_continuous", active and is_l and is_x_pattern
                              and arrangement != models.BraceArrangement.SINGLE)
            self._set_visible(group + "_variant", active and arrangement == models.BraceArrangement.DOUBLE_L_X)
            self._set_visible(group + "_plate", active)
            self._set_visible(group + "_tie", active and arrangement == models.BraceArrangement.DOUBLE_L_X)
            self.section_boxes[group].Visible = active
        self._refresh_preview()
        self._refresh_sections()

    # --- previews ---

    def _try_inputs(self):
        """(BuildingInputs, None) or (None, message) - never raises."""
        try:
            return self._build_inputs(), None
        except ValueError as error:
            return None, str(error)
        except Exception as error:      # defensive: a half-typed value must never break the window
            return None, str(error)

    def _refresh_preview(self):
        if self._building or not self.ready:
            return
        width, height = self.preview_box.Width, self.preview_box.Height
        if width < 40 or height < 40:
            return
        inputs, error = self._try_inputs()
        building = None
        if inputs is not None and self.preview_geometry is not None:
            try:
                building = self.preview_geometry(inputs)
            except Exception as problem:
                error = str(problem)
        if error:
            self.status_label.ForeColor = _color(preview.ALERT)
            self.status_label.Text = error
            self.summary_label.Text = ""
            _show_commands(self.preview_box, [("poly", [(0, 0), (width, 0), (width, height), (0, height)], preview.PAPER, None, 0),
                                              ("text", width / 2.0, height / 2.0, "Fix the highlighted input to see the preview.", preview.MUTED, 14, "c")])
            return
        self.status_label.ForeColor = _color(MUTED)
        self.status_label.Text = "The preview shows the geometry that will be generated."
        if building is None:
            self.summary_label.Text = ""
            return
        _show_commands(self.preview_box, preview.building_view(self._current_view, building, inputs, width, height))
        self.summary_label.Text = _summary(building, inputs)

    def _refresh_sections(self):
        if self._building or not self.ready:
            return
        for group in ("lat", "roof"):
            box = self.section_boxes[group]
            if not box.Visible:
                continue
            width, height = box.Width, box.Height
            blank = [("poly", [(0, 0), (width, 0), (width, height), (0, height)], preview.PAPER, None, 0)]
            dims = self._dims(self._value(group + "_profile"))
            if dims is None:
                _show_commands(box, blank + [("text", width / 2.0, height / 2.0, "no section data", preview.MUTED, 12, "c")])
                continue
            try:
                options = self._brace_options(group, require_profile=False)
                layouts = brace_sections.layouts_for_pair(dims, options)
                if layouts[0].is_composite:
                    caption = "A and B in the bracing plane"
                else:
                    caption = "A outer layer / B inner layer"
                _show_commands(box, preview.section_view(layouts, options, width, height, caption))
            except ValueError as error:
                _show_commands(box, blank + [("text", width / 2.0, height / 2.0, str(error)[:40], preview.ALERT, 11, "c")])

    # --- validation / BuildingInputs ---

    @staticmethod
    def _parse_float(text, field_label):
        text = (text or "").strip().replace(",", ".")
        if not text:
            raise ValueError(u"'{}' is required.".format(field_label))
        try:
            return float(text)
        except ValueError:
            raise ValueError(u"'{}' must be a valid number. Value received: '{}'".format(field_label, text))

    @staticmethod
    def _parse_int(text, field_label):
        text = (text or "").strip()
        if not text:
            raise ValueError(u"'{}' is required.".format(field_label))
        try:
            return int(text)
        except ValueError:
            raise ValueError(u"'{}' must be a whole number. Value received: '{}'".format(field_label, text))

    def _brace_options(self, group, require_profile=True):
        plate = self._parse_float(self._value(group + "_plate"), "Gusset plate S") / 1000.0
        arrangement = _lookup(ARRANGEMENTS, self._value(group + "_arrangement"))
        tie_text = self._value(group + "_tie")
        tie = self._parse_float(tie_text, "Tie plate S2") / 1000.0 if arrangement == models.BraceArrangement.DOUBLE_L_X else 0.0
        profile = self._value(group + "_profile")
        if require_profile and not profile:
            raise ValueError(u"Select a bracing profile.")
        return models.BraceOptions(
            profile=profile,
            arrangement=arrangement,
            web=_lookup(WEBS, self._value(group + "_web")),
            flange=_lookup(FLANGES, self._value(group + "_flange")),
            x_variant=_lookup(VARIANTS, self._value(group + "_variant")),
            continuous=_lookup(CONTINUOUS, self._value(group + "_continuous")),
            plate_thickness=plate,
            tie_plate_thickness=tie,
        )

    def _build_inputs(self):
        roof_type = models.RoofType[_lookup(ROOF_TYPES, self._value("roof_type"))]

        column_profile = self._value("column_profile")
        beam_profile = self._value("beam_profile")
        girt_profile = self._value("girt_profile")
        roof_strut_profile = self._value("roof_strut_profile")
        if not all([column_profile, beam_profile, girt_profile, roof_strut_profile]):
            raise ValueError(u"Select a profile for the column, main beam, girt and roof strut.")

        eave_height = self._parse_float(self._value("eave_height"), "Eave height")
        building_width = self._parse_float(self._value("width"), "Width")
        bay_spacing = self._parse_float(self._value("bay_spacing"), "Bay spacing")
        bay_count = self._parse_int(self._value("bay_count"), "Number of bays")
        roof_angle = 0.0 if roof_type == models.RoofType.FLAT else self._parse_float(self._value("roof_angle"), "Roof angle")
        girt_bay_count = self._parse_int(self._value("girt_bay_count"), "Girt divisions")
        roof_strut_bay_count = self._parse_int(self._value("roof_strut_bay_count"), "Roof strut divisions")

        base_offset_text = (self._value("base_offset") or "").strip()
        base_offset = self._parse_float(base_offset_text, "Base offset") if base_offset_text else 0.0

        low_side = None
        low_column_height = None
        if roof_type == models.RoofType.MONO_PITCH:
            low_side = _lookup(LOW_SIDES, self._value("low_side"))
            low_height_text = (self._value("low_column_height") or "").strip()
            if low_height_text:
                low_column_height = self._parse_float(low_height_text, "Low-side height")

        if eave_height <= 0 or building_width <= 0 or bay_spacing <= 0:
            raise ValueError(u"Eave height, width and bay spacing must be greater than 0.")
        if bay_count < 1:
            raise ValueError(u"'Number of bays' must be at least 1.")
        if girt_bay_count < 1 or roof_strut_bay_count < 1:
            raise ValueError(u"The number of divisions must be at least 1.")

        lateral_mode = models.LateralBracingMode[_lookup(LATERAL_MODES, self._value("lat_mode"))]
        roof_mode = models.RoofBracingMode[_lookup(ROOF_MODES, self._value("roof_mode"))]
        pattern = models.BracingPattern[_lookup(PATTERNS, self._value("lat_pattern"))]
        lateral_brace = self._brace_options("lat") if lateral_mode != models.LateralBracingMode.NONE else models.BraceOptions()
        roof_brace = self._brace_options("roof") if roof_mode != models.RoofBracingMode.NONE else models.BraceOptions()

        purlin_kwargs = {}
        purlin_choice = self._value("roof_purlin_profile")
        if purlin_choice and purlin_choice != NO_PURLINS_LABEL:
            max_spacing = self._parse_float(self._value("roof_purlin_max_spacing"), "Maximum purlin spacing")
            edge_offset_mm = self._parse_float(self._value("roof_purlin_edge_offset"), "Offset from the column face")
            if max_spacing <= 0:
                raise ValueError(u"'Maximum purlin spacing' must be greater than 0.")
            if edge_offset_mm < 0:
                raise ValueError(u"'Offset from the column face' cannot be negative.")
            purlin_kwargs = dict(
                roof_purlin_profile=purlin_choice,
                roof_purlin_web=_lookup(PURLIN_WEBS, self._value("roof_purlin_web")),
                roof_purlin_max_spacing=max_spacing,
                roof_purlin_edge_offset=edge_offset_mm / 1000.0,
            )
            if roof_type == models.RoofType.GABLE:
                ridge_offset_mm = self._parse_float(self._value("roof_purlin_ridge_offset"), "Offset from the ridge")
                if ridge_offset_mm < 0:
                    raise ValueError(u"'Offset from the ridge' cannot be negative.")
                purlin_kwargs["roof_purlin_ridge_offset"] = ridge_offset_mm / 1000.0

        return models.BuildingInputs(
            eave_height=eave_height,
            width=building_width,
            bay_spacing=bay_spacing,
            bay_count=bay_count,
            grid_corner=_lookup(GRID_CORNERS, self._value("grid_corner")),
            roof_angle=roof_angle,
            roof_type=roof_type,
            column_profile=column_profile,
            beam_profile=beam_profile,
            girt_profile=girt_profile,
            girt_bay_count=girt_bay_count,
            roof_strut_profile=roof_strut_profile,
            roof_strut_bay_count=roof_strut_bay_count,
            low_side=low_side,
            low_column_height=low_column_height,
            base_offset=base_offset,
            lateral_bracing_mode=lateral_mode,
            lateral_bracing_pattern=pattern,
            lateral_brace=lateral_brace,
            roof_bracing_mode=roof_mode,
            roof_brace=roof_brace,
            **purlin_kwargs
        )


# ---------------------------------------------------------------------------------------
# helpers shared by the window
# ---------------------------------------------------------------------------------------

def _middle_left():
    from System.Drawing import ContentAlignment
    return ContentAlignment.MiddleLeft


def _field_table(label_width=LABEL_WIDTH):
    """Two-column table (label | control) that grows row by row and collapses hidden rows."""
    table = TableLayoutPanel()
    table.Dock = DockStyle.Top
    table.AutoSize = True
    table.AutoSizeMode = AutoSizeMode.GrowAndShrink
    table.ColumnCount = 2
    table.RowCount = 0
    table.ColumnStyles.Add(ColumnStyle(SizeType.Absolute, float(label_width)))
    table.ColumnStyles.Add(ColumnStyle(SizeType.Percent, 100.0))
    table.Padding = Padding(8, 0, 8, 8)
    return table


def _next_row(table):
    row = table.RowCount
    table.RowCount = row + 1
    table.RowStyles.Add(RowStyle(SizeType.AutoSize))
    return row


def _summary(building, inputs):
    counts = {}
    for e in building.elements:
        group = "bracing" if e.kind.startswith("brace") else e.kind
        counts[group] = counts.get(group, 0) + 1
    names = [("column", "columns"), ("beam", "beams"), ("girt", "girts"), ("roof_strut", "roof struts"),
             ("bracing", "bracing pieces"), ("roof_purlin", "purlins")]
    parts = ["{} {}".format(counts[key], label) for key, label in names if key in counts]
    return "{:.1f} m x {:.1f} m  -  {} elements:  {}".format(
        building.width, building.total_length, len(building.elements), ", ".join(parts))


def show_building_form(doc, profile_info=None, preview_geometry=None):
    """Shows the window and returns a validated models.BuildingInputs,
    or None if the user cancelled (or if the document has no profiles loaded)."""
    form = BuildingForm(doc, profile_info, preview_geometry)
    if not form.ready:
        return None
    form.ShowDialog()
    return form.result
