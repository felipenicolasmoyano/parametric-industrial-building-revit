# -*- coding: utf-8 -*-
# Shared setup for the test suite. The generator is plain Python (no Revit imports), so the tests
# run with a normal interpreter: put the pushbutton folder on sys.path and share two fixtures:
#   catalog      -> profile catalog (name -> ProfileDimensions) with every profile the tests use
#   make_inputs  -> factory of BuildingInputs with sensible defaults; override only what a test needs
import pathlib
import sys

import pytest

PUSHBUTTON = (pathlib.Path(__file__).resolve().parents[1]
              / "ParametricBuilding.extension" / "Building.tab" / "Model.panel" / "GenerateBuilding.pushbutton")
sys.path.insert(0, str(PUSHBUTTON))

import models  # noqa: E402  (needs the path above)


@pytest.fixture
def catalog():
    """Section sizes in metres, as the Revit layer would read them from the families."""
    rect = models.PROFILE_KIND_RECT
    return {
        "COL":       models.ProfileDimensions(height=0.300, width=0.150, kind=rect),
        "BEAM":      models.ProfileDimensions(height=0.400, width=0.200, kind=rect),
        "GIRT":      models.ProfileDimensions(height=0.100, width=0.050, kind=rect),
        "STRUT":     models.ProfileDimensions(height=0.100, width=0.050, kind=rect),
        "PURLIN":    models.ProfileDimensions(height=0.150, width=0.060, kind=rect),   # C: D x B
        "TUBE":      models.ProfileDimensions(height=0.100, width=0.060, kind=rect),
        "L75":       models.ProfileDimensions(height=0.075, width=0.075, kind=models.PROFILE_KIND_L, thickness=0.008),
        "L_UNEQUAL": models.ProfileDimensions(height=0.100, width=0.075, kind=models.PROFILE_KIND_L, thickness=0.008),
        "ROUND":     models.ProfileDimensions(height=0.0889, kind=models.PROFILE_KIND_ROUND),
    }


@pytest.fixture
def make_inputs():
    """make_inputs(roof_type=..., bay_count=...) -> BuildingInputs. Defaults: 12 m wide, 6 m eave height,
    4 bays of 5 m, 10 deg gable, no bracing, no purlins."""
    def factory(**overrides):
        values = dict(
            eave_height=6.0, width=12.0, bay_spacing=5.0, bay_count=4, roof_angle=10.0,
            roof_type=models.RoofType.GABLE,
            column_profile="COL", beam_profile="BEAM",
            girt_profile="GIRT", girt_bay_count=3,
            roof_strut_profile="STRUT", roof_strut_bay_count=4,
        )
        values.update(overrides)
        return models.BuildingInputs(**values)
    return factory
