# -*- coding: utf-8 -*-
# Drawing commands for the live preview of the parametric building window.
# Pure Python (no .NET, no Revit): every function returns a list of backend-neutral commands
# that building_form.py paints with GDI+ and that the tests paint with PIL.
#
# Command formats (colors are (r, g, b) tuples, coordinates are pixels, y grows downward):
#   ("line",   x1, y1, x2, y2, color, width)
#   ("poly",   [(x, y), ...], fill_or_None, outline_or_None, width)
#   ("circle", cx, cy, radius, fill_or_None, outline_or_None, width)
#   ("text",   x, y, string, color, size_px, align)        align: "l" | "c" | "r"; y is the text's middle
#
# The 3D / frame / face / roof views draw the geometry the generator actually produced
# (BuildingGeometry), so the preview can never disagree with what will be created.

import math

import models
import brace_sections as bs

# Palette (slate neutrals + one accent per element family)
INK = (30, 41, 59)
MUTED = (100, 116, 139)
FAINT = (203, 213, 225)
PAPER = (255, 255, 255)
GROUND = (148, 163, 184)
ALERT = (185, 28, 28)

KIND_STYLE = {      # kind -> (label, color, line width)
    "column":          ("Columns", (30, 41, 59), 3.0),
    "beam":             ("Main beams", (37, 99, 235), 3.0),
    "girt":             ("Girts", (148, 163, 184), 1.6),
    "roof_strut":       ("Roof struts", (20, 184, 166), 1.6),
    "brace_lateral_x":  ("Lateral bracing", (234, 88, 12), 1.8),
    "brace_lateral_k":  ("Lateral bracing", (234, 88, 12), 1.8),
    "brace_roof_x":     ("Roof bracing", (220, 38, 38), 1.8),
    "roof_purlin":      ("Purlins", (22, 163, 74), 1.4),
}
DRAW_ORDER = ["girt", "roof_strut", "roof_purlin", "brace_lateral_x", "brace_lateral_k", "brace_roof_x", "beam", "column"]

VIEWS = ("3D", "Frame", "Left face", "Right face", "Roof plan")


class _Fit:
    """Uniform scale + centring of 2D model points (u right, v up) into a pixel box."""
    def __init__(self, points, width, height, margin=34, bottom_extra=0):
        us = [p[0] for p in points]
        vs = [p[1] for p in points]
        self.u0, self.v0 = min(us), min(vs)
        du = max(max(us) - self.u0, 1e-6)
        dv = max(max(vs) - self.v0, 1e-6)
        avail_w = max(10.0, width - 2 * margin)
        avail_h = max(10.0, height - 2 * margin - bottom_extra)
        self.scale = min(avail_w / du, avail_h / dv)
        self.off_x = (width - du * self.scale) / 2
        self.off_y = margin + (avail_h - dv * self.scale) / 2
        self.height_total = dv * self.scale
        self.height = height
        self.bottom_extra = bottom_extra

    def __call__(self, u, v):
        x = self.off_x + (u - self.u0) * self.scale
        y = self.off_y + (self.v0 + (self.height_total / self.scale) - v) * self.scale
        return x, y


def _iso(point):
    x, y, z = point
    return (x - y) * math.cos(math.radians(30)), z + (x + y) * math.sin(math.radians(30)) * 0.55


def _sorted_elements(elements):
    order = {kind: i for i, kind in enumerate(DRAW_ORDER)}
    return sorted(elements, key=lambda e: order.get(e.kind, -1))


def _legend(commands, kinds_present, width, height):
    x, y = 14, height - 14
    entries = []
    for kind in DRAW_ORDER:
        if kind in kinds_present:
            label, color, _ = KIND_STYLE[kind]
            if (label, color) not in [(l, c) for l, c in entries]:
                entries.append((label, color))
    for label, color in reversed(entries):
        commands.append(("line", x, y, x + 22, y, color, 3.0))
        commands.append(("text", x + 30, y, label, MUTED, 12, "l"))
        y -= 18


def _draw_segments(commands, elements, project, fit, skip=None):
    for e in _sorted_elements(elements):
        if skip is not None and skip(e):
            continue
        label, color, width = KIND_STYLE.get(e.kind, ("", MUTED, 1.2))
        a = project(e.start)
        b = project(e.end)
        x1, y1 = fit(*a)
        x2, y2 = fit(*b)
        commands.append(("line", x1, y1, x2, y2, color, width))


def _dimension_h(commands, x1, x2, y, text):
    commands.append(("line", x1, y, x2, y, MUTED, 1.0))
    for x in (x1, x2):
        commands.append(("line", x, y - 5, x, y + 5, MUTED, 1.0))
    commands.append(("text", (x1 + x2) / 2, y + 12, text, MUTED, 12, "c"))


def _dimension_v(commands, x, y1, y2, text):
    commands.append(("line", x, y1, x, y2, MUTED, 1.0))
    for y in (y1, y2):
        commands.append(("line", x - 5, y, x + 5, y, MUTED, 1.0))
    commands.append(("text", x - 8, (y1 + y2) / 2, text, MUTED, 12, "r"))


GRID_COLOR = (167, 139, 250)
GRID_TEXT = (109, 40, 217)


def _grid_bubble(commands, x, y, name):
    commands.append(("circle", x, y, 9.5, PAPER, GRID_COLOR, 1.3))
    commands.append(("text", x, y, name, GRID_TEXT, 11, "c"))


def _draw_grids_plan(commands, grids, fit, view_bottom):
    """Grid lines in plan: letters bubbled on the left end of the transversal lines, numbers on the top end
    of the longitudinal ones. `view_bottom` keeps bubbles inside the picture."""
    for g in grids:
        x1, y1 = fit(*g.start)
        x2, y2 = fit(*g.end)
        commands.append(("line", x1, y1, x2, y2, GRID_COLOR, 0.8))
    for g in grids:
        if g.kind == "transversal":
            x, y = fit(*g.start)
            _grid_bubble(commands, x - 11, y, g.name)
        else:
            x, y = fit(*g.end)
            _grid_bubble(commands, x, y - 11, g.name)


def building_view(view, building, inputs, width, height):
    """Commands for one of VIEWS. `building` is the generator output for `inputs`."""
    commands = [("poly", [(0, 0), (width, 0), (width, height), (0, height)], PAPER, None, 0)]
    elements = building.elements
    kinds = {e.kind for e in elements}
    building_width = building.width
    half = building_width / 2.0

    if view == "3D":
        pts = [_iso(p) for e in elements for p in (e.start, e.end)]
        fit = _Fit(pts, width, height, bottom_extra=70)
        _draw_segments(commands, elements, _iso, fit)
        # ground outline
        corners = [(0, 0, 0), (building_width, 0, 0), (building_width, building.total_length, 0), (0, building.total_length, 0)]
        poly = [fit(*_iso(c)) for c in corners]
        commands.insert(1, ("poly", poly, (241, 245, 249), FAINT, 1.0))
    elif view == "Frame":
        first = [e for e in elements if abs(e.start[1]) < 1e-6 and abs(e.end[1]) < 1e-6
                 and e.kind in ("column", "beam")]
        pts = [(p[0], p[2]) for e in first for p in (e.start, e.end)]
        pts += [(-0.8, 0.0), (building_width + 0.8, 0.0)]
        fit = _Fit(pts, width, height, margin=46, bottom_extra=60)
        gx1, gy = fit(-0.8, 0.0)
        gx2, _ = fit(building_width + 0.8, 0.0)
        commands.append(("line", gx1, gy, gx2, gy, GROUND, 1.5))
        _draw_segments(commands, first, lambda p: (p[0], p[2]), fit)
        # members seen end-on (girts, roof struts, purlins, laterals): dots on the frame
        for e in elements:
            if e.kind in ("girt", "roof_strut", "roof_purlin") and abs(e.start[1] - min(
                    q.start[1] for q in elements if q.kind == e.kind and q.profile == e.profile)) < 1e-6:
                _, color, _ = KIND_STYLE[e.kind]
                x, y = fit(e.start[0], e.start[2])
                commands.append(("circle", x, y, 3.2, color, None, 0))
        top = max(p[1] for p in pts)
        x_l, y_g = fit(0.0, 0.0)
        x_r, _ = fit(building_width, 0.0)
        _dimension_h(commands, x_l, x_r, y_g + 24, "{:.2f} m".format(building_width))
        left_top = [e for e in first if e.kind == "column"]
        if left_top:
            z_left = max(e.end[2] for e in left_top if abs(e.end[0]) < 1e-6)
            xx, yy = fit(0.0, z_left)
            _dimension_v(commands, xx - 20, y_g, yy, "{:.2f} m".format(z_left))
        if inputs.roof_type != models.RoofType.FLAT:
            commands.append(("text", width - 14, 22, "roof angle {:.1f}°".format(math.degrees(building.slope_angle)), MUTED, 12, "r"))
        kinds = kinds & {"column", "beam", "girt", "roof_strut", "roof_purlin"}
    elif view in ("Left face", "Right face"):
        is_left = view == "Left face"
        x_face = 0.0 if is_left else building_width

        def on_face(e):
            return all(abs(p[0] - x_face) < max(0.4, building_width * 0.02) for p in (e.start, e.end))
        face = [e for e in elements if on_face(e) and e.kind in ("column", "girt", "brace_lateral_x", "brace_lateral_k")]
        pts = [(p[1], p[2]) for e in face for p in (e.start, e.end)] + [(0.0, 0.0), (building.total_length, 0.0)]
        fit = _Fit(pts, width, height, margin=46, bottom_extra=60)
        z_top = max(p[1] for p in pts)
        for g in building.grids:
            if g.kind == "transversal":     # frame lines seen end-on: vertical lines with the letter on top
                gx, gy0 = fit(g.start[1], 0.0)
                _, gy1 = fit(g.start[1], z_top)
                commands.append(("line", gx, gy0, gx, gy1 - 14, GRID_COLOR, 0.8))
                _grid_bubble(commands, gx, gy1 - 24, g.name)
        gx1, gy = fit(0.0, 0.0)
        gx2, _ = fit(building.total_length, 0.0)
        commands.append(("line", gx1 - 14, gy, gx2 + 14, gy, GROUND, 1.5))
        _draw_segments(commands, face, lambda p: (p[1], p[2]), fit)
        # roof edge: the eave line over the frames
        _dimension_h(commands, gx1, gx2, gy + 24, "{:.2f} m  ({} bays of {:.2f} m)".format(
            building.total_length, inputs.bay_count, inputs.bay_spacing))
        kinds = {e.kind for e in face}
    else:  # Roof plan
        roof = [e for e in elements if e.kind in ("beam", "roof_strut", "roof_purlin", "brace_roof_x", "column")]
        pts = [(p[0], p[1]) for e in roof for p in (e.start, e.end)]
        pts += [g.start for g in building.grids] + [g.end for g in building.grids]
        fit = _Fit(pts, width, height, margin=46, bottom_extra=60)
        _draw_grids_plan(commands, building.grids, fit, height)
        _draw_segments(commands, roof, lambda p: (p[0], p[1]), fit,
                       skip=lambda e: e.kind == "column")
        for e in roof:
            if e.kind == "column":
                x, y = fit(e.start[0], e.start[1])
                commands.append(("poly", [(x - 3, y - 3), (x + 3, y - 3), (x + 3, y + 3), (x - 3, y + 3)], INK, None, 0))
        x_l, y_b = fit(0.0, 0.0)
        x_r, _ = fit(building_width, 0.0)
        _dimension_h(commands, x_l, x_r, y_b + 24, "{:.2f} m".format(building_width))
        kinds = {e.kind for e in roof} - {"column"}

    _legend(commands, kinds, width, height)
    return commands


# ---------------------------------------------------------------------------------------
# Cross-section preview of one bracing group
# ---------------------------------------------------------------------------------------

def _arrow(commands, x1, y1, x2, y2, color):
    commands.append(("line", x1, y1, x2, y2, color, 1.4))
    ang = math.atan2(y2 - y1, x2 - x1)
    for s in (-1, 1):
        commands.append(("line", x2, y2, x2 - 7 * math.cos(ang + s * 0.45), y2 - 7 * math.sin(ang + s * 0.45), color, 1.4))


def section_view(layouts, options, width, height, caption=None):
    """Section of the diagonals of one bracing cell, seen along the diagonal. Screen right = q (outside),
    screen up = p (up). `layouts` = (layout of A, layout of B). Diagonal A (outer layer) in orange, B (inner
    layer) in slate; plates in grey. Composite sections sit in the plane of the axis (A and B overlap there)."""
    S, S2 = options.plate_thickness, options.tie_plate_thickness
    layout = layouts[0]
    layer_a, layer_b = bs.layer_offsets(layout, options)
    same_layer = abs(layer_a - layer_b) < 1e-12
    commands = [("poly", [(0, 0), (width, 0), (width, height), (0, height)], PAPER, None, 0)]

    groups = [("A", layer_a, (253, 186, 116), (194, 65, 12), layouts[0])]
    if not same_layer:
        groups.append(("B", layer_b, (148, 163, 184), (51, 65, 85), layouts[1]))

    all_pts = []
    polys = {}
    for name, layer, fill, edge, lay in groups:
        polys[name] = bs.section_polygons(lay, layer)
        for poly in polys[name]:
            all_pts += [(q, p) for p, q in poly]
    reach_p = layout.w_p / 2 + 0.5 * max(layout.w_p, 0.04)
    q_min = min(q for q, _ in all_pts)
    q_max = max(q for q, _ in all_pts)
    all_pts += [(q_min, -reach_p), (q_max, reach_p)]
    fit = _Fit(all_pts, width, height, margin=26, bottom_extra=34)

    def scr(p, q):
        return fit(q, p)

    def rect(p0, p1, q0, q1, fill, edge):
        pts = [scr(p0, q0), scr(p1, q0), scr(p1, q1), scr(p0, q1)]
        commands.append(("poly", pts, fill, edge, 1.0))

    plate_fill, plate_edge = (226, 232, 240), (148, 163, 184)
    # plate between the two layers (the gusset the crossing diagonals are bolted to)
    if not same_layer:
        rect(-reach_p, reach_p, -S / 2, S / 2, plate_fill, plate_edge)
    # plates embraced by the pieces of a composite section
    if layout.is_composite:
        for name, layer, fill, edge, lay in groups:
            rect(-layout.w_p / 2 - 0.02, layout.w_p / 2 + 0.02, layer - S / 2, layer + S / 2, plate_fill, plate_edge)
            if options.arrangement == models.BraceArrangement.DOUBLE_L_X:
                # tie plate: perpendicular to the bracing plane, between the q-legs of the two angles
                rect(-S2 / 2, S2 / 2, layer - layout.w_q / 2, layer + layout.w_q / 2, plate_fill, plate_edge)

    for name, layer, fill, edge, lay in groups:
        for poly in polys[name]:
            pts = [scr(p, q) for p, q in poly]
            commands.append(("poly", pts, fill, edge, 1.4))
        top_p = max(pp for poly in polys[name] for pp, _ in poly)
        x, y = scr(top_p, layer)
        commands.append(("text", x, y - 11, name, edge, 13, "c"))

    # axes
    ax, ay = 18, height - 36
    _arrow(commands, ax, ay, ax, ay - 34, MUTED)
    commands.append(("text", ax + 6, ay - 34, "up", MUTED, 11, "l"))
    _arrow(commands, ax, ay, ax + 34, ay, MUTED)
    commands.append(("text", ax + 36, ay - 8, "outside", MUTED, 11, "l"))
    text = caption or ""
    if text:
        commands.append(("text", width / 2, height - 12, text, MUTED, 11, "c"))
    return commands
