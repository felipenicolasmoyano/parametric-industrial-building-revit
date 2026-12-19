# -*- coding: utf-8 -*-
# Roof purlins (correas): members along y, lying on the rafters, parallel to the roof plane.
#
# Conventions of the generator (see _generate_roof_purlins): positions are measured ALONG the slope from the
# point where the vertical plane of the column's outer face meets the rafter's top line; the section is the
# rectangle D (depth, normal to the roof) x B (width, along the slope); offsets refer to the outer edge of
# that rectangle; the reference line is the top-centre of the rectangle; the Cross-Section Rotation is the slope
# angle, and rotation 0 puts the web on -x.
import math

import pytest

import building_generator as bg
import models

D, B = 0.150, 0.060            # purlin depth and width (catalog "PURLIN")
H_COL = 0.300                  # column depth along x
B_BEAM = 0.200                 # beam width along y
WIDTH, EAVE, ANGLE = 12.0, 6.0, 10.0
BAYS, SEPARATION = 4, 5.0


def make(make_inputs, catalog, roof_type=models.RoofType.DOS_AGUAS, **extra):
    values = dict(roof_type=roof_type, ancho=WIDTH, alto=EAVE, angulo=ANGLE, n_modulos=BAYS, separacion=SEPARATION,
                  roof_purlin_profile="PURLIN")
    if roof_type == models.RoofType.UNA_AGUA:
        values.update(lado_bajo="izq", alto_secundario=EAVE - 1.0)
    values.update(extra)
    inputs = make_inputs(**values)
    return inputs, [e for e in bg.generar_nave(inputs, catalog).elementos if e.tipo == "roof_purlin"]


def base_point(e):
    """Point of the rafter's top line under the purlin: purlin centre minus D/2 along the roof normal."""
    cx, cz = e.centro_seccion[0], e.centro_seccion[2]
    rx, rz = e.punto_inicio[0], e.punto_inicio[2]          # reference line = top-centre
    nx, nz = (rx - cx), (rz - cz)                          # D/2 along the normal, pointing up from the roof
    return cx - nx, cz - nz


def plane_of(marks_prefix, purlins):
    return sorted((e for e in purlins if e.marca.startswith(marks_prefix)), key=lambda e: e.marca)


def web_direction(rotation_deg):
    """Direction (x, z) in which the web of the C points. Rotation 0 -> -x; positive rotation lifts the +x side."""
    phi = math.radians(rotation_deg)
    return -math.cos(phi), -math.sin(phi)


# ---------- spacing and extent ----------

@pytest.mark.parametrize("max_spacing", [1.0, 1.2, 1.5, 2.0])
@pytest.mark.parametrize("roof_type", [models.RoofType.PLANO, models.RoofType.DOS_AGUAS, models.RoofType.UNA_AGUA])
def test_spacing_along_the_slope_is_uniform_and_never_exceeds_the_maximum(make_inputs, catalog, roof_type, max_spacing):
    _, purlins = make(make_inputs, catalog, roof_type, roof_purlin_max_spacing=max_spacing)
    planes = {e.marca.rsplit("_", 1)[0] for e in purlins}
    for prefix in planes:
        row = plane_of(prefix + "_", purlins)
        assert len(row) >= 2
        steps = [math.hypot(b.centro_seccion[0] - a.centro_seccion[0], b.centro_seccion[2] - a.centro_seccion[2])
                 for a, b in zip(row, row[1:])]
        assert max(steps) <= max_spacing + 1e-9
        assert max(steps) - min(steps) < 1e-9                       # equally spaced
        assert min(steps) > max_spacing / 2 - 1e-9                  # no more purlins than needed


def test_smaller_maximum_spacing_gives_more_purlins(make_inputs, catalog):
    counts = [len(make(make_inputs, catalog, roof_purlin_max_spacing=s)[1]) for s in (2.0, 1.5, 1.0, 0.7)]
    assert counts == sorted(counts) and len(set(counts)) == len(counts)


def test_purlins_run_from_the_outer_face_of_the_first_beam_to_the_outer_face_of_the_last(make_inputs, catalog):
    _, purlins = make(make_inputs, catalog)
    length = BAYS * SEPARATION
    for e in purlins:
        assert e.punto_inicio[1] == pytest.approx(-B_BEAM / 2)
        assert e.punto_fin[1] == pytest.approx(length + B_BEAM / 2)
        assert e.centro_seccion[1] == pytest.approx(length / 2)
        assert e.punto_inicio[0] == pytest.approx(e.punto_fin[0])   # straight along y
        assert e.punto_inicio[2] == pytest.approx(e.punto_fin[2])
        assert e.perfil == "PURLIN"


# ---------- edge and ridge offsets ----------

def test_flat_roof_first_and_last_purlin_respect_the_edge_offset(make_inputs, catalog):
    edge = 0.150
    _, purlins = make(make_inputs, catalog, models.RoofType.PLANO, roof_purlin_edge_offset=edge)
    xs = sorted(e.centro_seccion[0] for e in purlins)
    # outer edge of the first purlin = `edge` from the outer face of the column (x = -H/2)
    assert xs[0] - B / 2 == pytest.approx(-H_COL / 2 + edge)
    assert xs[-1] + B / 2 == pytest.approx(WIDTH + H_COL / 2 - edge)


@pytest.mark.parametrize("edge", [0.0, 0.05, 0.25])
def test_gable_edge_offset_is_measured_along_the_slope(make_inputs, catalog, edge):
    _, purlins = make(make_inputs, catalog, roof_purlin_edge_offset=edge)
    theta = math.radians(ANGLE)
    left = plane_of("RPU_IZ_", purlins)
    # on the slope, the vertical plane of the column face meets the top line at x = -H/2; the outer edge of the
    # purlin is `edge` farther UP the slope; the centre is B/2 beyond that
    first_x, _ = base_point(left[0])
    assert first_x == pytest.approx(-H_COL / 2 + (edge + B / 2) * math.cos(theta))
    right = plane_of("RPU_DE_", purlins)
    last_x, _ = base_point(right[-1])
    assert last_x == pytest.approx(WIDTH + H_COL / 2 - (edge + B / 2) * math.cos(theta))


@pytest.mark.parametrize("ridge", [0.0, 0.15, 0.30])
def test_gable_ridge_offset_is_measured_along_the_slope(make_inputs, catalog, ridge):
    _, purlins = make(make_inputs, catalog, roof_purlin_ridge_offset=ridge)
    ridge_x, ridge_z = WIDTH / 2, EAVE + (WIDTH / 2) * math.tan(math.radians(ANGLE))
    for prefix, nearest in (("RPU_IZ_", -1), ("RPU_DE_", 0)):
        row = plane_of(prefix, purlins)
        x, z = base_point(row[nearest])
        assert math.hypot(x - ridge_x, z - ridge_z) == pytest.approx(ridge + B / 2)


def test_purlins_do_not_cross_the_ridge(make_inputs, catalog):
    _, purlins = make(make_inputs, catalog, roof_purlin_ridge_offset=0.0)
    for e in plane_of("RPU_IZ_", purlins):
        assert base_point(e)[0] + (B / 2) * math.cos(math.radians(ANGLE)) <= WIDTH / 2 + 1e-9
    for e in plane_of("RPU_DE_", purlins):
        assert base_point(e)[0] - (B / 2) * math.cos(math.radians(ANGLE)) >= WIDTH / 2 - 1e-9


# ---------- they sit on the rafter ----------

def test_gable_purlins_sit_on_the_rafter_top_line_and_stand_D_above_it(make_inputs, catalog):
    _, purlins = make(make_inputs, catalog)
    theta = math.radians(ANGLE)
    for e in plane_of("RPU_IZ_", purlins):
        x, z = base_point(e)
        assert z == pytest.approx(EAVE + x * math.tan(theta))                      # rafter line, left slope
        # reference line (top-centre) is D from the rafter line, measured perpendicular to it
        rx, rz = e.punto_inicio[0], e.punto_inicio[2]
        distance = ((rz - EAVE) * math.cos(theta) - rx * math.sin(theta))
        assert distance == pytest.approx(D)
    for e in plane_of("RPU_DE_", purlins):
        x, z = base_point(e)
        assert z == pytest.approx(EAVE + (WIDTH - x) * math.tan(theta))            # rafter line, right slope


def test_flat_purlins_sit_D_above_the_beam_top(make_inputs, catalog):
    _, purlins = make(make_inputs, catalog, models.RoofType.PLANO)
    for e in purlins:
        assert e.punto_inicio[2] == pytest.approx(EAVE + D)
        assert e.centro_seccion[2] == pytest.approx(EAVE + D / 2)


def test_mono_pitch_purlins_follow_the_single_plane(make_inputs, catalog):
    _, purlins = make(make_inputs, catalog, models.RoofType.UNA_AGUA)
    slope = 1.0 / WIDTH                                  # rises 1 m over the width: low column on the left
    assert all(e.marca.startswith("RPU_") and not e.marca.startswith(("RPU_IZ", "RPU_DE")) for e in purlins)
    for e in purlins:
        x, z = base_point(e)
        assert z == pytest.approx((EAVE - 1.0) + slope * x)


# ---------- web side and rotation ----------

def test_rotation_calibration_matches_the_slope_angle(make_inputs, catalog):
    _, purlins = make(make_inputs, catalog, roof_purlin_web=models.PurlinWebSide.LOW)
    left = plane_of("RPU_IZ_", purlins)
    assert left and all(e.rotacion == pytest.approx(ANGLE) for e in left)


@pytest.mark.parametrize("web, expect_down_slope", [(models.PurlinWebSide.LOW, True), (models.PurlinWebSide.HIGH, False)])
def test_the_web_faces_the_chosen_side_of_the_slope(make_inputs, catalog, web, expect_down_slope):
    theta = math.radians(ANGLE)
    _, purlins = make(make_inputs, catalog, roof_purlin_web=web)
    up_slope = {"RPU_IZ_": (math.cos(theta), math.sin(theta)),       # left plane rises toward +x
                "RPU_DE_": (-math.cos(theta), math.sin(theta))}      # right plane rises toward -x
    for prefix, (ux, uz) in up_slope.items():
        for e in plane_of(prefix, purlins):
            wx, wz = web_direction(e.rotacion)
            along = wx * ux + wz * uz                                # +1 = web up the slope, -1 = down the slope
            assert along == pytest.approx(-1.0 if expect_down_slope else 1.0)


@pytest.mark.parametrize("web", list(models.PurlinWebSide))
def test_on_a_flat_roof_the_rotation_is_zero(make_inputs, catalog, web):
    _, purlins = make(make_inputs, catalog, models.RoofType.PLANO, roof_purlin_web=web)
    assert all(e.rotacion == 0.0 for e in purlins)


def test_mono_pitch_web_follows_the_single_slope(make_inputs, catalog):
    theta = math.atan2(1.0, WIDTH)
    for web, sign in ((models.PurlinWebSide.LOW, -1.0), (models.PurlinWebSide.HIGH, +1.0)):
        _, purlins = make(make_inputs, catalog, models.RoofType.UNA_AGUA, roof_purlin_web=web)
        for e in purlins:
            wx, wz = web_direction(e.rotacion)
            assert wx * math.cos(theta) + wz * math.sin(theta) == pytest.approx(sign)


# ---------- naming and absence ----------

def test_marks_per_roof_type(make_inputs, catalog):
    _, gable = make(make_inputs, catalog)
    assert {m.marca.rsplit("_", 1)[0] for m in gable} == {"RPU_IZ", "RPU_DE"}
    _, flat = make(make_inputs, catalog, models.RoofType.PLANO)
    assert flat[0].marca == "RPU_01"
    assert len({e.marca for e in gable}) == len(gable)          # unique inside a model


def test_no_purlin_profile_means_no_purlins(make_inputs, catalog):
    _, purlins = make(make_inputs, catalog, roof_purlin_profile=None)
    assert purlins == []


# ---------- errors ----------

def test_purlins_that_do_not_fit_the_roof_plane_are_rejected(make_inputs, catalog):
    with pytest.raises(ValueError, match="do not fit"):
        # the left plane is 6.09 m long along the slope: 1.0 m at the eave plus 6.0 m at the ridge leaves nothing
        make(make_inputs, catalog, roof_purlin_ridge_offset=6.0, roof_purlin_edge_offset=1.0)


def test_a_purlin_profile_without_depth_or_width_is_rejected(make_inputs, catalog):
    catalog["BAD"] = models.ProfileDimensions(height=0.0, width=0.06, kind=models.PROFILE_KIND_RECT)
    with pytest.raises(ValueError, match="depth"):
        make(make_inputs, catalog, roof_purlin_profile="BAD")
