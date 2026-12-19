# -*- coding: utf-8 -*-
# Invariants of the whole generator: whatever roof type, bracing pattern and section the user picks, the
# model must be consistent (unique marks, right number of members, members where the geometry says,
# the rest of the structure untouched by the bracing). The expected numbers are derived from the
# geometry of the case, not copied from the generator's output.
import itertools
import math

import pytest

import building_generator as bg
import models

ROOF_TYPES = [models.RoofType.DOS_AGUAS, models.RoofType.UNA_AGUA, models.RoofType.PLANO]
PATTERNS = [models.BracingPattern.X, models.BracingPattern.K]
ARRANGEMENTS = [models.BraceArrangement.SINGLE, models.BraceArrangement.DOUBLE_L_T,
                models.BraceArrangement.DOUBLE_L_X]
BRACE_KINDS = ("brace_lateral_x", "brace_lateral_k", "brace_roof_x")

B, S = 0.075, 0.010          # L75 leg and plate thickness used by the bracing options below
N_BAYS = 4
SEPARATION = 5.0
WIDTH = 12.0
ROOF_CELLS = 4               # roof_strut_bay_count: cells across the roof width


def brace(arrangement):
    return models.BraceOptions(profile="L75", arrangement=arrangement, plate_thickness=S, tie_plate_thickness=S)


def build(make_inputs, catalog, roof_type, pattern=models.BracingPattern.X,
          arrangement=models.BraceArrangement.SINGLE, braced=True, **extra):
    values = dict(roof_type=roof_type, n_modulos=N_BAYS, separacion=SEPARATION, ancho=WIDTH,
                  roof_strut_bay_count=ROOF_CELLS)
    if roof_type == models.RoofType.UNA_AGUA:
        values.update(lado_bajo="izq", alto_secundario=4.5)
    if braced:
        values.update(lateral_bracing_mode=models.LateralBracingMode.EXTREMOS,
                      lateral_bracing_pattern=pattern, lateral_brace=brace(arrangement),
                      roof_bracing_mode=models.RoofBracingMode.EXTREMOS, roof_brace=brace(arrangement))
    values.update(extra)
    inputs = make_inputs(**values)
    return inputs, bg.generar_nave(inputs, catalog)


def by_kind(geometry, *kinds):
    return [e for e in geometry.elementos if e.tipo in kinds]


def members_per_cell(arrangement, is_k):
    """Members of the two diagonals of one cell: a composite section has two angles per diagonal, and in an
    X one of the diagonals is cut in two halves (K is never cut)."""
    if arrangement == models.BraceArrangement.SINGLE:
        return 2
    return 4 if is_k else 6


def girt_rows(geometry, side_code):
    heights = {round(e.punto_inicio[2], 6) for e in by_kind(geometry, "girt") if e.marca.startswith("GRT_" + side_code)}
    return len(heights) + 1            # rows of the lateral grid: base_offset -> girt 1 -> ... -> top girt


CASES = list(itertools.product(ROOF_TYPES, PATTERNS, ARRANGEMENTS))
CASE_IDS = ["{}-{}-{}".format(r.value, p.value, a.value) for r, p, a in CASES]


# ---------- consistency of the whole model ----------

@pytest.mark.parametrize("roof_type, pattern, arrangement", CASES, ids=CASE_IDS)
def test_marks_are_unique(make_inputs, catalog, roof_type, pattern, arrangement):
    _, geometry = build(make_inputs, catalog, roof_type, pattern, arrangement)
    marks = [e.marca for e in geometry.elementos]
    assert len(marks) == len(set(marks))


@pytest.mark.parametrize("roof_type, pattern, arrangement", CASES, ids=CASE_IDS)
def test_every_member_has_a_real_length_and_stays_inside_the_building_envelope(
        make_inputs, catalog, roof_type, pattern, arrangement):
    inputs, geometry = build(make_inputs, catalog, roof_type, pattern, arrangement)
    length = N_BAYS * SEPARATION
    margin = 0.15                                   # section offsets of the bracing (a few cm)
    for e in geometry.elementos:
        assert bg.bs.v_len(bg.bs.v_sub(e.punto_fin, e.punto_inicio)) > 0.05, e.marca
        for point in (e.punto_inicio, e.punto_fin):
            assert all(math.isfinite(c) for c in point), e.marca
            assert -margin <= point[0] <= WIDTH + margin, e.marca
            assert -margin <= point[1] <= length + margin, e.marca
            assert -margin <= point[2] <= geometry.alto + margin, e.marca


# ---------- the bracing does not touch the rest of the structure ----------

@pytest.mark.parametrize("roof_type", ROOF_TYPES)
def test_enabling_the_bracing_adds_members_and_changes_nothing_else(make_inputs, catalog, roof_type):
    _, plain = build(make_inputs, catalog, roof_type, braced=False)
    _, braced = build(make_inputs, catalog, roof_type)
    others = lambda g: [e for e in g.elementos if e.tipo not in BRACE_KINDS]
    assert others(plain) == others(braced)
    assert not by_kind(plain, *BRACE_KINDS)
    assert by_kind(braced, *BRACE_KINDS)
    assert plain.girt_heights == braced.girt_heights
    assert plain.alto == braced.alto and plain.ancho == braced.ancho


@pytest.mark.parametrize("roof_type", ROOF_TYPES)
def test_structure_counts(make_inputs, catalog, roof_type):
    inputs, geometry = build(make_inputs, catalog, roof_type, braced=False)
    frames = N_BAYS + 1
    assert len(by_kind(geometry, "columna")) == 2 * frames
    assert len(by_kind(geometry, "viga")) == (2 if roof_type == models.RoofType.DOS_AGUAS else 1) * frames
    assert len(by_kind(geometry, "roof_strut")) == (ROOF_CELLS - 1) * N_BAYS
    for side in ("L", "R"):
        rows_of_girts = girt_rows(geometry, side) - 1
        girts = [e for e in by_kind(geometry, "girt") if e.marca.startswith("GRT_" + side)]
        assert len(girts) == rows_of_girts * N_BAYS
    assert geometry.longitud_total == pytest.approx(N_BAYS * SEPARATION)


# ---------- lateral bracing ----------

@pytest.mark.parametrize("roof_type, pattern, arrangement", CASES, ids=CASE_IDS)
def test_lateral_bracing_has_one_cell_per_selected_bay_face_and_girt_row(
        make_inputs, catalog, roof_type, pattern, arrangement):
    _, geometry = build(make_inputs, catalog, roof_type, pattern, arrangement)
    is_k = pattern == models.BracingPattern.K
    kind = "brace_lateral_k" if is_k else "brace_lateral_x"
    selected_bays = 2                                    # EXTREMOS: first and last bay
    cells = selected_bays * (girt_rows(geometry, "L") - 1 + girt_rows(geometry, "R") - 1)
    members = by_kind(geometry, kind)
    assert len(members) == cells * members_per_cell(arrangement, is_k)
    assert not by_kind(geometry, "brace_lateral_k" if not is_k else "brace_lateral_x")


@pytest.mark.parametrize("roof_type", ROOF_TYPES)
def test_lateral_rows_follow_the_height_of_each_face(make_inputs, catalog, roof_type):
    """Each face is braced in as many rows as it has girt levels: a mono-pitch building has a lower face
    and so a different row count on each side."""
    _, geometry = build(make_inputs, catalog, roof_type)
    for side in ("L", "R"):
        rows = girt_rows(geometry, side)
        marks = [e.marca for e in by_kind(geometry, "brace_lateral_x") if e.marca.startswith("BLX_" + side)]
        row_numbers = {int(m.split("_")[3]) for m in marks}
        assert row_numbers == set(range(1, rows))


def test_single_l_diagonals_sit_in_two_layers_on_each_side_of_the_plate(make_inputs, catalog):
    _, geometry = build(make_inputs, catalog, models.RoofType.PLANO)
    delta = B / 2 + S / 2
    for member in by_kind(geometry, "brace_lateral_x"):
        diagonal = member.marca.split("_")[4]            # "A" or "B"
        left_face = member.marca.startswith("BLX_L")
        outside = -1.0 if left_face else 1.0
        face_x = 0.0 if left_face else WIDTH
        expected = face_x + outside * delta * (1 if diagonal == "A" else -1)
        assert member.punto_inicio[0] == pytest.approx(expected)
        assert member.punto_fin[0] == pytest.approx(expected)


@pytest.mark.parametrize("arrangement", [models.BraceArrangement.DOUBLE_L_T, models.BraceArrangement.DOUBLE_L_X])
def test_double_l_members_straddle_the_plane_of_the_axis_symmetrically(make_inputs, catalog, arrangement):
    _, geometry = build(make_inputs, catalog, models.RoofType.PLANO, arrangement=arrangement)
    c = B / 2 + S / 2
    for face, face_x in (("L", 0.0), ("R", WIDTH)):
        xs = {round(m.punto_inicio[0] - face_x, 9) for m in by_kind(geometry, "brace_lateral_x")
              if m.marca.startswith("BLX_" + face)}
        assert xs == {round(-c, 9), round(c, 9)}         # one angle on each side of the plate


def test_lateral_x_diagonals_cross_inside_each_cell(make_inputs, catalog):
    _, geometry = build(make_inputs, catalog, models.RoofType.PLANO, alto=4.0, girt_bay_count=1)   # one row: full height
    top = 4.0 - 0.400 / 2
    a = next(e for e in geometry.elementos if e.marca == "BLX_L_01_01_A")
    b = next(e for e in geometry.elementos if e.marca == "BLX_L_01_01_B")
    # single section: the diagonals only differ by their layer, in x; along y and z they are the cell diagonals
    assert (a.punto_inicio[1], a.punto_inicio[2]) == pytest.approx((0.0, 0.0), abs=0.1)   # A starts low, at bay start
    assert (a.punto_fin[1], a.punto_fin[2]) == pytest.approx((SEPARATION, top), abs=0.1)
    assert (b.punto_inicio[1], b.punto_inicio[2]) == pytest.approx((0.0, top), abs=0.1)   # B starts high
    assert (b.punto_fin[1], b.punto_fin[2]) == pytest.approx((SEPARATION, 0.0), abs=0.1)


def test_k_diagonals_converge_to_the_middle_of_the_cell_top_edge(make_inputs, catalog):
    _, geometry = build(make_inputs, catalog, models.RoofType.PLANO, alto=4.0, girt_bay_count=1,
                        pattern=models.BracingPattern.K)
    a = next(e for e in geometry.elementos if e.marca == "BLK_L_01_01_A")
    b = next(e for e in geometry.elementos if e.marca == "BLK_L_01_01_B")
    top = 4.0 - 0.400 / 2
    for e in (a, b):
        assert e.punto_fin[1] == pytest.approx(SEPARATION / 2, abs=0.1)
        assert e.punto_fin[2] == pytest.approx(top, abs=0.1)
    assert a.punto_inicio[1] == pytest.approx(0.0, abs=0.1)
    assert b.punto_inicio[1] == pytest.approx(SEPARATION, abs=0.1)


# ---------- roof bracing ----------

@pytest.mark.parametrize("roof_type, arrangement", list(itertools.product(ROOF_TYPES, ARRANGEMENTS)))
def test_roof_bracing_has_one_x_per_selected_bay_and_roof_cell(make_inputs, catalog, roof_type, arrangement):
    _, geometry = build(make_inputs, catalog, roof_type, arrangement=arrangement)
    cells = 2 * ROOF_CELLS                               # EXTREMOS: 2 end bays, every cell across the width
    assert len(by_kind(geometry, "brace_roof_x")) == cells * members_per_cell(arrangement, is_k=False)


def test_roof_cells_are_bounded_by_the_roof_struts(make_inputs, catalog):
    _, geometry = build(make_inputs, catalog, models.RoofType.PLANO)
    xs = sorted({round(e.punto_inicio[0], 6) for e in by_kind(geometry, "roof_strut")})
    boundaries = [0.0] + xs + [WIDTH]
    assert boundaries == pytest.approx([0.0, 3.0, 6.0, 9.0, 12.0])
    cells = {int(m.marca.split("_")[2]) for m in by_kind(geometry, "brace_roof_x")}
    assert cells == {1, 2, 3, 4}


def test_single_section_roof_diagonals_are_layered_above_and_below_the_roof_plane(make_inputs, catalog):
    _, geometry = build(make_inputs, catalog, models.RoofType.PLANO, alto=4.0)
    delta = B / 2 + S / 2
    plane_z = 4.0 - 0.400 / 2                            # same criterion as the roof struts
    a = next(e for e in geometry.elementos if e.marca == "BRX_01_01_A")
    b = next(e for e in geometry.elementos if e.marca == "BRX_01_01_B")
    assert a.punto_inicio[2] == pytest.approx(plane_z + delta)
    assert b.punto_inicio[2] == pytest.approx(plane_z - delta)


def test_roof_diagonals_run_corner_to_corner_of_their_cell(make_inputs, catalog):
    _, geometry = build(make_inputs, catalog, models.RoofType.PLANO)
    a = next(e for e in geometry.elementos if e.marca == "BRX_01_01_A")
    b = next(e for e in geometry.elementos if e.marca == "BRX_01_01_B")
    assert (a.punto_inicio[0], a.punto_inicio[1]) == pytest.approx((0.0, 0.0), abs=0.1)
    assert (a.punto_fin[0], a.punto_fin[1]) == pytest.approx((3.0, SEPARATION), abs=0.1)
    assert (b.punto_inicio[0], b.punto_inicio[1]) == pytest.approx((0.0, SEPARATION), abs=0.1)
    assert (b.punto_fin[0], b.punto_fin[1]) == pytest.approx((3.0, 0.0), abs=0.1)


def test_gable_roof_diagonals_follow_each_slope(make_inputs, catalog):
    """Cells on the left slope rise toward the ridge, cells on the right slope fall away from it."""
    _, geometry = build(make_inputs, catalog, models.RoofType.DOS_AGUAS, arrangement=models.BraceArrangement.SINGLE)
    def z_at(mark, point):
        e = next(e for e in geometry.elementos if e.marca == mark)
        return getattr(e, point)[2]
    assert z_at("BRX_01_02_A", "punto_fin") > z_at("BRX_01_02_A", "punto_inicio")    # cell 2: x 3 -> 6, up
    assert z_at("BRX_01_03_A", "punto_fin") < z_at("BRX_01_03_A", "punto_inicio")    # cell 3: x 6 -> 9, down


# ---------- the options really change the model ----------

def test_switching_lateral_bracing_off_leaves_no_lateral_members(make_inputs, catalog):
    _, geometry = build(make_inputs, catalog, models.RoofType.PLANO,
                        lateral_bracing_mode=models.LateralBracingMode.NONE)
    assert not by_kind(geometry, "brace_lateral_x", "brace_lateral_k")
    assert by_kind(geometry, "brace_roof_x")


def test_switching_roof_bracing_off_leaves_no_roof_members(make_inputs, catalog):
    _, geometry = build(make_inputs, catalog, models.RoofType.PLANO,
                        roof_bracing_mode=models.RoofBracingMode.NONE)
    assert not by_kind(geometry, "brace_roof_x")
    assert by_kind(geometry, "brace_lateral_x")


def test_base_offset_raises_the_lowest_lateral_brace_row(make_inputs, catalog):
    _, geometry = build(make_inputs, catalog, models.RoofType.PLANO, alto=4.0, base_offset=0.5)
    first_row = [e for e in by_kind(geometry, "brace_lateral_x") if e.marca.startswith("BLX_L_01_01_")]
    assert min(min(e.punto_inicio[2], e.punto_fin[2]) for e in first_row) == pytest.approx(0.5, abs=0.1)


# ---------- roof struts ----------

def test_roof_struts_sit_half_a_beam_depth_below_the_rafter_top_line(make_inputs, catalog):
    """Strut axis = rafter top line lowered by half the beam depth measured perpendicular to the slope
    (so, vertically, by (depth / 2) / cos(slope))."""
    inputs, geometry = build(make_inputs, catalog, models.RoofType.DOS_AGUAS, braced=False)
    theta = math.radians(inputs.angulo)
    half_beam = 0.400 / 2
    for e in by_kind(geometry, "roof_strut"):
        x = e.punto_inicio[0]
        top_line = inputs.alto + min(x, WIDTH - x) * math.tan(theta)          # gable: symmetric about the ridge
        assert e.punto_inicio[2] == pytest.approx(top_line - half_beam / math.cos(theta))
        assert e.punto_fin[2] == pytest.approx(e.punto_inicio[2])


def test_roof_struts_on_a_flat_roof_are_all_at_the_same_height(make_inputs, catalog):
    inputs, geometry = build(make_inputs, catalog, models.RoofType.PLANO, braced=False)
    assert {round(e.punto_inicio[2], 9) for e in by_kind(geometry, "roof_strut")} == {round(inputs.alto - 0.200, 9)}
