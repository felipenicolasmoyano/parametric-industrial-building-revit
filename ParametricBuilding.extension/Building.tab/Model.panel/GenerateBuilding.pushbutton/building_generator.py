# -*- coding: utf-8 -*-
# Pure geometry of the building: turns BuildingInputs + a profile catalog into the list of
# structural elements. No Revit imports (this layer is meant to be reusable outside Revit).
# Coordinate system:
# x -> transversal (building width)
# y -> longitudinal (building length, i * separacion)
# z -> vertical (height)

import models
import math
import brace_sections as bs

def cal_frame(inputs: models.BuildingInputs) -> models.PorticoPoints:
    ang_rad = math.radians(inputs.angulo)
    x_izq = 0.0
    x_der = inputs.ancho

    if inputs.roof_type == models.RoofType.DOS_AGUAS:
        z_col = inputs.alto
        z_cumbrera = inputs.alto + (inputs.ancho / 2) * math.tan(ang_rad)
        return models.PorticoPoints(
            base_izq = (x_izq, 0.0),
            top_izq = (x_izq, z_col),
            base_der = (x_der, 0.0),
            top_der = (x_der, z_col),
            cumbrera = (inputs.ancho / 2, z_cumbrera)
        )
    elif inputs.roof_type == models.RoofType.UNA_AGUA:
        if inputs.alto_secundario is None:
            alto_secundario = inputs.alto - inputs.ancho * math.tan(ang_rad)
        else:
            alto_secundario = inputs.alto_secundario
        
        if (inputs.lado_bajo == "izq"):
            z_izq = alto_secundario
            z_der = inputs.alto
        else:
            z_izq = inputs.alto
            z_der = alto_secundario
        return models.PorticoPoints(
            base_izq = (x_izq, 0.0),
            top_izq =  (x_izq, z_izq),
            base_der = (x_der, 0.0),
            top_der =  (x_der, z_der),
            cumbrera = None
        )
    elif inputs.roof_type == models.RoofType.PLANO:
        z_col = inputs.alto
        return models.PorticoPoints(
            base_izq = (x_izq, 0.0),
            top_izq =  (x_izq, z_col),
            base_der = (x_der, 0.0),
            top_der =  (x_der, z_col),
            cumbrera = None
        )
    
def generar_nave(inputs: models.BuildingInputs,
                 profile_catalog: dict[str, models.ProfileDimensions]) -> models.NaveGeometria:
    portico = cal_frame(inputs)
    elementos = []
    n_frame = inputs.n_modulos + 1 # n bays -> n + 1 frames

    # slope of the first roof plane; used to find the rafter axis below the top face
    if portico.cumbrera is not None:
        p1, p2 = portico.top_izq, portico.cumbrera
    else:
        p1, p2 = portico.top_izq, portico.top_der
    delta_z = abs(p2[1] - p1[1])
    delta_x = abs(p2[0] - p1[0])
    angulo_offset = math.atan2(delta_z, delta_x)

    for i in range(n_frame):
        y = i * inputs.separacion
        num = f"{i + 1:02d}"

        # left column
        elementos.append(models.ElementoEstructural(
            marca = f"LZN_CP_{num}",
            tipo = "columna",
            punto_inicio = (portico.base_izq[0], y, portico.base_izq[1]),
            punto_fin = (portico.top_izq[0], y, portico.top_izq[1]),
            perfil = inputs.perfil_columna,
            rotacion = 90.0,
            top_offset = 0.0
        ))

        # right column
        elementos.append(models.ElementoEstructural(
            marca = f"LZP_CP_{num}",
            tipo = "columna",
            punto_inicio = (portico.base_der[0], y, portico.base_der[1]),
            punto_fin = (portico.top_der[0], y, portico.top_der[1]),
            perfil = inputs.perfil_columna,
            rotacion = 90.0,
            top_offset = 0.0
        ))

        # beams (rafters)
        if inputs.roof_type == models.RoofType.DOS_AGUAS:
            elementos.append(models.ElementoEstructural(
                marca = f"CZN_VP_{num}",
                tipo = "viga",
                punto_inicio = (portico.top_izq[0], y, portico.top_izq[1]),
                punto_fin = (portico.cumbrera[0], y, portico.cumbrera[1]),
                perfil = inputs.perfil_viga,
                rotacion = 0.0,
                top_offset = 0.0
            ))
            elementos.append(models.ElementoEstructural(
                marca = f"CZP_VP_{num}",
                tipo = "viga",
                punto_inicio = (portico.top_der[0], y, portico.top_der[1]),
                punto_fin = (portico.cumbrera[0], y, portico.cumbrera[1]),
                perfil = inputs.perfil_viga,
                rotacion = 0.0,
                top_offset = 0.0
            ))
        else: # UNA_AGUA or PLANO: a single beam per frame
            elementos.append(models.ElementoEstructural(
                marca = f"RF0_VP_{num}",
                tipo = "viga",
                punto_inicio = (portico.top_izq[0], y, portico.top_izq[1]),
                punto_fin = (portico.top_der[0], y, portico.top_der[1]),
                perfil = inputs.perfil_viga,
                rotacion = 0.0,
                top_offset = 0.0,
            ))

    if inputs.roof_type == models.RoofType.DOS_AGUAS:
        alto_max = portico.cumbrera[1]
    elif inputs.roof_type == models.RoofType.UNA_AGUA:
        alto_max = max(portico.top_izq[1], portico.top_der[1])
    else:
        alto_max = portico.top_izq[1]

    # --- Girts ---
    beam_height_m = profile_catalog[inputs.perfil_viga].height
    girt_sides = [
        ("L", portico.base_izq[0], portico.top_izq[1]),
        ("R", portico.base_der[0], portico.top_der[1]),
    ]

    side_data = []
    for side_code, x_local, z_top_local in girt_sides:
        top_strut_height = z_top_local - (beam_height_m / 2) / math.cos(angulo_offset)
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
                y_start = bay_index * inputs.separacion
                y_end = (bay_index + 1) * inputs.separacion
                elementos.append(models.ElementoEstructural(
                    marca=f"GRT_{side_code}_{height_index:02d}_{bay_index+1:02d}",
                    tipo="girt",
                    punto_inicio=(x_local, y_start, height),
                    punto_fin=(x_local, y_end, height),
                    perfil=inputs.girt_profile,
                    rotacion=0.0,
                    top_offset=0.0
                ))

    end_bays, middle_bays = _extremos_e_intermedios(inputs.n_modulos)

    # --- Lateral primary bracing ---
    # The lateral face is a grid: columns = longitudinal bays, rows = the girt levels of
    # that side (base_offset, girt 1, ..., top girt). Every selected bay gets one X (or K)
    # in EVERY row, so a braced bay carries side_bay_count crosses per face, not a single
    # full-height one. Rows come from the girt computation above, so UNA_AGUA faces with
    # different heights keep their own row count.
    if inputs.lateral_bracing_mode == models.LateralBracingMode.EXTREMOS:
        lateral_bays = end_bays
    elif inputs.lateral_bracing_mode == models.LateralBracingMode.EXTREMOS_INTERMEDIA:
        lateral_bays = end_bays | middle_bays
    else:
        lateral_bays = set()

    is_k = inputs.lateral_bracing_pattern == models.BracingPattern.K
    lateral_tipo = "brace_lateral_k" if is_k else "brace_lateral_x"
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
            y_start = bay_index * inputs.separacion
            y_end = (bay_index + 1) * inputs.separacion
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
                    marca_base = f"{lateral_prefix}_{side_code}_{bay_index+1:02d}_{row_index+1:02d}_{diagonal_code}"
                    elementos.extend(_brace_elements(
                        marca_base, lateral_tipo, inputs.lateral_brace.profile, layout,
                        start, end, normal_out, (0.0, 0.0, 1.0), layer,
                        split=(lateral_split == diagonal_code)))

    # --- Roof struts ---
    roof_segment = models.BracingSegment(
        lower_bound=0.0,
        upper_bound=inputs.ancho,
        bay_count=inputs.roof_strut_bay_count,
        upper_needs_element=False
    )
    roof_x_positions = calculate_bracing_positions([roof_segment])

    for position_index, x_local in enumerate(roof_x_positions, start=1):
        top_z = interpolate_roof_top_z(x_local, portico)
        strut_z = top_z - (beam_height_m / 2) / math.cos(angulo_offset)

        for bay_index in range(n_frame - 1):
            y_start = bay_index * inputs.separacion
            y_end = (bay_index + 1) * inputs.separacion
            elementos.append(models.ElementoEstructural(
                marca=f"RST_{position_index:02d}_{bay_index+1:02d}",
                tipo="roof_strut",
                punto_inicio=(x_local, y_start, strut_z),
                punto_fin=(x_local, y_end, strut_z),
                perfil=inputs.roof_strut_profile,
                rotacion=0.0,
                top_offset=0.0
            ))

    # --- Roof primary bracing (always X, cells bounded by roof strut positions) ---
    boundaries = sorted([0.0] + roof_x_positions + [inputs.ancho])
    cell_count = len(boundaries) - 1
    roof_cells = _select_roof_bracing_cells(
        inputs.roof_bracing_mode, inputs.n_modulos, cell_count, end_bays, middle_bays
    )

    if roof_cells:
        roof_layouts = bs.layouts_for_pair(profile_catalog[inputs.roof_brace.profile], inputs.roof_brace)
        roof_layer_a, roof_layer_b = bs.layer_offsets(roof_layouts[0], inputs.roof_brace)
        roof_split = _split_diagonal(inputs.roof_brace, roof_layouts[0])

    for bay_index, cell_index in sorted(roof_cells):
        y_start = bay_index * inputs.separacion
        y_end = (bay_index + 1) * inputs.separacion
        x_left = boundaries[cell_index]
        x_right = boundaries[cell_index + 1]
        z_left = _roof_brace_z(x_left, portico, beam_height_m, angulo_offset)
        z_right = _roof_brace_z(x_right, portico, beam_height_m, angulo_offset)
        diagonals = [
            ((x_left, y_start, z_left), (x_right, y_end, z_right)),
            ((x_left, y_end, z_left), (x_right, y_start, z_right)),
        ]
        # roof plane of the cell: contains the y axis and the chord left -> right (for a cell that
        # straddles the ridge this is the chord plane); q = its upward normal, "up" = up-slope
        normal_up, up_slope = _roof_cell_frame(x_right - x_left, z_right - z_left)
        for diagonal_code, layout, layer, (start, end) in zip(
                ("A", "B"), roof_layouts, (roof_layer_a, roof_layer_b), diagonals):
            marca_base = f"BRX_{bay_index+1:02d}_{cell_index+1:02d}_{diagonal_code}"
            elementos.extend(_brace_elements(
                marca_base, "brace_roof_x", inputs.roof_brace.profile, layout,
                start, end, normal_up, up_slope, layer, split=(roof_split == diagonal_code)))

    # --- Roof purlins ---
    if inputs.roof_purlin_profile:
        elementos.extend(_generate_roof_purlins(inputs, portico, profile_catalog, n_frame))

    return models.NaveGeometria(
        elementos = elementos,
        longitud_total = inputs.n_modulos * inputs.separacion,
        ancho = inputs.ancho,
        alto = alto_max,
        angulo_offset = angulo_offset,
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
    length = inputs.n_modulos * inputs.separacion
    from_top = inputs.grid_corner in (models.GridCorner.TOP_LEFT, models.GridCorner.TOP_RIGHT)
    from_right = inputs.grid_corner in (models.GridCorner.BOTTOM_RIGHT, models.GridCorner.TOP_RIGHT)

    y_positions = [i * inputs.separacion for i in range(inputs.n_modulos + 1)]
    x_positions = sorted({round(x, 9) for x in [0.0, inputs.ancho] + list(roof_x_positions)})
    if from_top:
        y_positions.reverse()
    if from_right:
        x_positions.reverse()

    grids = []
    for index, y in enumerate(y_positions):
        grids.append(models.GridLine(
            name=grid_letters(index), kind="transversal", index=index,
            start=(-GRID_EXTENSION, y), end=(inputs.ancho + GRID_EXTENSION, y)))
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


def _brace_elements(marca_base: str, tipo: str, profile: str, layout: "bs.SectionLayout",
                    start: tuple, end: tuple, normal_out: tuple, up_ref: tuple,
                    layer: float, split: bool = False) -> list[models.ElementoEstructural]:
    """Elements that realise one diagonal: one for a single section, two for a double-L section
    (marks get the piece number appended: ..._A1, ..._A2). A split diagonal is cut at its mid-point
    (the crossing of the X) and every piece gets 'a' / 'b' appended: ..._B1a, ..._B1b."""
    split_at = tuple((u + v) / 2 for u, v in zip(start, end)) if split else None
    elements = []
    for member in bs.diagonal_members(layout, start, end, normal_out, up_ref, layer, split_at):
        elements.append(models.ElementoEstructural(
            marca=marca_base + member.suffix,
            tipo=tipo,
            punto_inicio=member.start,
            punto_fin=member.end,
            perfil=profile,
            rotacion=member.rotation,
            top_offset=0.0,
            centro_seccion=member.center,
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


def _generate_roof_purlins(inputs: models.BuildingInputs, portico: models.PorticoPoints,
                           profile_catalog: dict[str, models.ProfileDimensions],
                           n_frame: int) -> list[models.ElementoEstructural]:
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
    column_depth = profile_catalog[inputs.perfil_columna].height  # h, along the frame axis (x)
    beam_width = profile_catalog[inputs.perfil_viga].width        # b, along y
    y_start = -beam_width / 2
    y_end = (n_frame - 1) * inputs.separacion + beam_width / 2

    # (start point, end point, start is on a column, end is on a column, marca code), x increasing
    if portico.cumbrera is not None:
        planes = [
            (portico.top_izq, portico.cumbrera, True, False, "IZ"),
            (portico.cumbrera, portico.top_der, False, True, "DE"),
        ]
    else:
        planes = [(portico.top_izq, portico.top_der, True, True, "")]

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
            marca = "RPU_{}{}{:02d}".format(plane_code, "_" if plane_code else "", index)
            elements.append(models.ElementoEstructural(
                marca=marca,
                tipo="roof_purlin",
                punto_inicio=(ref_x, y_start, ref_z),
                punto_fin=(ref_x, y_end, ref_z),
                perfil=inputs.roof_purlin_profile,
                rotacion=rotation,
                top_offset=0.0,
                centro_seccion=(mid_x, (y_start + y_end) / 2, mid_z),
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

def interpolate_roof_top_z(x_local: float, portico: models.PorticoPoints) -> float:
    """Returns the local z of the beam's TOP face at a given local x,
    handling the ridge break for DOS_AGUAS."""
    if portico.cumbrera is not None and x_local <= portico.cumbrera[0]:
        p1, p2 = portico.top_izq, portico.cumbrera
    elif portico.cumbrera is not None:
        p1, p2 = portico.cumbrera, portico.top_der
    else:
        p1, p2 = portico.top_izq, portico.top_der

    t = (x_local - p1[0]) / (p2[0] - p1[0])
    return p1[1] + t * (p2[1] - p1[1])

def _extremos_e_intermedios(n_modulos: int) -> tuple[set[int], set[int]]:
    """bay_index runs from 0 to n_modulos-1. Returns (end bays, middle bays).
    End bays = first and last bay (they coincide when n_modulos == 1; the set handles it).
    Middle bays = the central bay if n_modulos is odd, the two central bays if it is even."""
    extremos = {0, n_modulos - 1}
    if n_modulos % 2 == 1:
        intermedios = {(n_modulos - 1) // 2}
    else:
        intermedios = {n_modulos // 2 - 1, n_modulos // 2}
    return extremos, intermedios

def _select_roof_bracing_cells(mode: models.RoofBracingMode, n_modulos: int, cell_count: int,
                               end_bays: set[int], middle_bays: set[int]) -> set[tuple[int, int]]:
    """Returns the set of (bay_index, cell_index) pairs that get an X brace on the roof."""
    if mode == models.RoofBracingMode.NONE:
        return set()

    all_bays = set(range(n_modulos))
    all_cells = set(range(cell_count))
    edge_cells = {0, cell_count - 1}

    if mode == models.RoofBracingMode.TODOS:
        full_bays = all_bays
    elif mode in (models.RoofBracingMode.EXTREMOS_CENTRAL,
                  models.RoofBracingMode.EXTREMOS_CENTRAL_BORDES):
        full_bays = end_bays | middle_bays
    else:
        full_bays = end_bays

    with_edges = mode in (models.RoofBracingMode.EXTREMOS_BORDES,
                          models.RoofBracingMode.EXTREMOS_CENTRAL_BORDES)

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

def _roof_brace_z(x_local: float, portico: models.PorticoPoints,
                  beam_height_m: float, angulo_offset: float) -> float:
    """Same z criterion as roof struts: beam top face minus half the beam height."""
    top_z = interpolate_roof_top_z(x_local, portico)
    return top_z - (beam_height_m / 2) / math.cos(angulo_offset)