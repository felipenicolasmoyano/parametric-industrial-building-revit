# -*- coding: utf-8 -*-
# Geometry of the bracing sections (brace_sections.py), checked against shapes written by hand.
#
# Frame of a bracing cell: p = in-plane direction perpendicular to the diagonal (pointing "up"),
# q = out-of-plane normal (pointing OUTSIDE the building). The gusset plate lies in the plane q = 0
# (thickness S); in a double-L X the tie plate lies in p = 0 (thickness S2). Angles are always placed
# back to back against the plate they embrace.
import pytest

import brace_sections as bs
import models

B, T = 0.075, 0.008          # leg and thickness of the L75 used below
S = 0.010                    # gusset plate
S2 = 0.012                   # tie plate (different from S on purpose: it catches p/q mix-ups)
TOL = 1e-9


def l_dims():
    return models.ProfileDimensions(height=B, width=B, kind=models.PROFILE_KIND_L, thickness=T)


def options(arrangement, flange=models.FlangeSide.UP, x_variant=models.XVariant.A):
    return models.BraceOptions(profile="L75", arrangement=arrangement, flange=flange, x_variant=x_variant,
                               plate_thickness=S, tie_plate_thickness=S2)


def hand_l(heel_p, heel_q, cp=0.0, cq=0.0):
    """Vertices of an L written by hand: the heel is the outer corner where the two legs meet, located at
    (heel_p, heel_q) = (+-1, +-1) times b/2 from the centre (cp, cq) of the enveloping square. One leg runs
    along p, the other along q; both go from the heel toward the centre."""
    hp, hq = cp + heel_p * B / 2, cq + heel_q * B / 2
    sp, sq = -heel_p, -heel_q                     # direction from the heel into the square
    return {(hp, hq),
            (hp + sp * B, hq),
            (hp + sp * B, hq + sq * T),
            (hp + sp * T, hq + sq * T),
            (hp + sp * T, hq + sq * B),
            (hp, hq + sq * B)}


def vertex_set(polygon):
    return {(round(p, 9), round(q, 9)) for p, q in polygon}


def same_shape(polygon, expected):
    got = vertex_set(polygon)
    want = {(round(p, 9), round(q, 9)) for p, q in expected}
    return got == want


def extent(polygon):
    ps, qs = [v[0] for v in polygon], [v[1] for v in polygon]
    return min(ps), max(ps), min(qs), max(qs)


# ---------- single L: heel toward the plate, flange up or down ----------

@pytest.mark.parametrize("flange, heel_p", [(models.FlangeSide.UP, +1), (models.FlangeSide.DOWN, -1)])
def test_single_l_diagonal_a_sits_on_the_plus_q_side_with_its_heel_toward_the_plate(flange, heel_p):
    opts = options(models.BraceArrangement.SINGLE, flange)
    layout_a, _ = bs.layouts_for_pair(l_dims(), opts)
    layer_a, _ = bs.layer_offsets(layout_a, opts)
    polygon = bs.section_polygons(layout_a, layer_a)[0]
    # A lives in the +q layer: its inner face touches the plate (q = S/2), the heel is the corner on
    # the plate side and the flange (leg along q) is at the upper (+p) or lower (-p) edge.
    assert same_shape(polygon, hand_l(heel_p, -1, 0.0, S / 2 + B / 2))


@pytest.mark.parametrize("flange", list(models.FlangeSide))
def test_single_l_diagonal_b_is_the_mirror_image_of_a_across_the_plate(flange):
    opts = options(models.BraceArrangement.SINGLE, flange)
    layout_a, layout_b = bs.layouts_for_pair(l_dims(), opts)
    layer_a, layer_b = bs.layer_offsets(layout_a, opts)
    poly_a = bs.section_polygons(layout_a, layer_a)[0]
    poly_b = bs.section_polygons(layout_b, layer_b)[0]
    assert same_shape(poly_b, [(p, -q) for p, q in poly_a])      # same p (same flange side), q reflected
    assert layer_a == pytest.approx(-layer_b)


@pytest.mark.parametrize("flange", list(models.FlangeSide))
def test_single_l_layers_leave_exactly_the_plate_thickness_between_them(flange):
    opts = options(models.BraceArrangement.SINGLE, flange)
    layout_a, layout_b = bs.layouts_for_pair(l_dims(), opts)
    layer_a, layer_b = bs.layer_offsets(layout_a, opts)
    _, _, qmin_a, _ = extent(bs.section_polygons(layout_a, layer_a)[0])
    _, _, _, qmax_b = extent(bs.section_polygons(layout_b, layer_b)[0])
    assert qmin_a - qmax_b == pytest.approx(S, abs=TOL)
    assert (qmin_a + qmax_b) / 2 == pytest.approx(0.0, abs=TOL)   # symmetric about the plate plane


# ---------- double L, T arrangement ----------

@pytest.mark.parametrize("flange, heel_p", [(models.FlangeSide.UP, +1), (models.FlangeSide.DOWN, -1)])
def test_double_l_t_has_two_angles_back_to_back_against_the_plate(flange, heel_p):
    opts = options(models.BraceArrangement.DOUBLE_L_T, flange)
    layout, _ = bs.layouts_for_pair(l_dims(), opts)
    first, second = bs.section_polygons(layout)
    c = S / 2 + B / 2
    assert same_shape(first, hand_l(heel_p, -1, 0.0, +c))      # on the +q side, heel toward the plate
    assert same_shape(second, hand_l(heel_p, +1, 0.0, -c))     # on the -q side, heel toward the plate
    assert layout.is_composite
    assert (layout.w_p, layout.w_q) == (pytest.approx(B), pytest.approx(2 * B + S))


def test_double_l_t_stays_in_the_plane_of_the_axis_for_both_diagonals():
    opts = options(models.BraceArrangement.DOUBLE_L_T)
    layout, _ = bs.layouts_for_pair(l_dims(), opts)
    assert bs.layer_offsets(layout, opts) == (0.0, 0.0)


# ---------- double L, X arrangement ----------

@pytest.mark.parametrize("variant, sp", [(models.XVariant.A, +1), (models.XVariant.B, -1)])
def test_double_l_x_has_the_heels_facing_each_other_across_the_plate_crossing(variant, sp):
    opts = options(models.BraceArrangement.DOUBLE_L_X, x_variant=variant)
    layout, _ = bs.layouts_for_pair(l_dims(), opts)
    first, second = bs.section_polygons(layout)
    cp, cq = S2 / 2 + B / 2, S / 2 + B / 2
    # each angle sits in its own quadrant, as far from the crossing as its leg length, with the heel at
    # the corner nearest to the crossing of the two plates
    assert same_shape(first, hand_l(-sp, -1, sp * cp, +cq))
    assert same_shape(second, hand_l(+sp, +1, -sp * cp, -cq))


@pytest.mark.parametrize("variant", list(models.XVariant))
def test_double_l_x_leaves_the_plate_gaps_between_the_angles(variant):
    opts = options(models.BraceArrangement.DOUBLE_L_X, x_variant=variant)
    layout, _ = bs.layouts_for_pair(l_dims(), opts)
    first, second = bs.section_polygons(layout)
    p0, p1, q0, q1 = extent(first)
    r0, r1, s0, s1 = extent(second)
    gap_p = max(p0, r0) - min(p1, r1)         # empty space between the two angles along p: tie plate
    gap_q = max(q0, s0) - min(q1, s1)         # empty space between the two angles along q: gusset plate
    assert gap_p == pytest.approx(S2, abs=TOL)
    assert gap_q == pytest.approx(S, abs=TOL)
    assert layout.w_p == pytest.approx(2 * B + S2)
    assert layout.w_q == pytest.approx(2 * B + S)


def test_x_variant_b_is_the_p_mirror_of_variant_a():
    layout_a, _ = bs.layouts_for_pair(l_dims(), options(models.BraceArrangement.DOUBLE_L_X, x_variant=models.XVariant.A))
    layout_b, _ = bs.layouts_for_pair(l_dims(), options(models.BraceArrangement.DOUBLE_L_X, x_variant=models.XVariant.B))
    mirrored = [[(-p, q) for p, q in poly] for poly in bs.section_polygons(layout_a)]
    assert [vertex_set(poly) for poly in mirrored] == [vertex_set(poly) for poly in bs.section_polygons(layout_b)]


# ---------- other profile kinds and layers ----------

def test_single_round_and_rect_profiles_are_centred_and_use_two_layers(catalog):
    round_dims, tube = catalog["ROUND"], catalog["TUBE"]
    for dims in (round_dims, tube):
        opts = models.BraceOptions(profile="X", plate_thickness=S)
        layout_a, _ = bs.layouts_for_pair(dims, opts)
        layer_a, layer_b = bs.layer_offsets(layout_a, opts)
        assert layer_a == pytest.approx(layout_a.w_q / 2 + S / 2)
        assert layer_b == pytest.approx(-layer_a)


def test_rect_profile_depth_follows_the_web_orientation(catalog):
    tube = catalog["TUBE"]                    # height 0.100 (depth), width 0.060
    in_plane = bs.layout_section(tube, models.BraceOptions(profile="X", web=models.WebOrientation.IN_PLANE))
    perpendicular = bs.layout_section(tube, models.BraceOptions(profile="X", web=models.WebOrientation.PERPENDICULAR))
    assert (in_plane.w_p, in_plane.w_q) == (pytest.approx(0.100), pytest.approx(0.060))
    assert (perpendicular.w_p, perpendicular.w_q) == (pytest.approx(0.060), pytest.approx(0.100))


# ---------- Cross-Section Rotation (calibration with the Revit family) ----------

def test_member_frame_of_a_diagonal_along_y():
    x_loc, up_loc = bs.revit_member_frame((0.0, 1.0, 0.0))
    assert x_loc == pytest.approx((1.0, 0.0, 0.0))
    assert up_loc == pytest.approx((0.0, 0.0, 1.0))


@pytest.mark.parametrize("opening, rotation", [
    ((+1, +1), 0.0),      # rotation 0: legs toward +X_loc and +up_loc
    ((-1, +1), 90.0),     # a positive rotation turns X_loc toward up_loc
    ((-1, -1), -180.0),   # the result is wrapped into [-180, 180): a half turn is reported as -180
    ((+1, -1), -90.0),
])
def test_rotation_for_l_matches_the_calibrated_family(opening, rotation):
    a = (0.0, 1.0, 0.0)                           # X_loc = +x, up_loc = +z
    direction = bs.v_unit((opening[0], 0.0, opening[1]))
    assert bs.rotation_for_l(a, direction) == pytest.approx(rotation)


def test_rotation_for_depth_is_wrapped_because_the_section_is_symmetric():
    a = (0.0, 1.0, 0.0)
    assert bs.rotation_for_depth(a, (0.0, 0.0, 1.0)) == pytest.approx(0.0)      # depth along up_loc
    assert bs.rotation_for_depth(a, (1.0, 0.0, 0.0)) == pytest.approx(90.0)     # depth along X_loc
    assert bs.rotation_for_depth(a, (0.0, 0.0, -1.0)) == pytest.approx(0.0)     # same section, other sign


# ---------- members of a diagonal ----------

def test_expected_bbox_of_an_l_along_y_is_a_prism_of_its_enveloping_square():
    dims = l_dims()
    start, end = (0.0, 0.0, 3.0), (0.0, 5.0, 3.0)
    centre, size, centroid = bs.expected_geometry(dims, start, end, (0.0, 1.0, 0.0), 0.0)
    assert size == pytest.approx((B, 5.0, B))
    assert centre == pytest.approx((0.0, 2.5, 3.0))
    # the heel (at -X_loc, -up_loc for rotation 0) holds more material: the centroid is on the heel side
    assert centroid[0] < 0 and centroid[2] < 3.0 and centroid[1] == pytest.approx(2.5)


def test_centroid_of_an_l_lies_between_the_heel_and_the_centre_of_the_square():
    # area centroid of an equal angle from the textbook formula: distance from the back of the leg
    # e = (b^2 + b*t - t^2) / (2 * (2b - t)) ... measured from the heel face
    e = (B * B + B * T - T * T) / (2 * (2 * B - T))
    _, _, centroid = bs.expected_geometry(l_dims(), (0, 0, 0), (0, 4.0, 0), (0.0, 1.0, 0.0), 0.0)
    assert centroid[0] == pytest.approx(-B / 2 + e)
    assert centroid[2] == pytest.approx(-B / 2 + e)


def test_expected_bbox_of_a_round_bar_along_y():
    dims = models.ProfileDimensions(height=0.0889, kind=models.PROFILE_KIND_ROUND)
    centre, size, _ = bs.expected_geometry(dims, (1.0, 0.0, 2.0), (1.0, 6.0, 2.0), (0.0, 1.0, 0.0), 0.0)
    assert size == pytest.approx((0.0889, 6.0, 0.0889))
    assert centre == pytest.approx((1.0, 3.0, 2.0))


@pytest.mark.parametrize("side_normal, a_toward_plate_x", [((-1.0, 0.0, 0.0), +1), ((1.0, 0.0, 0.0), -1)])
@pytest.mark.parametrize("flange, sign_p", [(models.FlangeSide.UP, +1), (models.FlangeSide.DOWN, -1)])
def test_single_l_heel_points_to_the_plate_and_the_flange_to_the_chosen_edge(side_normal, a_toward_plate_x,
                                                                              flange, sign_p):
    """End-to-end on a lateral face: the centroid of the angle is displaced from its reference line toward
    the HEEL. Diagonal A is on the outer layer, so its heel (the plate side) points to the inside of the
    building; B is on the inner layer and its heel points outward. Flange UP puts the heel at the upper edge."""
    opts = options(models.BraceArrangement.SINGLE, flange)
    layouts = bs.layouts_for_pair(l_dims(), opts)
    layers = bs.layer_offsets(layouts[0], opts)
    x = 0.0 if side_normal[0] < 0 else 12.0
    diagonals = [((x, 0.0, 0.0), (x, 5.0, 3.0)),              # A: rises along +y
                 ((x, 0.0, 3.0), (x, 5.0, 0.0))]              # B: falls along +y
    for index, (layout, layer, (start, end)) in enumerate(zip(layouts, layers, diagonals)):
        member, = bs.diagonal_members(layout, start, end, side_normal, (0.0, 0.0, 1.0), layer)
        mid = tuple((s + e) / 2 for s, e in zip(member.start, member.end))
        shift = bs.v_sub(member.centroid, mid)
        toward_plate = a_toward_plate_x * (1 if index == 0 else -1)
        assert shift[0] * toward_plate > 0                    # across the plate: A and B opposite
        a = bs.v_unit(bs.v_sub(end, start))
        p = bs.v_unit((0.0, -a[2], a[1]))                     # in-plane, perpendicular to a, pointing up
        assert bs.v_dot(shift, p) * sign_p > 0                # along p: flange UP -> toward +p


# ---------- errors ----------

def test_double_l_needs_an_equal_leg_angle(catalog):
    with pytest.raises(ValueError, match="equal-leg"):
        bs.layout_section(catalog["L_UNEQUAL"], options(models.BraceArrangement.DOUBLE_L_T))


def test_double_l_needs_an_angle_profile(catalog):
    with pytest.raises(ValueError, match="equal-angle"):
        bs.layout_section(catalog["TUBE"], options(models.BraceArrangement.DOUBLE_L_X))


def test_zero_length_diagonal_is_rejected():
    with pytest.raises(ValueError):
        bs.v_unit((0.0, 0.0, 0.0))
