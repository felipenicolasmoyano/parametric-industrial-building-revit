# -*- coding: utf-8 -*-
# Pure geometry of the building: turns BuildingInputs + a profile catalog into the list of
# structural elements. No Revit imports (this layer is meant to be reusable outside Revit).
# Coordinate system:
# x -> transversal (building width)
# y -> longitudinal (building length, i * bay_spacing)
# z -> vertical (height)

import models
import math
import brace_sections as bs

def calculate_frame(inputs: models.BuildingInputs) -> models.FramePoints:
    ang_rad = math.radians(inputs.roof_angle)
    x_left = 0.0
    x_right = inputs.width

    if inputs.roof_type == models.RoofType.GABLE:
        z_column = inputs.eave_height
        z_ridge = inputs.eave_height + (inputs.width / 2) * math.tan(ang_rad)
        return models.FramePoints(
            base_left = (x_left, 0.0),
            top_left = (x_left, z_column),
            base_right = (x_right, 0.0),
            top_right = (x_right, z_column),
            ridge = (inputs.width / 2, z_ridge)
        )
    elif inputs.roof_type == models.RoofType.MONO_PITCH:
        if inputs.low_column_height is None:
            low_column_height = inputs.eave_height - inputs.width * math.tan(ang_rad)
        else:
            low_column_height = inputs.low_column_height
        
        if (inputs.low_side == "left"):
            z_left_col = low_column_height
            z_right_col = inputs.eave_height
        else:
            z_left_col = inputs.eave_height
            z_right_col = low_column_height
        return models.FramePoints(
            base_left = (x_left, 0.0),
            top_left =  (x_left, z_left_col),
            base_right = (x_right, 0.0),
            top_right =  (x_right, z_right_col),
            ridge = None
        )
    elif inputs.roof_type == models.RoofType.FLAT:
        z_column = inputs.eave_height
        return models.FramePoints(
            base_left = (x_left, 0.0),
            top_left =  (x_left, z_column),
            base_right = (x_right, 0.0),
            top_right =  (x_right, z_column),
            ridge = None
        )
    
def generate_building(inputs: models.BuildingInputs,
                 profile_catalog: dict[str, models.ProfileDimensions]) -> models.BuildingGeometry:
    frame = calculate_frame(inputs)
    elements = []
    n_frame = inputs.bay_count + 1 # n bays -> n + 1 frames

    # slope of the first roof plane; used to find the rafter axis below the top face
    if frame.ridge is not None:
        p1, p2 = frame.top_left, frame.ridge
    else:
        p1, p2 = frame.top_left, frame.top_right
    delta_z = abs(p2[1] - p1[1])
    delta_x = abs(p2[0] - p1[0])
    slope_angle = math.atan2(delta_z, delta_x)

    for i in range(n_frame):
        y = i * inputs.bay_spacing
        num = f"{i + 1:02d}"

        # left column
        elements.append(models.StructuralElement(
            mark = f"LZN_CP_{num}",
            kind = "column",
            start = (frame.base_left[0], y, frame.base_left[1]),
            end = (frame.top_left[0], y, frame.top_left[1]),
            profile = inputs.column_profile,
            rotation = 90.0,
            top_offset = 0.0
        ))

        # right column
        elements.append(models.StructuralElement(
            mark = f"LZP_CP_{num}",
            kind = "column",
            start = (frame.base_right[0], y, frame.base_right[1]),
            end = (frame.top_right[0], y, frame.top_right[1]),
            profile = inputs.column_profile,
            rotation = 90.0,
            top_offset = 0.0
        ))

        # beams (rafters)
        if inputs.roof_type == models.RoofType.GABLE:
            elements.append(models.StructuralElement(
                mark = f"CZN_VP_{num}",
                kind = "beam",
                start = (frame.top_left[0], y, frame.top_left[1]),
                end = (frame.ridge[0], y, frame.ridge[1]),
                profile = inputs.beam_profile,
                rotation = 0.0,
                top_offset = 0.0
            ))
            elements.append(models.StructuralElement(
                mark = f"CZP_VP_{num}",
                kind = "beam",
                start = (frame.top_right[0], y, frame.top_right[1]),
                end = (frame.ridge[0], y, frame.ridge[1]),
                profile = inputs.beam_profile,
                rotation = 0.0,
                top_offset = 0.0
            ))
        else: # MONO_PITCH or FLAT: a single beam per frame
            elements.append(models.StructuralElement(
                mark = f"RF0_VP_{num}",
                kind = "beam",
                start = (frame.top_left[0], y, frame.top_left[1]),
                end = (frame.top_right[0], y, frame.top_right[1]),
                profile = inputs.beam_profile,
                rotation = 0.0,
                top_offset = 0.0,
            ))

    if inputs.roof_type == models.RoofType.GABLE:
        peak_height = frame.ridge[1]
    elif inputs.roof_type == models.RoofType.MONO_PITCH:
        peak_height = max(frame.top_left[1], frame.top_right[1])
    else:
        peak_height = frame.top_left[1]

    # --- Girts ---
    beam_height_m = profile_catalog[inputs.beam_profile].height
    girt_sides = [
        ("L", frame.base_left[0], frame.top_left[1]),
        ("R", frame.base_right[0], frame.top_right[1]),
    ]

    side_data = []
    for side_code, x_local, z_top_local in girt_sides:
        top_strut_height = z_top_local - (beam_height_m / 2) / math.cos(slope_angle)
        side_data.append((side_code, x_local, top_strut_height))

    reference_height = max(s[2] for s in side_data)
    reference_step = (reference_height - inputs.base_offset) / inputs.girt_bay_count

    all_girt_heights = set()
    side_levels = {}  # side_code -> [base_offset, girt heights...]: rows of the lateral grid
    for side_code, x_local, top_strut_height in side_data:
        available = top_strut_height - inputs.base_offset
        if math.isclose(top_strut_height, reference_height):
            side_bay_count = inputs.girt_bay_count
        else:
            side_bay_count = max(1, round(available / reference_step))

        segment = models.BracingSegment(
            lower_bound=inputs.base_offset,
            upper_bound=top_strut_height,
            bay_count=side_bay_count,
            upper_needs_element=True
        )
        heights = calculate_bracing_positions([segment])
        side_levels[side_code] = [inputs.base_offset] + heights

        for height_index, height in enumerate(heights, start=1):
            all_girt_heights.add(round(height, 6))
            for bay_index in range(n_frame - 1):
                y_start = bay_index * inputs.bay_spacing
                y_end = (bay_index + 1) * inputs.bay_spacing
                elements.append(models.StructuralElement(
                    mark=f"GRT_{side_code}_{height_index:02d}_{bay_index+1:02d}",
                    kind="girt",
                    start=(x_local, y_start, height),
                    end=(x_local, y_end, height),
                    profile=inputs.girt_profile,
                    rotation=0.0,
                    top_offset=0.0
                ))

    end_bays, middle_bays = _end_and_middle_bays(inputs.bay_count)

    # --- Lateral primary bracing ---
    # The lateral face is a grid: columns = longitudinal bays, rows = the girt levels of
    # that side (base_offset, girt 1, ..., top girt). Every selected bay gets one X (or K)
    # in EVERY row, so a braced bay carries side_bay_count crosses per face, not a single
    # full-height one. Rows come from the girt computation above, so MONO_PITCH faces with
    # different heights keep their own row count.
    if inputs.lateral_bracing_mode == models.LateralBracingMode.END_BAYS:
        lateral_bays = end_bays
    elif inputs.lateral_bracing_mode == models.LateralBracingMode.END_AND_MIDDLE_BAYS:
        lateral_bays = end_bays | middle_bays
    else:
        lateral_bays = set()

    is_k = inputs.lateral_bracing_pattern == models.BracingPattern.K
    lateral_kind = "brace_lateral_k" if is_k else "brace_lateral_x"
    lateral_prefix = "BLK" if is_k else "BLX"
    if lateral_bays:
        lateral_layouts = bs.layouts_for_pair(profile_catalog[inputs.lateral_brace.profile], inputs.lateral_brace)
        layer_a, layer_b = bs.layer_offsets(lateral_layouts[0], inputs.lateral_brace)
        # double-L X crossings: one diagonal stays continuous, the other one is split at the crossing (K is never split)
        lateral_split = None if is_k else _split_diagonal(inputs.lateral_brace, lateral_layouts[0])

    for side_code, x_local, top_strut_height in side_data:
        levels = side_levels[side_code]
        # outward normal of this face: -X on the left face, +X on the right face
        normal_out = (-1.0, 0.0, 0.0) if side_code == "L" else (1.0, 0.0, 0.0)
        for bay_index in sorted(lateral_bays):
            y_start = bay_index * inputs.bay_spacing
            y_end = (bay_index + 1) * inputs.bay_spacing
            for row_index in range(len(levels) - 1):
                z_low = levels[row_index]
                z_high = levels[row_index + 1]
                if is_k:
                    # both diagonals converge at the mid-point of the cell's top edge
                    y_mid = (y_start + y_end) / 2
                    diagonals = [
                        ((x_local, y_start, z_low), (x_local, y_mid, z_high)),
                        ((x_local, y_end, z_low), (x_local, y_mid, z_high)),
                    ]
                else:
                    diagonals = [
                        ((x_local, y_start, z_low), (x_local, y_end, z_high)),
                        ((x_local, y_start, z_high), (x_local, y_end, z_low)),
                    ]
                for diagonal_code, layout, layer, (start, end) in zip(
                        ("A", "B"), lateral_layouts, (layer_a, layer_b), diagonals):
                    mark_base = f"{lateral_prefix}_{side_code}_{bay_index+1:02d}_{row_index+1:02d}_{diagonal_code}"
                    elements.extend(_brace_elements(
                        mark_base, lateral_kind, inputs.lateral_brace.profile, layout,
                        start, end, normal_out, (0.0, 0.0, 1.0), layer,
                        split=(lateral_split == diagonal_code)))

    # --- Roof struts ---
    roof_segment = models.BracingSegment(
        lower_bound=0.0,
        upper_bound=inputs.width,
        bay_count=inputs.roof_strut_bay_count,
        upper_needs_element=False
    )
    roof_x_positions = calculate_bracing_positions([roof_segment])

    for position_index, x_local in enumerate(roof_x_positions, start=1):
        top_z = interpolate_roof_top_z(x_local, frame)
        strut_z = top_z - (beam_height_m / 2) / math.cos(slope_angle)

        for bay_index in range(n_frame - 1):
            y_start = bay_index * inputs.bay_spacing
            y_end = (bay_index + 1) * inputs.bay_spacing
            elements.append(models.StructuralElement(
                mark=f"RST_{position_index:02d}_{bay_index+1:02d}",
                kind="roof_strut",
                start=(x_local, y_start, strut_z),
                end=(x_local, y_end, strut_z),
                profile=inputs.roof_strut_profile,
                rotation=0.0,
                top_offset=0.0
            ))

    # --- Roof primary bracing (always X, cells bounded by roof strut positions) ---
    boundaries = sorted([0.0] + roof_x_positions + [inputs.width])
    cell_count = len(boundaries) - 1
    roof_cells = _select_roof_bracing_cells(
        inputs.roof_bracing_mode, inputs.bay_count, cell_count, end_bays, middle_bays
    )

    if roof_cells:
        roof_layouts = bs.layouts_for_pair(profile_catalog[inputs.roof_brace.profile], inputs.roof_brace)
        roof_layer_a, roof_layer_b = bs.layer_offsets(roof_layouts[0], inputs.roof_brace)
        roof_split = _split_diagonal(inputs.roof_brace, roof_layouts[0])

    for bay_index, cell_index in sorted(roof_cells):
        y_start = bay_index * inputs.bay_spacing
        y_end = (bay_index + 1) * inputs.bay_spacing
        x_left = boundaries[cell_index]
        x_right = boundaries[cell_index + 1]
        z_left = _roof_brace_z(x_left, frame, beam_height_m, slope_angle)
        z_right = _roof_brace_z(x_right, frame, beam_height_m, slope_angle)
        diagonals = [
            ((x_left, y_start, z_left), (x_right, y_end, z_right)),
            ((x_left, y_end, z_left), (x_right, y_start, z_right)),
        ]
        # roof plane of the cell: contains the y axis and the chord left -> right (for a cell that
        # straddles the ridge this is the chord plane); q = its upward normal, "up" = up-slope
        normal_up, up_slope = _roof_cell_frame(x_right - x_left, z_right - z_left)
        for diagonal_code, layout, layer, (start, end) in zip(
                ("A", "B"), roof_layouts, (roof_layer_a, roof_layer_b), diagonals):
            mark_base = f"BRX_{bay_index+1:02d}_{cell_index+1:02d}_{diagonal_code}"
            elements.extend(_brace_elements(
                mark_base, "brace_roof_x", inputs.roof_brace.profile, layout,
                start, end, normal_up, up_slope, layer, split=(roof_split == diagonal_code)))

    # --- Roof purlins ---
    if inputs.roof_purlin_profile:
        elements.extend(_generate_roof_purlins(inputs, frame, profile_catalog, n_frame))

    return models.BuildingGeometry(
        elements = elements,
        total_length = inputs.bay_count * inputs.bay_spacing,
        width = inputs.width,
        peak_height = peak_height,
        slope_angle = slope_angle,
        girt_heights = sorted(all_girt_heights),
        grids = _generate_grids(inputs, roof_x_positions)
    )


def _split_diagonal(options: models.BraceOptions, layout: "bs.SectionLayout"):
    """Code ("A" / "B") of the diagonal that is split at the crossing of an X, or None. Only composite
    (double-L) sections are split: one diagonal stays continuous and the other one is cut in two."""
    if not layout.is_composite:
        return None
    return "B" if options.continuous == models.DiagonalChoice.A else "A"


GRID_EXTENSION = 2.0    # m the grid lines extend beyond the building at each end


def grid_letters(index: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA, 27 -> AB, ... (spreadsheet-column style)."""
    letters = ""
    index += 1
    while index > 0:
        index, remainder = divmod(index - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


def grid_letters_index(name: str):
    """Inverse of grid_letters; None when `name` is not a sequence of capital letters."""
    if not name or not name.isalpha() or not name.isupper() or not name.isascii():
        return None
    index = 0
    for char in name:
        index = index * 26 + (ord(char) - ord("A") + 1)
    return index - 1


def _generate_grids(inputs: models.BuildingInputs, roof_x_positions: list) -> list:
    """Grid lines of the structural axes. Transversal axes (one per frame, running along x) take letters;
    longitudinal axes (column lines and roof strut lines, running along y) take numbers. The chosen
    corner (plan view, +Y up) decides where A and 1 sit and in which direction the sequences grow."""
    length = inputs.bay_count * inputs.bay_spacing
    from_top = inputs.grid_corner in (models.GridCorner.TOP_LEFT, models.GridCorner.TOP_RIGHT)
    from_right = inputs.grid_corner in (models.GridCorner.BOTTOM_RIGHT, models.GridCorner.TOP_RIGHT)

    y_positions = [i * inputs.bay_spacing for i in range(inputs.bay_count + 1)]
    x_positions = sorted({round(x, 9) for x in [0.0, inputs.width] + list(roof_x_positions)})
    if from_top:
        y_positions.reverse()
    if from_right:
        x_positions.reverse()

    grids = []
    for index, y in enumerate(y_positions):
        grids.append(models.GridLine(
            name=grid_letters(index), kind="transversal", index=index,
            start=(-GRID_EXTENSION, y), end=(inputs.width + GRID_EXTENSION, y)))
    for index, x in enumerate(x_positions):
        grids.append(models.GridLine(
            name=str(index + 1), kind="longitudinal", index=index,
            start=(x, -GRID_EXTENSION), end=(x, length + GRID_EXTENSION)))
    return grids


def resolve_grid_names(grids: list, existing_names) -> tuple:
    """Renames the planned grids so they do not clash with grids already in the project. When a series
    (letters or numbers) has a name that already exists, the whole series continues after the highest
    existing name of that kind (A..E planned, C exists as highest -> D..H). Returns (grids, notes);
    `grids` are new GridLine objects, `notes` are messages for the user."""
    existing = set(existing_names)
    notes = []
    result = []
    for kind, label in (("transversal", "letter"), ("longitudinal", "number")):
        series = sorted((g for g in grids if g.kind == kind), key=lambda g: g.index)
        if not series:
            continue
        planned = {g.name for g in series}
        clashes = sorted(planned & existing)
        start = 0
        if clashes:
            if kind == "transversal":
                used = [grid_letters_index(n) for n in existing]
            else:
                used = [int(n) - 1 for n in existing if n.isdigit()]
            used = [u for u in used if u is not None]
            start = (max(used) + 1) if used else 0
        for g in series:
            name = grid_letters(start + g.index) if kind == "transversal" else str(start + g.index + 1)
            result.append(models.GridLine(name=name, kind=g.kind, index=g.index, start=g.start, end=g.end))
        if clashes:
            notes.append("The project already had grid {} {}; the new {} series continues as {} to {} "
                         "(instead of {} to {}).".format(
                             label + ("s" if len(clashes) > 1 else ""), ", ".join(clashes), label,
                             series_name(kind, start), series_name(kind, start + len(series) - 1),
                             series[0].name, series[-1].name))
    return result, notes


def series_name(kind: str, index: int) -> str:
    return grid_letters(index) if kind == "transversal" else str(index + 1)


def _brace_elements(mark_base: str, kind: str, profile: str, layout: "bs.SectionLayout",
                    start: tuple, end: tuple, normal_out: tuple, up_ref: tuple,
                    layer: float, split: bool = False) -> list[models.StructuralElement]:
    """Elements that realise one diagonal: one for a single section, two for a double-L section
    (marks get the piece number appended: ..._A1, ..._A2). A split diagonal is cut at its mid-point
    (the crossing of the X) and every piece gets 'a' / 'b' appended: ..._B1a, ..._B1b."""
    split_at = tuple((u + v) / 2 for u, v in zip(start, end)) if split else None
    elements = []
    for member in bs.diagonal_members(layout, start, end, normal_out, up_ref, layer, split_at):
        elements.append(models.StructuralElement(
            mark=mark_base + member.suffix,
            kind=kind,
            start=member.start,
            end=member.end,
            profile=profile,
            rotation=member.rotation,
            top_offset=0.0,
            section_center=member.center,
            bbox_size=member.bbox_size,
            centroid=member.centroid,
        ))
    return elements


def _roof_cell_frame(chord_dx: float, chord_dz: float) -> tuple[tuple, tuple]:
    """(upward normal, in-plane up-slope direction) of the roof plane that contains the y axis and
    the chord (chord_dx, 0, chord_dz) of a roof cell. On a flat roof up-slope is +X by convention."""
    normal_up = bs.v_unit((-chord_dz, 0.0, chord_dx))
    z_axis = (0.0, 0.0, 1.0)
    in_plane = bs.v_sub(z_axis, bs.v_mul(normal_up, bs.v_dot(z_axis, normal_up)))
    if bs.v_len(in_plane) < 1e-9:
        return normal_up, (1.0, 0.0, 0.0)
    return normal_up, bs.v_unit(in_plane)


def _generate_roof_purlins(inputs: models.BuildingInputs, frame: models.FramePoints,
                           profile_catalog: dict[str, models.ProfileDimensions],
                           n_frame: int) -> list[models.StructuralElement]:
    """Roof purlins: members along y, parallel to the roof plane, sitting on top of the rafters.

    Conventions (all lengths in m, local coordinates, same as the rest of this module):
      - Positions are measured ALONG the slope, from the point where the vertical plane of the
        column's outer face meets the rafter's top line (s = 0 is the frame node on the column axis).
      - The purlin section is the rectangle D (depth, perpendicular to the roof plane) x B (width,
        along the slope). Offsets refer to the outer edge of that rectangle.
      - The reference line is the TOP-centre of the rectangle: rafter top face + D along the normal.
      - Cross-Section Rotation = slope angle, positive when the +x side rises (calibrated on the
        real family: rotation 0 -> web on -x; rotation +20 deg -> +x side goes up). The web side
        is chosen by adding 180 deg when the web must be on the +x side.
      - Extent in y: outer face of the first beam to outer face of the last beam (+/- b/2).
    """
    purlin = profile_catalog[inputs.roof_purlin_profile]
    depth, width = purlin.height, purlin.width                   # D, B
    if depth <= 0 or width <= 0:
        raise ValueError("The purlin profile needs a valid depth (D) and width (B).")
    column_depth = profile_catalog[inputs.column_profile].height  # h, along the frame axis (x)
    beam_width = profile_catalog[inputs.beam_profile].width        # b, along y
    y_start = -beam_width / 2
    y_end = (n_frame - 1) * inputs.bay_spacing + beam_width / 2

    # (start point, end point, start is on a column, end is on a column, mark code), x increasing
    if frame.ridge is not None:
        planes = [
            (frame.top_left, frame.ridge, True, False, "IZ"),
            (frame.ridge, frame.top_right, False, True, "DE"),
        ]
    else:
        planes = [(frame.top_left, frame.top_right, True, True, "")]

    web_low = inputs.roof_purlin_web == models.PurlinWebSide.LOW
    elements = []
    for (p_start, p_end, start_on_column, end_on_column, plane_code) in planes:
        dx = p_end[0] - p_start[0]
        dz = p_end[1] - p_start[1]
        slope_length = math.hypot(dx, dz)
        cos_t = dx / slope_length
        sin_t = dz / slope_length
        theta_deg = math.degrees(math.atan2(dz, dx))
        flat = abs(theta_deg) < 1e-9

        # slope coordinate of the first / last purlin centre
        face_shift = (column_depth / 2) / cos_t   # column outer face, projected along the slope
        if start_on_column:
            first = -face_shift + inputs.roof_purlin_edge_offset + width / 2
        else:
            first = inputs.roof_purlin_ridge_offset + width / 2
        if end_on_column:
            last = slope_length + face_shift - inputs.roof_purlin_edge_offset - width / 2
        else:
            last = slope_length - inputs.roof_purlin_ridge_offset - width / 2

        span = last - first
        if span < -1e-9:
            raise ValueError(
                "The roof purlins do not fit on the roof plane: the offsets plus the profile "
                "width exceed the available length."
            )
        if span <= 1e-9:
            centers = [first]
        else:
            spaces = max(1, math.ceil(span / inputs.roof_purlin_max_spacing - 1e-9))
            centers = [first + span * k / spaces for k in range(spaces + 1)]

        # web side -> Cross-Section Rotation. rotation 0 puts the web on -x;
        # on a slope rising toward +x the low side is -x (and the opposite when it falls).
        if flat:
            rotation = 0.0
        else:
            rising = theta_deg > 0
            web_on_minus_x = (web_low == rising)
            rotation = theta_deg
            if not web_on_minus_x:
                rotation = theta_deg - 180.0 if theta_deg > 0 else theta_deg + 180.0

        normal_x, normal_z = -sin_t, cos_t
        for index, s_center in enumerate(centers, start=1):
            base_x = p_start[0] + s_center * cos_t       # on the rafter's top line
            base_z = p_start[1] + s_center * sin_t
            ref_x = base_x + depth * normal_x              # top-centre of the section rectangle
            ref_z = base_z + depth * normal_z
            mid_x = base_x + (depth / 2) * normal_x       # centre of the section rectangle
            mid_z = base_z + (depth / 2) * normal_z
            mark = "RPU_{}{}{:02d}".format(plane_code, "_" if plane_code else "", index)
            elements.append(models.StructuralElement(
                mark=mark,
                kind="roof_purlin",
                start=(ref_x, y_start, ref_z),
                end=(ref_x, y_end, ref_z),
                profile=inputs.roof_purlin_profile,
                rotation=rotation,
                top_offset=0.0,
                section_center=(mid_x, (y_start + y_end) / 2, mid_z),
            ))
    return elements


def calculate_bracing_positions(segments: list[models.BracingSegment]) -> list[float]:
    """Returns the local positions where bracing elements (girts or roof struts)
    must be placed, dividing each segment into equal bays."""
    positions = []
    for segment in segments:
        step = (segment.upper_bound - segment.lower_bound) / segment.bay_count
        position_count = segment.bay_count if segment.upper_needs_element else segment.bay_count - 1
        for k in range(1, position_count + 1):
            positions.append(segment.lower_bound + k * step)
    return positions

def interpolate_roof_top_z(x_local: float, frame: models.FramePoints) -> float:
    """Returns the local z of the beam's TOP face at a given local x,
    handling the ridge break for GABLE."""
    if frame.ridge is not None and x_local <= frame.ridge[0]:
        p1, p2 = frame.top_left, frame.ridge
    elif frame.ridge is not None:
        p1, p2 = frame.ridge, frame.top_right
    else:
        p1, p2 = frame.top_left, frame.top_right

    t = (x_local - p1[0]) / (p2[0] - p1[0])
    return p1[1] + t * (p2[1] - p1[1])

def _end_and_middle_bays(bay_count: int) -> tuple[set[int], set[int]]:
    """bay_index runs from 0 to bay_count-1. Returns (end bays, middle bays).
    End bays = first and last bay (they coincide when bay_count == 1; the set handles it).
    Middle bays = the central bay if bay_count is odd, the two central bays if it is even."""
    end_bays = {0, bay_count - 1}
    if bay_count % 2 == 1:
        middle_bays = {(bay_count - 1) // 2}
    else:
        middle_bays = {bay_count // 2 - 1, bay_count // 2}
    return end_bays, middle_bays

def _select_roof_bracing_cells(mode: models.RoofBracingMode, bay_count: int, cell_count: int,
                               end_bays: set[int], middle_bays: set[int]) -> set[tuple[int, int]]:
    """Returns the set of (bay_index, cell_index) pairs that get an X brace on the roof."""
    if mode == models.RoofBracingMode.NONE:
        return set()

    all_bays = set(range(bay_count))
    all_cells = set(range(cell_count))
    edge_cells = {0, cell_count - 1}

    if mode == models.RoofBracingMode.ALL_BAYS:
        full_bays = all_bays
    elif mode in (models.RoofBracingMode.END_AND_MIDDLE_BAYS,
                  models.RoofBracingMode.END_AND_MIDDLE_BAYS_PLUS_BORDERS):
        full_bays = end_bays | middle_bays
    else:
        full_bays = end_bays

    with_edges = mode in (models.RoofBracingMode.END_BAYS_PLUS_BORDERS,
                          models.RoofBracingMode.END_AND_MIDDLE_BAYS_PLUS_BORDERS)

    cells = set()
    for bay_index in all_bays:
        if bay_index in full_bays:
            selected_cells = all_cells
        elif with_edges:
            selected_cells = edge_cells
        else:
            continue
        cells.update((bay_index, cell_index) for cell_index in selected_cells)
    return cells

def _roof_brace_z(x_local: float, frame: models.FramePoints,
                  beam_height_m: float, slope_angle: float) -> float:
    """Same z criterion as roof struts: beam top face minus half the beam height."""
    top_z = interpolate_roof_top_z(x_local, frame)
    return top_z - (beam_height_m / 2) / math.cos(slope_angle)