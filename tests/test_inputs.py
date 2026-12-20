# -*- coding: utf-8 -*-
# Validation of BuildingInputs / BraceOptions: wrong input must fail early, with a clear message,
# before anything reaches Revit.
import pytest

import models


def brace(profile="L75", **kwargs):
    return models.BraceOptions(profile=profile, **kwargs)


def test_default_inputs_are_valid_and_have_no_bracing_nor_purlins(make_inputs):
    inputs = make_inputs()
    assert inputs.lateral_bracing_mode == models.LateralBracingMode.NONE
    assert inputs.roof_bracing_mode == models.RoofBracingMode.NONE
    assert inputs.roof_purlin_profile is None


@pytest.mark.parametrize("field, mode", [
    ("lateral_bracing_mode", models.LateralBracingMode.END_BAYS),
    ("lateral_bracing_mode", models.LateralBracingMode.END_AND_MIDDLE_BAYS),
    ("roof_bracing_mode", models.RoofBracingMode.END_BAYS),
    ("roof_bracing_mode", models.RoofBracingMode.ALL_BAYS),
])
def test_bracing_without_a_profile_is_rejected(make_inputs, field, mode):
    with pytest.raises(ValueError, match="profile is required"):
        make_inputs(**{field: mode})


def test_bracing_with_a_profile_is_accepted(make_inputs):
    make_inputs(lateral_bracing_mode=models.LateralBracingMode.END_BAYS, lateral_brace=brace())
    make_inputs(roof_bracing_mode=models.RoofBracingMode.END_BAYS, roof_brace=brace())


def test_a_profile_set_on_a_disabled_bracing_group_is_not_an_error(make_inputs):
    make_inputs(lateral_brace=brace(), roof_brace=brace())


@pytest.mark.parametrize("kwargs", [{"plate_thickness": -0.001}, {"tie_plate_thickness": -0.001}])
def test_negative_plate_thickness_is_rejected(make_inputs, kwargs):
    with pytest.raises(ValueError, match="cannot be negative"):
        make_inputs(lateral_bracing_mode=models.LateralBracingMode.END_BAYS, lateral_brace=brace(**kwargs))
    with pytest.raises(ValueError, match="cannot be negative"):
        make_inputs(roof_bracing_mode=models.RoofBracingMode.END_BAYS, roof_brace=brace(**kwargs))


def test_zero_plate_thickness_is_allowed(make_inputs):
    make_inputs(lateral_bracing_mode=models.LateralBracingMode.END_BAYS,
                lateral_brace=brace(plate_thickness=0.0, tie_plate_thickness=0.0))


def test_the_error_names_the_group_that_failed(make_inputs):
    with pytest.raises(ValueError, match="Roof bracing"):
        make_inputs(roof_bracing_mode=models.RoofBracingMode.END_BAYS, roof_brace=brace(plate_thickness=-1.0))
    with pytest.raises(ValueError, match="Lateral bracing"):
        make_inputs(lateral_bracing_mode=models.LateralBracingMode.END_BAYS, lateral_brace=brace(plate_thickness=-1.0))


@pytest.mark.parametrize("kwargs, message", [
    ({"roof_purlin_max_spacing": 0.0}, "max_spacing"),
    ({"roof_purlin_max_spacing": -1.0}, "max_spacing"),
    ({"roof_purlin_edge_offset": -0.01}, "offsets"),
    ({"roof_purlin_ridge_offset": -0.01}, "offsets"),
])
def test_invalid_purlin_settings_are_rejected(make_inputs, kwargs, message):
    with pytest.raises(ValueError, match=message):
        make_inputs(roof_purlin_profile="PURLIN", **kwargs)


def test_purlin_settings_are_not_checked_when_there_are_no_purlins(make_inputs):
    make_inputs(roof_purlin_profile=None, roof_purlin_max_spacing=-5.0)


def test_each_building_gets_its_own_brace_options(make_inputs):
    """The two BraceOptions of one building (and of two buildings) must be independent objects."""
    first, second = make_inputs(), make_inputs()
    assert first.lateral_brace is not first.roof_brace
    assert first.lateral_brace is not second.lateral_brace
    first.lateral_brace.profile = "CHANGED"
    assert second.lateral_brace.profile is None


def test_unit_conversion_is_consistent():
    assert models.m_to_ft(0.3048) == pytest.approx(1.0)
    assert models.ft_to_m(models.m_to_ft(7.25)) == pytest.approx(7.25)
