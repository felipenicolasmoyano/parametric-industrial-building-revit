# -*- coding: utf-8 -*-
# Pure geometry of the primary-bracing sections. No Revit imports: this file only turns
# "diagonal + section options" into a list of members (start, end, cross-section rotation).
#
# Frame of a bracing cell (all vectors in building coordinates, x transversal / y longitudinal / z up):
#   a = unit direction of the diagonal
#   q = unit out-of-plane normal, pointing OUTSIDE the building
#         (lateral faces: -X on the left face, +X on the right face; roof: up, normal to the roof plane)
#   p = unit in-plane direction perpendicular to the diagonal, chosen so that p points "up"
#         (lateral: p.Z >= 0; roof: p points up the slope, +X on a flat roof)
#
# Section layout, in the (p, q) frame of the cell. b = leg of the L, S = gusset plate thickness
# (plate lying in the bracing plane, q = 0), S2 = tie plate thickness (plate perpendicular to the
# bracing plane, p = 0). The "centre" of an L is the centre of its enveloping square. Angles are
# always placed back to back against the plate they embrace:
#   SINGLE L      one L per diagonal. The two diagonals of a cell live in two layers (A at +q, B at -q) and
#                 embrace the plate between them: heel toward the plate, flange (the leg perpendicular to
#                 the plate) at the upper or lower edge of the bar, B being the mirror image of A
#   DOUBLE_L_T    L1 centre (0, +(S/2 + b/2)), L2 centre (0, -(S/2 + b/2)); the legs lying in the plane
#                 touch the plate with their backs; the flanges go outward at the +p or -p end of the stem
#   DOUBLE_L_X    L1 centre (+(S2/2 + b/2), +(S/2 + b/2)), L2 point-symmetric; the heels face each other
#                 across the crossing of the two plates (variant B mirrors p)
#
# Composite (double L) diagonals are centred on the plane of the column / rafter axis, both diagonals in
# the same plane (layer 0). As the modeller does with the Split tool, at an X crossing one diagonal stays
# continuous and the other one is split at the crossing point. K diagonals converge to one node: they are
# not split (their sections overlap near the apex).
# Single-section diagonals that cross (X) or converge (K) sit in two layers displaced along q so that a
# plate of thickness S fits between them.
#
# Cross-Section Rotation (Revit): the section frame of a member with direction a is
#   X_loc = unit(a x Z) ("right of travel"),  up_loc = X_loc x a.
# At rotation 0 an L has its heel at (-X_loc, -up_loc) with the legs toward +X_loc and +up_loc
# (calibrated on the real "M_L Equal Angles" family); a W / rectangular profile has its depth along
# up_loc. A positive rotation turns X_loc toward up_loc.

import math
from dataclasses import dataclass

import models

SQRT_HALF = math.sqrt(0.5)
EPS = 1e-9


# ---------- small vector helpers (tuples of 3 floats) ----------

def v_add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def v_sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def v_mul(a, k): return (a[0] * k, a[1] * k, a[2] * k)
def v_dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def v_cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def v_len(a): return math.sqrt(v_dot(a, a))
def v_unit(a):
    n = v_len(a)
    if n < EPS:
        raise ValueError("Zero-length vector.")
    return (a[0] / n, a[1] / n, a[2] / n)


# ---------- cell frame ----------

def plane_frame(a, q, up_ref):
    """Returns (p, q) for a diagonal with unit direction a, outward normal q (unit, perpendicular to a)
    and in-plane 'up' reference up_ref. p does not depend on the orientation of a."""
    p = v_unit(v_cross(q, a))
    d = v_dot(p, up_ref)
    if abs(d) < 1e-7:                       # p perpendicular to the reference: tie-break by +Y, then +X
        d = p[1] if abs(p[1]) > 1e-7 else p[0]
    if d < 0:
        p = v_mul(p, -1.0)
    return p, q


def revit_member_frame(a):
    """(X_loc, up_loc) of a Revit framing member with direction a, at Cross-Section Rotation 0."""
    x_loc = v_unit(v_cross(a, (0.0, 0.0, 1.0)))
    up_loc = v_cross(x_loc, a)
    return x_loc, up_loc


def _wrap(angle_deg, period, lowest):
    """angle wrapped into [lowest, lowest + period)."""
    return (angle_deg - lowest) % period + lowest


def rotation_for_l(a, opening):
    """Cross-Section Rotation [deg] that points the opening of an L (the direction from the heel toward
    the centre of the legs) along the unit vector `opening`."""
    x_loc, up_loc = revit_member_frame(a)
    return _wrap(math.degrees(math.atan2(v_dot(opening, up_loc), v_dot(opening, x_loc))) - 45.0, 360.0, -180.0)


def rotation_for_depth(a, depth_dir):
    """Cross-Section Rotation [deg] that puts the depth of a W / rectangular section along depth_dir
    (the section is symmetric, so the result is wrapped into (-90, 90])."""
    x_loc, up_loc = revit_member_frame(a)
    angle = math.degrees(math.atan2(v_dot(depth_dir, up_loc), v_dot(depth_dir, x_loc))) - 90.0
    angle = _wrap(angle, 180.0, -90.0)
    return 90.0 if angle == -90.0 else angle


# ---------- section layout ----------

@dataclass
class SectionMember:
    cp: float            # centre of the enveloping rectangle, in-plane (along p)
    cq: float            # centre, out of plane (along q)
    orient: tuple        # L: unit opening (op, oq) in the (p, q) frame; RECT: unit depth direction; ROUND: None
    suffix: str          # '' for a single section, '1' / '2' for the pieces of a composite


@dataclass
class SectionLayout:
    kind: str            # models.PROFILE_KIND_*
    members: list
    w_p: float           # total in-plane extent of the section
    w_q: float           # total out-of-plane extent of the section
    dims: object         # models.ProfileDimensions of the profile

    @property
    def is_composite(self):
        return len(self.members) > 1


def _equal_leg(dims):
    if dims.kind != models.PROFILE_KIND_L:
        raise ValueError("The double-L arrangements need an equal-angle profile "
                         "('{}' family).".format(models.BRACE_L_FAMILY_NAME))
    if abs(dims.width - dims.height) > 1e-3:
        raise ValueError("Only equal-leg angles are supported (Width {:.1f} mm vs Height {:.1f} mm)."
                         .format(dims.width * 1000, dims.height * 1000))
    return dims.width


def _opening_from_heel(hp, hq):
    """Opening direction (unit, in the (p, q) frame) of an L whose heel sits in quadrant (hp, hq)."""
    return (-hp * SQRT_HALF, -hq * SQRT_HALF)


def layout_section(dims, options, side=1):
    """Members of the section described by `options` for a profile with the given dimensions.
    `side` (+1 / -1) is the layer the diagonal lives in (A at +q, B at -q); it only matters for a single L,
    whose heel always points toward the plate."""
    arr = options.arrangement
    S, S2 = options.plate_thickness, options.tie_plate_thickness

    if arr == models.BraceArrangement.SINGLE:
        if dims.kind == models.PROFILE_KIND_L:
            b = _equal_leg(dims)
            hp = 1 if options.flange == models.FlangeSide.UP else -1
            hq = -side
            member = SectionMember(0.0, 0.0, _opening_from_heel(hp, hq), "")
            return SectionLayout(dims.kind, [member], b, b, dims)
        if dims.kind == models.PROFILE_KIND_ROUND:
            d = dims.height
            return SectionLayout(dims.kind, [SectionMember(0.0, 0.0, None, "")], d, d, dims)
        # rectangular envelope (W, tube...): depth along p (web in plane) or along q
        if options.web == models.WebOrientation.IN_PLANE:
            return SectionLayout(dims.kind, [SectionMember(0.0, 0.0, (1.0, 0.0), "")], dims.height, dims.width, dims)
        return SectionLayout(dims.kind, [SectionMember(0.0, 0.0, (0.0, 1.0), "")], dims.width, dims.height, dims)

    b = _equal_leg(dims)
    if arr == models.BraceArrangement.DOUBLE_L_T:
        fs = 1 if options.flange == models.FlangeSide.UP else -1
        c = S / 2 + b / 2
        members = [SectionMember(0.0, c, _opening_from_heel(fs, -1), "1"),
                   SectionMember(0.0, -c, _opening_from_heel(fs, 1), "2")]
        return SectionLayout(dims.kind, members, b, 2 * b + S, dims)

    # DOUBLE_L_X
    c_q, c_p = S / 2 + b / 2, S2 / 2 + b / 2
    sp = 1 if options.x_variant == models.XVariant.A else -1
    members = [SectionMember(sp * c_p, c_q, _opening_from_heel(-sp, -1), "1"),
               SectionMember(-sp * c_p, -c_q, _opening_from_heel(sp, 1), "2")]
    return SectionLayout(dims.kind, members, 2 * b + S2, 2 * b + S, dims)


def layouts_for_pair(dims, options):
    """(layout of diagonal A, layout of diagonal B) of a bracing cell."""
    return layout_section(dims, options, 1), layout_section(dims, options, -1)


def layer_offsets(layout, options):
    """Out-of-plane displacement (along q) of the diagonals (A, B) of a cell. Composite sections stay in
    the plane of the axis; single sections go to two layers with a plate of thickness S between them."""
    if layout.is_composite:
        return 0.0, 0.0
    delta = layout.w_q / 2 + options.plate_thickness / 2
    return delta, -delta


# ---------- section outlines (for the expected bounding box) ----------

def _outline(dims):
    """Section outline at rotation 0, as (u, v) points relative to the centre of the enveloping
    rectangle (u along X_loc, v along up_loc)."""
    if dims.kind == models.PROFILE_KIND_L:
        b = dims.width
        t = dims.thickness if dims.thickness > 0 else b / 10.0
        h = b / 2
        return [(-h, -h), (h, -h), (h, -h + t), (-h + t, -h + t), (-h + t, h), (-h, h)]
    if dims.kind == models.PROFILE_KIND_ROUND:
        return None
    return [(-dims.width / 2, -dims.height / 2), (dims.width / 2, -dims.height / 2),
            (dims.width / 2, dims.height / 2), (-dims.width / 2, dims.height / 2)]


def section_vertices(dims, origin, a, rotation_deg):
    """3D vertices of the section outline placed on the reference-line point `origin` for a member
    with direction a and the given Cross-Section Rotation. None for round sections."""
    outline = _outline(dims)
    if outline is None:
        return None
    x_loc, up_loc = revit_member_frame(a)
    phi = math.radians(rotation_deg)
    e1 = v_add(v_mul(x_loc, math.cos(phi)), v_mul(up_loc, math.sin(phi)))
    e2 = v_add(v_mul(x_loc, -math.sin(phi)), v_mul(up_loc, math.cos(phi)))
    return [v_add(origin, v_add(v_mul(e1, u), v_mul(e2, v))) for u, v in outline]


def _polygon_centroid(poly):
    """Area centroid of a simple polygon given as (u, v) points."""
    area = cu = cv = 0.0
    for i in range(len(poly)):
        u0, v0 = poly[i]
        u1, v1 = poly[(i + 1) % len(poly)]
        cross = u0 * v1 - u1 * v0
        area += cross
        cu += (u0 + u1) * cross
        cv += (v0 + v1) * cross
    return cu / (3 * area), cv / (3 * area)


def expected_geometry(dims, start, end, a, rotation_deg):
    """What Revit should report for the member's solid, assuming prismatic ends (no cutbacks):
    (bounding-box centre, bounding-box size, centroid). start / end are the points of the reference
    line (centre of the enveloping rectangle)."""
    first = section_vertices(dims, start, a, rotation_deg)
    if first is None:                                   # round: symmetric, but the box depends on the axis
        mid = tuple((s + e) / 2 for s, e in zip(start, end))
        d = dims.height
        size = tuple(abs(e - s) + d * math.sqrt(max(0.0, 1.0 - a[i] ** 2)) for i, (s, e) in enumerate(zip(start, end)))
        return mid, size, mid
    pts = first + section_vertices(dims, end, a, rotation_deg)
    lo = tuple(min(pt[i] for pt in pts) for i in range(3))
    hi = tuple(max(pt[i] for pt in pts) for i in range(3))
    center = tuple((l + h) / 2 for l, h in zip(lo, hi))
    size = tuple(h - l for l, h in zip(lo, hi))
    cu, cv = _polygon_centroid(_outline(dims))
    x_loc, up_loc = revit_member_frame(a)
    phi = math.radians(rotation_deg)
    e1 = v_add(v_mul(x_loc, math.cos(phi)), v_mul(up_loc, math.sin(phi)))
    e2 = v_add(v_mul(x_loc, -math.sin(phi)), v_mul(up_loc, math.cos(phi)))
    shift = v_add(v_mul(e1, cu), v_mul(e2, cv))
    mid = tuple((s + e) / 2 for s, e in zip(start, end))
    return center, size, v_add(mid, shift)


def expected_bbox_center(dims, start, end, a, rotation_deg):
    return expected_geometry(dims, start, end, a, rotation_deg)[0]


# ---------- members of one diagonal ----------

@dataclass
class DiagonalMember:
    start: tuple
    end: tuple
    rotation: float      # Cross-Section Rotation [deg]
    center: tuple        # expected centre of the Revit bounding box
    suffix: str
    bbox_size: tuple = None   # expected size of that bounding box
    centroid: tuple = None    # expected centroid of the solid


def diagonal_members(layout, start, end, q, up_ref, layer, split_at=None):
    """Members (one per piece of the section) that realise the diagonal start -> end, whose cell has
    outward normal q and in-plane up reference up_ref, displaced `layer` along q. With `split_at` (a point
    of the diagonal) every piece is cut in two there; the halves get the suffix 'a' (start side) and 'b'."""
    a = v_unit(v_sub(end, start))
    p, q = plane_frame(a, q, up_ref)
    members = []
    for m in layout.members:
        offset = v_add(v_mul(p, m.cp), v_mul(q, m.cq + layer))
        if layout.kind == models.PROFILE_KIND_L:
            opening = v_add(v_mul(p, m.orient[0]), v_mul(q, m.orient[1]))
            rotation = rotation_for_l(a, opening)
        elif layout.kind == models.PROFILE_KIND_ROUND:
            rotation = 0.0
        else:
            depth = v_add(v_mul(p, m.orient[0]), v_mul(q, m.orient[1]))
            rotation = rotation_for_depth(a, depth)
        if split_at is None:
            segments = [(start, end, "")]
        else:
            segments = [(start, split_at, "a"), (split_at, end, "b")]
        for seg_start, seg_end, half in segments:
            s, e = v_add(seg_start, offset), v_add(seg_end, offset)
            center, size, centroid = expected_geometry(layout.dims, s, e, a, rotation)
            members.append(DiagonalMember(s, e, rotation, center, m.suffix + half, size, centroid))
    return members


# ---------- cross-section polygons in the (p, q) frame (used by the tests and the form preview) ----------

def section_polygons(layout, layer=0.0):
    """Outline(s) of the section in the (p, q) frame of the cell, one polygon per member, as lists of
    (p, q) points. Round sections return a 24-gon. Shown by the preview and checked by the tests."""
    polygons = []
    for m in layout.members:
        if layout.kind == models.PROFILE_KIND_L:
            b, t = layout.dims.width, layout.dims.thickness if layout.dims.thickness > 0 else layout.dims.width / 10.0
            h = b / 2
            base = [(-h, -h), (h, -h), (h, -h + t), (-h + t, -h + t), (-h + t, h), (-h, h)]   # heel at (-,-): legs +p, +q
            # opening o = (op, oq): heel at (-sign(op) .., ...) -> reflect the base shape accordingly
            sp = 1 if m.orient[0] > 0 else -1
            sq = 1 if m.orient[1] > 0 else -1
            pts = [(sp * u, sq * v) for u, v in base]
        elif layout.kind == models.PROFILE_KIND_ROUND:
            r = layout.dims.height / 2
            pts = [(r * math.cos(2 * math.pi * k / 24), r * math.sin(2 * math.pi * k / 24)) for k in range(24)]
        else:
            dp, dq = (layout.dims.height, layout.dims.width) if m.orient[0] > 0.5 else (layout.dims.width, layout.dims.height)
            pts = [(-dp / 2, -dq / 2), (dp / 2, -dq / 2), (dp / 2, dq / 2), (-dp / 2, dq / 2)]
        polygons.append([(m.cp + u, m.cq + layer + v) for u, v in pts])
    return polygons
