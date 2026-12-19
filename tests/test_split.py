# -*- coding: utf-8 -*-
# Split of one diagonal at the crossing of an X (double-L sections only).
#
# In a real steel X the two diagonals cannot both run through the crossing: one stays continuous and the
# other is cut in two halves there (the Split tool in Revit). K diagonals converge to a node, so they are
# never split, and a single-section X sits in two layers, so it needs no split either.
import pytest

import brace_sections as bs
import building_generator as bg
import models

S = 0.010


def double_l(arrangement=models.BraceArrangement.DOUBLE_L_X, continuous=models.DiagonalChoice.A):
    return models.BraceOptions(profile="L75", arrangement=arrangement, continuous=continuous,
                               plate_thickness=S, tie_plate_thickness=S)


def midpoint(a, b):
    return tuple((u + v) / 2 for u, v in zip(a, b))


# ---------- one diagonal, split vs unsplit ----------

@pytest.fixture
def diagonal_pair(catalog):
    opts = double_l()
    layout = bs.layouts_for_pair(catalog["L75"], opts)[0]
    start, end = (0.0, 0.0, 0.0), (0.0, 5.0, 3.0)
    normal, up = (-1.0, 0.0, 0.0), (0.0, 0.0, 1.0)
    whole = bs.diagonal_members(layout, start, end, normal, up, 0.0)
    halves = bs.diagonal_members(layout, start, end, normal, up, 0.0, split_at=midpoint(start, end))
    return whole, halves


def test_split_doubles_the_number_of_pieces_and_names_them_a_and_b(diagonal_pair):
    whole, halves = diagonal_pair
    assert [m.suffix for m in whole] == ["1", "2"]
    assert [m.suffix for m in halves] == ["1a", "1b", "2a", "2b"]


def test_the_two_halves_meet_at_the_midpoint_of_the_unsplit_member(diagonal_pair):
    whole, halves = diagonal_pair
    for piece, (first, second) in zip(whole, (halves[0:2], halves[2:4])):
        assert first.start == pytest.approx(piece.start)               # 'a' starts where the member started
        assert second.end == pytest.approx(piece.end)                  # 'b' ends where the member ended
        assert first.end == pytest.approx(second.start)                # they touch
        assert first.end == pytest.approx(midpoint(piece.start, piece.end))


def test_the_halves_keep_the_section_and_the_orientation_of_the_whole(diagonal_pair):
    whole, halves = diagonal_pair
    for piece, (first, second) in zip(whole, (halves[0:2], halves[2:4])):
        assert first.rotation == pytest.approx(piece.rotation)
        assert second.rotation == pytest.approx(piece.rotation)
        assert first.bbox_size[0] == pytest.approx(piece.bbox_size[0])   # same section width in x ...
        assert first.bbox_size[2] <= piece.bbox_size[2] + 1e-9           # ... but shorter along the diagonal


def test_the_halves_add_up_to_the_original_length(diagonal_pair):
    whole, halves = diagonal_pair
    def length(m):
        return bs.v_len(bs.v_sub(m.end, m.start))
    for piece, (first, second) in zip(whole, (halves[0:2], halves[2:4])):
        assert length(first) + length(second) == pytest.approx(length(piece))
        assert length(first) == pytest.approx(length(second))


def test_the_halves_are_collinear_with_the_original_axis(diagonal_pair):
    whole, halves = diagonal_pair
    for piece, (first, second) in zip(whole, (halves[0:2], halves[2:4])):
        axis = bs.v_unit(bs.v_sub(piece.end, piece.start))
        for half in (first, second):
            assert bs.v_unit(bs.v_sub(half.end, half.start)) == pytest.approx(axis)


# ---------- which diagonal is split ----------

@pytest.mark.parametrize("continuous, split", [(models.DiagonalChoice.A, "B"), (models.DiagonalChoice.B, "A")])
def test_the_diagonal_that_is_not_continuous_is_the_split_one(catalog, continuous, split):
    layout = bs.layouts_for_pair(catalog["L75"], double_l(continuous=continuous))[0]
    assert bg._split_diagonal(double_l(continuous=continuous), layout) == split


@pytest.mark.parametrize("opts", [
    models.BraceOptions(profile="L75", arrangement=models.BraceArrangement.SINGLE),
])
def test_single_sections_are_never_split(catalog, opts):
    layout = bs.layouts_for_pair(catalog["L75"], opts)[0]
    assert bg._split_diagonal(opts, layout) is None


# ---------- inside the generator ----------

def lateral_marks(geometry):
    return [e.marca for e in geometry.elementos if e.tipo.startswith("brace_lateral")]


def test_lateral_x_with_double_l_splits_only_diagonal_b_when_a_is_continuous(catalog, make_inputs):
    inputs = make_inputs(roof_type=models.RoofType.PLANO, n_modulos=2, girt_bay_count=1,
                         lateral_bracing_mode=models.LateralBracingMode.EXTREMOS,
                         lateral_brace=double_l(continuous=models.DiagonalChoice.A))
    marks = lateral_marks(bg.generar_nave(inputs, catalog))
    a_marks = [m for m in marks if "_A" in m]
    b_marks = [m for m in marks if "_B" in m]
    assert a_marks and b_marks
    assert all(m[-1] in "12" for m in a_marks)                         # ..._A1, ..._A2: whole pieces
    assert all(m[-2:] in ("1a", "1b", "2a", "2b") for m in b_marks)    # ..._B1a ...: halves
    assert len(b_marks) == 2 * len(a_marks)


def test_choosing_b_as_continuous_swaps_the_roles(catalog, make_inputs):
    inputs = make_inputs(roof_type=models.RoofType.PLANO, n_modulos=2, girt_bay_count=1,
                         lateral_bracing_mode=models.LateralBracingMode.EXTREMOS,
                         lateral_brace=double_l(continuous=models.DiagonalChoice.B))
    marks = lateral_marks(bg.generar_nave(inputs, catalog))
    assert all(m[-1] in "12" for m in marks if "_B" in m)
    assert all(m[-1] in "ab" for m in marks if "_A" in m)


def test_k_bracing_is_never_split_even_with_double_l(catalog, make_inputs):
    inputs = make_inputs(roof_type=models.RoofType.PLANO, n_modulos=2, girt_bay_count=1,
                         lateral_bracing_mode=models.LateralBracingMode.EXTREMOS,
                         lateral_bracing_pattern=models.BracingPattern.K,
                         lateral_brace=double_l(models.BraceArrangement.DOUBLE_L_T))
    marks = lateral_marks(bg.generar_nave(inputs, catalog))
    assert marks and all(m[-1] in "12" for m in marks)


def test_single_l_x_is_not_split(catalog, make_inputs):
    inputs = make_inputs(roof_type=models.RoofType.PLANO, n_modulos=2, girt_bay_count=1,
                         lateral_bracing_mode=models.LateralBracingMode.EXTREMOS,
                         lateral_brace=models.BraceOptions(profile="L75"))
    marks = lateral_marks(bg.generar_nave(inputs, catalog))
    assert marks and all(m[-1] in "AB" for m in marks)


def test_the_split_cuts_the_bar_half_way_along_its_axis(catalog, make_inputs):
    """The cut is at the middle of the bar measured along its axis. The bar itself is displaced from the
    cell diagonal by its place in the section (distance along p and q), so the cut is not at the cell
    centre: it is at the cell centre plus that displacement, which is perpendicular to the axis."""
    inputs = make_inputs(roof_type=models.RoofType.PLANO, alto=4.0, n_modulos=1, separacion=5.0, girt_bay_count=1,
                         lateral_bracing_mode=models.LateralBracingMode.EXTREMOS,
                         lateral_brace=double_l())
    geometry = bg.generar_nave(inputs, catalog)
    halves = [e for e in geometry.elementos if e.marca.startswith("BLX_L_01_01_B1")]
    first, second = sorted(halves, key=lambda e: e.marca)
    assert first.marca.endswith("1a") and second.marca.endswith("1b")
    assert first.punto_fin == pytest.approx(second.punto_inicio)
    axis = bs.v_unit(bs.v_sub(second.punto_fin, first.punto_inicio))       # direction of diagonal B
    top_girt = 4.0 - 0.400 / 2                                             # eave 4.0 m minus half the BEAM depth
    cell_centre = (0.0, 2.5, top_girt / 2)                                 # left face: y in [0, 5], z in [0, top girt]
    offset = bs.v_sub(first.punto_fin, cell_centre)
    assert bs.v_dot(offset, axis) == pytest.approx(0.0, abs=1e-9)          # same station along the axis
    b, s = 0.075, 0.010
    expected_offset = (s / 2 + b / 2) * 2 ** 0.5                           # (S2/2 + b/2) in p, (S/2 + b/2) in q
    assert bs.v_len(offset) == pytest.approx(expected_offset)


def test_roof_x_with_double_l_is_split_too(catalog, make_inputs):
    inputs = make_inputs(roof_type=models.RoofType.PLANO, n_modulos=2, roof_strut_bay_count=1,
                         roof_bracing_mode=models.RoofBracingMode.EXTREMOS,
                         roof_brace=double_l())
    marks = [e.marca for e in bg.generar_nave(inputs, catalog).elementos if e.tipo == "brace_roof_x"]
    assert any(m.endswith(("1a", "1b")) for m in marks)
    assert all(m[-1] in "12" for m in marks if "_A" in m)
