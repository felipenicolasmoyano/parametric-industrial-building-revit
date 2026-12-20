# -*- coding: utf-8 -*-
# Which bays (and roof cells) receive primary bracing.
#
# n bays -> end bays are the first and the last one (they coincide when n = 1); the middle is the central
# bay when n is odd and the two central bays when n is even. On the roof a "cell" is a strip between
# two roof-strut lines; the modes combine end bays, middle bays and "borders" (the first and last cell of the
# bays that are not fully braced).
import pytest

import building_generator as bg
import models

R = models.RoofBracingMode
L = models.LateralBracingMode


# ---------- end and middle bays ----------

@pytest.mark.parametrize("n, ends, middle", [
    (1, {0}, {0}),
    (2, {0, 1}, {0, 1}),
    (3, {0, 2}, {1}),
    (4, {0, 3}, {1, 2}),
    (5, {0, 4}, {2}),
    (6, {0, 5}, {2, 3}),
    (7, {0, 6}, {3}),
])
def test_end_and_middle_bays(n, ends, middle):
    assert bg._end_and_middle_bays(n) == (ends, middle)


# ---------- roof cells: 5 bays x 4 cells, ends {0, 4}, middle {2} ----------

def cells(mode, n=5, cell_count=4):
    ends, middle = bg._end_and_middle_bays(n)
    return bg._select_roof_bracing_cells(mode, n, cell_count, ends, middle)


def full_bays(cell_set, cell_count):
    """Bays in which every cell is braced."""
    return {b for b in {c[0] for c in cell_set} if {c[1] for c in cell_set if c[0] == b} == set(range(cell_count))}


def test_no_roof_bracing():
    assert cells(R.NONE) == set()


def test_ends_only():
    got = cells(R.END_BAYS)
    assert got == {(b, c) for b in (0, 4) for c in range(4)}
    assert len(got) == 8


def test_ends_plus_borders():
    got = cells(R.END_BAYS_PLUS_BORDERS)
    assert full_bays(got, 4) == {0, 4}                               # ends fully braced
    assert {c for b, c in got if b in (1, 2, 3)} == {0, 3}           # other bays: first and last cell only
    assert len(got) == 8 + 3 * 2


def test_ends_plus_middle():
    got = cells(R.END_AND_MIDDLE_BAYS)
    assert got == {(b, c) for b in (0, 2, 4) for c in range(4)}
    assert len(got) == 12


def test_ends_plus_middle_plus_borders():
    got = cells(R.END_AND_MIDDLE_BAYS_PLUS_BORDERS)
    assert full_bays(got, 4) == {0, 2, 4}
    assert {c for b, c in got if b in (1, 3)} == {0, 3}
    assert len(got) == 12 + 2 * 2


def test_all_bays_all_cells():
    got = cells(R.ALL_BAYS)
    assert got == {(b, c) for b in range(5) for c in range(4)}
    assert len(got) == 20


def test_with_a_single_roof_cell_the_border_is_the_whole_bay():
    """One cell across the width is at once the first and the last: "borders" then braces every bay."""
    assert cells(R.END_BAYS_PLUS_BORDERS, cell_count=1) == {(b, 0) for b in range(5)}
    assert cells(R.END_BAYS, cell_count=1) == {(0, 0), (4, 0)}


def test_single_bay_building():
    for mode in (R.END_BAYS, R.END_AND_MIDDLE_BAYS, R.END_BAYS_PLUS_BORDERS, R.ALL_BAYS):
        assert cells(mode, n=1) == {(0, c) for c in range(4)}


@pytest.mark.parametrize("n", range(1, 9))
@pytest.mark.parametrize("cell_count", range(1, 7))
def test_the_modes_nest_inside_each_other(n, cell_count):
    ends, middle = cells(R.END_BAYS, n, cell_count), cells(R.END_AND_MIDDLE_BAYS, n, cell_count)
    borders, mid_borders = cells(R.END_BAYS_PLUS_BORDERS, n, cell_count), cells(R.END_AND_MIDDLE_BAYS_PLUS_BORDERS, n, cell_count)
    everything = cells(R.ALL_BAYS, n, cell_count)
    assert cells(R.NONE, n, cell_count) == set()
    assert ends <= middle <= mid_borders <= everything
    assert ends <= borders <= mid_borders
    assert len(everything) == n * cell_count


# ---------- lateral bays, through the generator ----------

def lateral_bays(make_inputs, catalog, n, mode):
    inputs = make_inputs(roof_type=models.RoofType.FLAT, bay_count=n, girt_bay_count=1,
                         lateral_bracing_mode=mode, lateral_brace=models.BraceOptions(profile="L75"))
    marks = [e.mark for e in bg.generate_building(inputs, catalog).elements if e.kind == "brace_lateral_x"]
    by_face = {face: {int(m.split("_")[2]) for m in marks if m.split("_")[1] == face} for face in ("L", "R")}
    assert by_face["L"] == by_face["R"]                                  # both faces braced in the same bays
    return by_face["L"]


@pytest.mark.parametrize("n, mode, bays", [
    (4, L.END_BAYS, {1, 4}),
    (4, L.END_AND_MIDDLE_BAYS, {1, 2, 3, 4}),
    (5, L.END_BAYS, {1, 5}),
    (5, L.END_AND_MIDDLE_BAYS, {1, 3, 5}),
    (1, L.END_BAYS, {1}),
    (6, L.END_AND_MIDDLE_BAYS, {1, 3, 4, 6}),
])
def test_lateral_bracing_bays_numbered_from_one(make_inputs, catalog, n, mode, bays):
    assert lateral_bays(make_inputs, catalog, n, mode) == bays


def test_no_lateral_bracing(make_inputs, catalog):
    inputs = make_inputs(roof_type=models.RoofType.FLAT)
    assert not [e for e in bg.generate_building(inputs, catalog).elements if e.kind.startswith("brace_lateral")]


# ---------- roof bays, through the generator ----------

def test_roof_cells_in_the_model_match_the_selection(make_inputs, catalog):
    n, k = 5, 4
    inputs = make_inputs(roof_type=models.RoofType.FLAT, bay_count=n, roof_strut_bay_count=k,
                         roof_bracing_mode=R.END_AND_MIDDLE_BAYS_PLUS_BORDERS, roof_brace=models.BraceOptions(profile="L75"))
    marks = [e.mark for e in bg.generate_building(inputs, catalog).elements if e.kind == "brace_roof_x"]
    in_model = {(int(m.split("_")[1]) - 1, int(m.split("_")[2]) - 1) for m in marks}   # marks count from 1
    assert in_model == cells(R.END_AND_MIDDLE_BAYS_PLUS_BORDERS, n, k)
