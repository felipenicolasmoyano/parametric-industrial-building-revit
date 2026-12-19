# -*- coding: utf-8 -*-
# Frame (pórtico) geometry: the points of one frame in its local XZ plane, and how generar_nave uses them.
#
# Physics first: a gable frame has its ridge above the mid-width at  z = eave + (width / 2) * tan(angle);
# a mono-pitch frame has one column lower than the other (the low column is given, or follows from the
# slope as  eave - width * tan(angle)); a flat frame has both columns at the eave and ignores the angle.
import math

import pytest

import building_generator as bg
import models

WIDTH, EAVE = 12.0, 6.0


def frame(make_inputs, roof_type, **extra):
    return bg.cal_frame(make_inputs(roof_type=roof_type, ancho=WIDTH, alto=EAVE, **extra))


# ---------- gable ----------

def test_gable_frame_points(make_inputs):
    f = frame(make_inputs, models.RoofType.DOS_AGUAS, angulo=10.0)
    assert f.base_izq == (0.0, 0.0) and f.base_der == (WIDTH, 0.0)
    assert f.top_izq == (0.0, EAVE) and f.top_der == (WIDTH, EAVE)
    assert f.cumbrera[0] == pytest.approx(WIDTH / 2)
    assert f.cumbrera[1] == pytest.approx(EAVE + 6.0 * math.tan(math.radians(10.0)))     # about 7.058 m


@pytest.mark.parametrize("angle, ridge_rise", [(0.0, 0.0), (45.0, 6.0)])
def test_gable_ridge_limits(make_inputs, angle, ridge_rise):
    """0 deg: no rise (ridge at the eave). 45 deg: the rise equals the half width."""
    f = frame(make_inputs, models.RoofType.DOS_AGUAS, angulo=angle)
    assert f.cumbrera[1] == pytest.approx(EAVE + ridge_rise)


def test_gable_ridge_rises_with_the_angle(make_inputs):
    heights = [frame(make_inputs, models.RoofType.DOS_AGUAS, angulo=a).cumbrera[1] for a in (5, 10, 15, 20)]
    assert heights == sorted(heights) and len(set(heights)) == 4


# ---------- mono-pitch ----------

@pytest.mark.parametrize("low_side, low_is_left", [("izq", True), ("der", False)])
def test_mono_pitch_with_a_given_low_column(make_inputs, low_side, low_is_left):
    f = frame(make_inputs, models.RoofType.UNA_AGUA, lado_bajo=low_side, alto_secundario=4.5)
    low, high = (f.top_izq, f.top_der) if low_is_left else (f.top_der, f.top_izq)
    assert low[1] == pytest.approx(4.5)
    assert high[1] == pytest.approx(EAVE)
    assert f.cumbrera is None
    assert f.base_izq == (0.0, 0.0) and f.base_der == (WIDTH, 0.0)


@pytest.mark.parametrize("low_side", ["izq", "der"])
def test_mono_pitch_low_column_follows_from_the_angle_when_not_given(make_inputs, low_side):
    f = frame(make_inputs, models.RoofType.UNA_AGUA, lado_bajo=low_side, angulo=5.0)
    expected_low = EAVE - WIDTH * math.tan(math.radians(5.0))                           # about 4.950 m
    low = f.top_izq if low_side == "izq" else f.top_der
    assert low[1] == pytest.approx(expected_low)


# ---------- flat ----------

@pytest.mark.parametrize("angle", [0.0, 10.0, 25.0])
def test_flat_frame_ignores_the_angle(make_inputs, angle):
    f = frame(make_inputs, models.RoofType.PLANO, angulo=angle)
    assert f.top_izq == (0.0, EAVE) and f.top_der == (WIDTH, EAVE)
    assert f.cumbrera is None


# ---------- generar_nave on top of the frame ----------

def geometry(make_inputs, catalog, roof_type, **extra):
    inputs = make_inputs(roof_type=roof_type, ancho=WIDTH, alto=EAVE, **extra)
    return inputs, bg.generar_nave(inputs, catalog)


def test_rafter_pitch_angle_for_each_roof_type(make_inputs, catalog):
    _, gable = geometry(make_inputs, catalog, models.RoofType.DOS_AGUAS, angulo=10.0)
    assert gable.angulo_offset == pytest.approx(math.radians(10.0))
    _, flat = geometry(make_inputs, catalog, models.RoofType.PLANO, angulo=10.0)
    assert flat.angulo_offset == pytest.approx(0.0)
    _, mono = geometry(make_inputs, catalog, models.RoofType.UNA_AGUA, lado_bajo="izq", alto_secundario=4.5)
    assert mono.angulo_offset == pytest.approx(math.atan2(1.5, WIDTH))


def test_highest_point_of_the_building(make_inputs, catalog):
    _, gable = geometry(make_inputs, catalog, models.RoofType.DOS_AGUAS, angulo=10.0)
    assert gable.alto == pytest.approx(EAVE + 6.0 * math.tan(math.radians(10.0)))
    _, mono = geometry(make_inputs, catalog, models.RoofType.UNA_AGUA, lado_bajo="der", alto_secundario=4.5)
    assert mono.alto == pytest.approx(EAVE)
    _, flat = geometry(make_inputs, catalog, models.RoofType.PLANO)
    assert flat.alto == pytest.approx(EAVE)


def element(geom, mark):
    return next(e for e in geom.elementos if e.marca == mark)


def test_gable_beams_close_the_frame_on_the_columns_and_the_ridge(make_inputs, catalog):
    _, g = geometry(make_inputs, catalog, models.RoofType.DOS_AGUAS, angulo=10.0)
    for n in ("01", "03", "05"):
        left_col, right_col = element(g, "LZN_CP_" + n), element(g, "LZP_CP_" + n)
        left_beam, right_beam = element(g, "CZN_VP_" + n), element(g, "CZP_VP_" + n)
        assert left_beam.punto_inicio == pytest.approx(left_col.punto_fin)
        assert right_beam.punto_inicio == pytest.approx(right_col.punto_fin)
        assert left_beam.punto_fin == pytest.approx(right_beam.punto_fin)           # both meet at the ridge


@pytest.mark.parametrize("roof_type", [models.RoofType.UNA_AGUA, models.RoofType.PLANO])
def test_single_beam_closes_the_frame_between_the_column_tops(make_inputs, catalog, roof_type):
    extra = dict(lado_bajo="izq", alto_secundario=4.5) if roof_type == models.RoofType.UNA_AGUA else {}
    _, g = geometry(make_inputs, catalog, roof_type, **extra)
    for n in ("01", "05"):
        beam = element(g, "RF0_VP_" + n)
        assert beam.punto_inicio == pytest.approx(element(g, "LZN_CP_" + n).punto_fin)
        assert beam.punto_fin == pytest.approx(element(g, "LZP_CP_" + n).punto_fin)


def test_frames_are_placed_one_separation_apart_along_y(make_inputs, catalog):
    inputs, g = geometry(make_inputs, catalog, models.RoofType.PLANO, n_modulos=3, separacion=6.5)
    for i, n in enumerate(("01", "02", "03", "04")):
        col = element(g, "LZN_CP_" + n)
        assert col.punto_inicio == pytest.approx((0.0, i * 6.5, 0.0))
        assert col.punto_fin == pytest.approx((0.0, i * 6.5, EAVE))
