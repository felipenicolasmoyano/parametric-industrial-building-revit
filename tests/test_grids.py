# -*- coding: utf-8 -*-
# Grids (ejes): letters for the transversal axes (one per frame, running along x), numbers for the
# longitudinal axes (column lines and roof-strut lines, running along y). The user picks the plan corner
# where A and 1 start; names already used in the project are never duplicated: the series continues.
import pytest

import building_generator as bg
import models

C = models.GridCorner
EXT = bg.GRID_EXTENSION          # 2 m beyond the building at each end


def grids_of(make_inputs, catalog, **extra):
    """Default building: 12 m wide, 4 bays of 5 m (length 20 m), 4 roof cells -> numeric axes at x = 0, 3, 6, 9, 12."""
    inputs = make_inputs(roof_type=models.RoofType.FLAT, **extra)
    return bg.generate_building(inputs, catalog).grids


def letters(grids):
    return {g.name: g for g in grids if g.kind == "transversal"}


def numbers(grids):
    return {g.name: g for g in grids if g.kind == "longitudinal"}


# ---------- naming ----------

@pytest.mark.parametrize("index, name", [(0, "A"), (1, "B"), (25, "Z"), (26, "AA"), (27, "AB"),
                                          (51, "AZ"), (52, "BA"), (701, "ZZ"), (702, "AAA")])
def test_grid_letters_follow_spreadsheet_columns(index, name):
    assert bg.grid_letters(index) == name
    assert bg.grid_letters_index(name) == index


def test_grid_letters_round_trip_and_are_unique():
    names = [bg.grid_letters(i) for i in range(2000)]
    assert len(set(names)) == 2000
    assert all(bg.grid_letters_index(n) == i for i, n in enumerate(names))


@pytest.mark.parametrize("name", ["", "a", "Ab", "A1", "1", "A-B", "Á", " A"])
def test_grid_letters_index_rejects_anything_that_is_not_capital_letters(name):
    assert bg.grid_letters_index(name) is None


def test_series_name_uses_letters_or_numbers():
    assert bg.series_name("transversal", 0) == "A"
    assert bg.series_name("transversal", 27) == "AB"
    assert bg.series_name("longitudinal", 0) == "1"
    assert bg.series_name("longitudinal", 9) == "10"


# ---------- quantity and position ----------

def test_one_letter_per_frame_and_one_number_per_longitudinal_line(make_inputs, catalog):
    g = grids_of(make_inputs, catalog)
    assert sorted(letters(g)) == ["A", "B", "C", "D", "E"]               # 4 bays -> 5 frames
    assert sorted(numbers(g)) == ["1", "2", "3", "4", "5"]               # column lines + 3 roof-strut lines


def test_letters_run_along_x_at_the_frame_positions_and_stick_out_2_m(make_inputs, catalog):
    g = letters(grids_of(make_inputs, catalog))
    for i, name in enumerate("ABCDE"):
        assert g[name].start == (-EXT, i * 5.0)
        assert g[name].end == (12.0 + EXT, i * 5.0)
        assert g[name].index == i


def test_numbers_run_along_y_at_columns_and_roof_struts_and_stick_out_2_m(make_inputs, catalog):
    g = numbers(grids_of(make_inputs, catalog))
    for i, x in enumerate((0.0, 3.0, 6.0, 9.0, 12.0)):
        assert g[str(i + 1)].start == (x, -EXT)
        assert g[str(i + 1)].end == (x, 20.0 + EXT)
        assert g[str(i + 1)].index == i


def test_extension_constant_is_two_metres():
    assert EXT == 2.0


def test_a_single_roof_cell_leaves_only_the_two_column_lines(make_inputs, catalog):
    g = grids_of(make_inputs, catalog, roof_strut_bay_count=1)
    assert sorted(numbers(g)) == ["1", "2"]
    assert [numbers(g)[n].start[0] for n in ("1", "2")] == [0.0, 12.0]


def test_grids_exist_without_any_bracing_and_for_every_roof_type(make_inputs, catalog):
    for roof_type in models.RoofType:
        extra = dict(low_side="left", low_column_height=4.5) if roof_type == models.RoofType.MONO_PITCH else {}
        inputs = make_inputs(roof_type=roof_type, **extra)
        assert len(bg.generate_building(inputs, catalog).grids) == 10


def test_more_than_26_frames_continue_with_double_letters(make_inputs, catalog):
    g = letters(grids_of(make_inputs, catalog, bay_count=30))
    assert len(g) == 31
    assert g["Z"].index == 25 and g["AA"].index == 26 and g["AE"].index == 30
    assert g["AA"].start[1] == pytest.approx(26 * 5.0)


# ---------- numbering corner (plan view, +Y up) ----------

@pytest.mark.parametrize("corner, y_of_A, x_of_1", [
    (C.BOTTOM_LEFT, 0.0, 0.0),
    (C.BOTTOM_RIGHT, 0.0, 12.0),
    (C.TOP_LEFT, 20.0, 0.0),
    (C.TOP_RIGHT, 20.0, 12.0),
])
def test_letter_a_and_number_1_sit_in_the_chosen_corner(make_inputs, catalog, corner, y_of_A, x_of_1):
    g = grids_of(make_inputs, catalog, grid_corner=corner)
    assert letters(g)["A"].start[1] == pytest.approx(y_of_A)
    assert numbers(g)["1"].start[0] == pytest.approx(x_of_1)


@pytest.mark.parametrize("corner, y_of_E, x_of_5", [
    (C.BOTTOM_LEFT, 20.0, 12.0),
    (C.BOTTOM_RIGHT, 20.0, 0.0),
    (C.TOP_LEFT, 0.0, 12.0),
    (C.TOP_RIGHT, 0.0, 0.0),
])
def test_the_series_grow_away_from_the_corner(make_inputs, catalog, corner, y_of_E, x_of_5):
    g = grids_of(make_inputs, catalog, grid_corner=corner)
    assert letters(g)["E"].start[1] == pytest.approx(y_of_E)
    assert numbers(g)["5"].start[0] == pytest.approx(x_of_5)


@pytest.mark.parametrize("corner", list(C))
def test_the_corner_changes_the_names_not_the_set_of_lines(make_inputs, catalog, corner):
    g = grids_of(make_inputs, catalog, grid_corner=corner)
    assert sorted(x.start[1] for x in letters(g).values()) == [0.0, 5.0, 10.0, 15.0, 20.0]
    assert sorted(x.start[0] for x in numbers(g).values()) == [0.0, 3.0, 6.0, 9.0, 12.0]


# ---------- continuing names that already exist in the project ----------

@pytest.fixture
def planned(make_inputs, catalog):
    return grids_of(make_inputs, catalog)                 # A..E and 1..5


def names(grids, kind):
    return [g.name for g in sorted((x for x in grids if x.kind == kind), key=lambda x: x.index)]


def test_nothing_changes_when_no_name_clashes(planned):
    for existing in ([], ["Z"], ["10"], ["AA", "7"], ["Eje principal", "X1"]):
        result, notes = bg.resolve_grid_names(planned, existing)
        assert names(result, "transversal") == list("ABCDE")
        assert names(result, "longitudinal") == ["1", "2", "3", "4", "5"]
        assert notes == []


def test_a_clashing_letter_moves_the_whole_series_after_the_highest_existing_one(planned):
    result, notes = bg.resolve_grid_names(planned, ["B"])
    assert names(result, "transversal") == list("CDEFG")
    assert names(result, "longitudinal") == ["1", "2", "3", "4", "5"]
    assert len(notes) == 1 and "C to G" in notes[0] and "A to E" in notes[0]


def test_highest_existing_letter_decides_even_if_it_does_not_clash(planned):
    result, _ = bg.resolve_grid_names(planned, ["A", "F"])          # A clashes; the highest existing is F
    assert names(result, "transversal") == list("GHIJK")
    result, _ = bg.resolve_grid_names(planned, ["C"])               # the example of the docstring
    assert names(result, "transversal") == list("DEFGH")


def test_a_clashing_number_moves_the_number_series(planned):
    result, notes = bg.resolve_grid_names(planned, ["3"])
    assert names(result, "transversal") == list("ABCDE")
    assert names(result, "longitudinal") == ["4", "5", "6", "7", "8"]
    assert len(notes) == 1 and "4 to 8" in notes[0] and "1 to 5" in notes[0]


def test_letters_and_numbers_are_resolved_independently(planned):
    result, notes = bg.resolve_grid_names(planned, ["B", "3"])
    assert names(result, "transversal") == list("CDEFG")
    assert names(result, "longitudinal") == ["4", "5", "6", "7", "8"]
    assert len(notes) == 2


def test_several_clashes_are_listed_in_one_note(planned):
    result, notes = bg.resolve_grid_names(planned, ["A", "B"])
    assert names(result, "transversal") == list("CDEFG")
    assert len(notes) == 1 and "A, B" in notes[0]


def test_names_that_are_not_plain_letters_or_numbers_are_ignored_when_continuing(planned):
    result, _ = bg.resolve_grid_names(planned, ["B", "Eje", "X1"])
    assert names(result, "transversal") == list("CDEFG")
    result, _ = bg.resolve_grid_names(planned, ["3", "W-1"])
    assert names(result, "longitudinal") == ["4", "5", "6", "7", "8"]


def test_renaming_keeps_positions_indices_and_does_not_touch_the_originals(planned):
    before = [(g.name, g.kind, g.index, g.start, g.end) for g in planned]
    result, _ = bg.resolve_grid_names(planned, ["B", "3"])
    assert [(g.name, g.kind, g.index, g.start, g.end) for g in planned] == before
    assert len(result) == len(planned)
    for old, new in zip(sorted(planned, key=lambda g: (g.kind, g.index)), sorted(result, key=lambda g: (g.kind, g.index))):
        assert (new.kind, new.index, new.start, new.end) == (old.kind, old.index, old.start, old.end)
    assert all(a is not b for a in planned for b in result)
