# -*- coding: utf-8 -*-
# The only file that talks to the Revit API.
# Takes a NaveGeometria and materialises its elements in the model.

import clr
clr.AddReference('RevitAPI')
from Autodesk.Revit.DB import *
from Autodesk.Revit.DB.Structure import StructuralType, StructuralFramingUtils
from pyrevit import revit, DB
import math

import models
import building_generator
from models import m_to_ft, ft_to_m

# Section-height parameter, by the prefix of the profile type name

SECTION_HEIGHT_PARAM = {
    'W'     : 'Height',
    'HEB'   : 'h',
    'HEA'   : 'h',
    'HEM'   : 'h',
    'IPE'   : 'h',
    'IPN'   : 'h',
    'UPN'   : 'h',
    'UPE'   : 'h'
}

# Flange-width parameter, by prefix (the purlin family uses D / B, angles use Width / Height)
SECTION_WIDTH_PARAM = {
    'W'     : 'bf'
}
DEFAULT_WIDTH_PARAM = 'b'

# Fallbacks tried, in order, when the preferred parameter does not exist in a family
HEIGHT_PARAM_FALLBACKS = ['h', 'Height', 'D', 'd', 'Depth', 'H']
WIDTH_PARAM_FALLBACKS = ['b', 'bf', 'Width', 'B', 'w']

# Tolerance (m) of the diagnostic check that compares Revit's bounding boxes with the generator
PLACEMENT_CHECK_TOLERANCE_M = 0.010

# Helpers

def _get_height_param_name(type_name: str) -> str:
    """Height parameter name for a profile, from the prefix of its type name."""
    for prefix, param in SECTION_HEIGHT_PARAM.items():
        if type_name.upper().startswith(prefix):
            return param
    return 'h'

def _get_width_param_name(type_name: str) -> str:
    """Width parameter name for a profile, from the prefix of its type name."""
    for prefix, param in SECTION_WIDTH_PARAM.items():
        if type_name.upper().startswith(prefix):
            return param
    return DEFAULT_WIDTH_PARAM

def _read_param_ft(family_symbol, param_name: str) -> float:
    param = family_symbol.LookupParameter(param_name)
    if param is None:
        raise ValueError(f"Parameter '{param_name}' not found in {family_symbol.Name}")
    return param.AsDouble()

def _read_first_param_ft(family_symbol, names: list) -> float:
    """Value (feet) of the first parameter in `names` that the type has."""
    for name in names:
        param = family_symbol.LookupParameter(name)
        if param is not None:
            return param.AsDouble()
    raise ValueError("None of the parameters {} was found in '{}'.".format(names, family_symbol.Name))

def _profile_kind(family_symbol) -> str:
    """models.PROFILE_KIND_* of a type, from its family name."""
    family_name = family_symbol.Family.Name or ""
    lowered = family_name.lower()
    if family_name == models.BRACE_L_FAMILY_NAME or "equal angle" in lowered:
        return models.PROFILE_KIND_L
    if family_name == models.BRACE_ROUND_FAMILY_NAME or "round" in lowered:
        return models.PROFILE_KIND_ROUND
    return models.PROFILE_KIND_RECT

def _get_profile_dimensions(family_symbol) -> models.ProfileDimensions:
    """Height and width of the section, in metres, read from the real family.
    Purlin family: D (depth) / B (width). Equal angles: Height / Width / thickness.
    Round: Diameter. Everything else: h / b (or 'Height' / 'bf' for W profiles)."""
    if family_symbol.Family.Name == models.ROOF_PURLIN_FAMILY_NAME:
        return models.ProfileDimensions(
            height=ft_to_m(_read_param_ft(family_symbol, 'D')),
            width=ft_to_m(_read_param_ft(family_symbol, 'B')),
        )
    kind = _profile_kind(family_symbol)
    if kind == models.PROFILE_KIND_ROUND:
        diameter = ft_to_m(_read_first_param_ft(family_symbol, ['Diameter', 'd', 'D']))
        return models.ProfileDimensions(height=diameter, width=diameter, kind=kind)
    if kind == models.PROFILE_KIND_L:
        thicknesses = []
        for name in ('Flange Thickness', 'Web Thickness'):
            param = family_symbol.LookupParameter(name)
            if param is not None:
                thicknesses.append(ft_to_m(param.AsDouble()))
        return models.ProfileDimensions(
            height=ft_to_m(_read_param_ft(family_symbol, 'Height')),
            width=ft_to_m(_read_param_ft(family_symbol, 'Width')),
            kind=kind,
            thickness=max(thicknesses) if thicknesses else 0.0,
        )
    height_names = [_get_height_param_name(family_symbol.Name)] + HEIGHT_PARAM_FALLBACKS
    width_names = [_get_width_param_name(family_symbol.Name)] + WIDTH_PARAM_FALLBACKS
    return models.ProfileDimensions(
        height=ft_to_m(_read_first_param_ft(family_symbol, height_names)),
        width=ft_to_m(_read_first_param_ft(family_symbol, width_names)),
    )

def _find_symbol(doc, profile_name: str, category):
    """
    Finds a FamilySymbol by name in the document.
    Raises a clear error if it does not exist, so nothing fails silently.
    """
    collector = FilteredElementCollector(doc)\
        .OfClass(FamilySymbol)\
        .OfCategory(category)
    for symbol in collector:
        if symbol.Name == profile_name:
            return symbol
    raise ValueError(f"Profile '{profile_name}' not found in the project. Check that it is loaded.")

def _set_beam_justification(beam, z_justification=0):
    """
    Standard justification parameters for a beam, girt or brace.
    XZ Justification = Uniform
    Y Justification = Center (always)
    Z Justification = configurable: 0 = Top (beams), 1 = Center (girts, struts, braces)
    Y / Z offsets = 0.0
    """
    beam.get_Parameter(BuiltInParameter.YZ_JUSTIFICATION).Set(0)    # Uniform
    beam.get_Parameter(BuiltInParameter.Y_JUSTIFICATION).Set(1)     # Center
    beam.get_Parameter(BuiltInParameter.Z_JUSTIFICATION).Set(z_justification)
    beam.get_Parameter(BuiltInParameter.Y_OFFSET_VALUE).Set(0.0)
    beam.get_Parameter(BuiltInParameter.Z_OFFSET_VALUE).Set(0.0)

def _to_line(elemento: models.ElementoEstructural, level_base):
    """Revit line (feet, absolute elevation) of an element's reference line."""
    start = XYZ(m_to_ft(elemento.punto_inicio[0]),
                m_to_ft(elemento.punto_inicio[1]),
                m_to_ft(elemento.punto_inicio[2]) + level_base.Elevation)
    end = XYZ(m_to_ft(elemento.punto_fin[0]),
              m_to_ft(elemento.punto_fin[1]),
              m_to_ft(elemento.punto_fin[2]) + level_base.Elevation)
    return Line.CreateBound(start, end)

def _disallow_joins(element):
    """Stops Revit from joining the ends automatically (a join applies cutbacks / copes and shortens
    the member). Never aborts the generation: a failure here is cosmetic."""
    for end in (0, 1):
        try:
            StructuralFramingUtils.DisallowJoinAtEnd(element, end)
        except Exception:
            pass

# Element creation

def _crear_columna(doc, elemento: models.ElementoEstructural,
                   symbol, level_base, level_top, alto: float):
    """Creates a structural column and sets its parameters."""
    col = doc.Create.NewFamilyInstance(_to_line(elemento, level_base), symbol, level_base, StructuralType.Column)
    col.get_Parameter(BuiltInParameter.STRUCTURAL_BEND_DIR_ANGLE).Set(math.radians(elemento.rotacion))

    desnivel_m = elemento.punto_fin[2] - alto
    offset_ft = m_to_ft(desnivel_m)

    col.get_Parameter(BuiltInParameter.FAMILY_TOP_LEVEL_PARAM).Set(level_top.Id)
    col.get_Parameter(BuiltInParameter.FAMILY_TOP_LEVEL_OFFSET_PARAM).Set(offset_ft)
    col.LookupParameter("Mark").Set(elemento.marca)

def _crear_viga(doc, elemento: models.ElementoEstructural, symbol, level_base, level_top):
    """Creates a structural beam with the standard justification."""
    viga = doc.Create.NewFamilyInstance(_to_line(elemento, level_base), symbol, level_top, StructuralType.Beam)
    _set_beam_justification(viga)
    viga.LookupParameter("Mark").Set(elemento.marca)

def _create_girt_levels(doc, level_base, girt_heights: list[float]) -> dict:
    """Creates one reference Level per girt height.
    Returns {rounded height (m): Level} for _crear_girt to use."""
    girt_levels = {}
    for index, height in enumerate(girt_heights, start=1):
        elevation_ft = level_base.Elevation + m_to_ft(height)
        new_level = Level.Create(doc, elevation_ft)
        new_level.Name = "Girt {:02d}".format(index)
        girt_levels[round(height, 6)] = new_level
    return girt_levels

def _crear_girt(doc, elemento: models.ElementoEstructural, symbol, level_base, girt_level):
    """Creates a girt (lateral strut). Always horizontal, no angular compensation."""
    girt = doc.Create.NewFamilyInstance(_to_line(elemento, level_base), symbol, girt_level, StructuralType.Beam)
    _set_beam_justification(girt, z_justification=1)  # Center
    girt.LookupParameter("Mark").Set(elemento.marca)

def _crear_roof_strut(doc, elemento: models.ElementoEstructural, symbol, level_base, level_top):
    """Creates a roof strut. Horizontal in y; its z already includes the roof slope
    (resolved in building_generator.py)."""
    strut = doc.Create.NewFamilyInstance(_to_line(elemento, level_base), symbol, level_top, StructuralType.Beam)
    _set_beam_justification(strut, z_justification=1)  # Center, same as the girt
    strut.LookupParameter("Mark").Set(elemento.marca)

def _crear_arriostramiento(doc, elemento: models.ElementoEstructural, symbol, level_base):
    """Creates one piece of a primary bracing diagonal (lateral X/K or roof X).
    Uses StructuralType.Brace, Revit's dedicated type for diagonals. The reference line is the centre
    of the section's enveloping rectangle (Center / Center justification, so it does not depend on
    the rotation); the Cross-Section Rotation orients the legs / web as resolved by the generator.
    Returns the created element."""
    brace = doc.Create.NewFamilyInstance(_to_line(elemento, level_base), symbol, level_base, StructuralType.Brace)
    # The ends sit on gusset plates, not on beams: no automatic join / cutback
    _disallow_joins(brace)
    _set_beam_justification(brace, z_justification=1)  # Center, same as girts / struts
    brace.get_Parameter(BuiltInParameter.STRUCTURAL_BEND_DIR_ANGLE).Set(math.radians(elemento.rotacion))
    brace.LookupParameter("Mark").Set(elemento.marca)
    return brace

def _align_section_center(doc, element, center_m, level_base, tolerance_ft=0.003):
    """Checks in Revit that the centre of the section rectangle is where the generator asked for it
    (element bounding box) and moves it in XZ if not. Covers the differences in how Revit combines
    Top justification with Cross-Section Rotation (e.g. a +180 rotation can leave the section on the
    other side of the reference line). Corrects only x and z; y is defined by the line."""
    if center_m is None:
        return
    doc.Regenerate()
    box = element.get_BoundingBox(None)
    if box is None:
        return
    expected_x = m_to_ft(center_m[0])
    expected_z = m_to_ft(center_m[2]) + level_base.Elevation
    delta_x = expected_x - (box.Min.X + box.Max.X) / 2
    delta_z = expected_z - (box.Min.Z + box.Max.Z) / 2
    if abs(delta_x) > tolerance_ft or abs(delta_z) > tolerance_ft:
        ElementTransformUtils.MoveElement(doc, element.Id, XYZ(delta_x, 0.0, delta_z))

def _crear_correa_techo(doc, elemento: models.ElementoEstructural, symbol, level_base, level_top):
    """Creates a roof purlin: horizontal in y, Top justification (same as the main beams) and
    Cross-Section Rotation equal to the roof slope (already resolved in building_generator.py,
    including the web side)."""
    purlin = doc.Create.NewFamilyInstance(_to_line(elemento, level_base), symbol, level_top, StructuralType.Beam)
    # The purlin ends coincide with the faces of the end-frame beams: without this Revit joins
    # the ends automatically and applies a cutback, shortening the purlin.
    StructuralFramingUtils.DisallowJoinAtEnd(purlin, 0)
    StructuralFramingUtils.DisallowJoinAtEnd(purlin, 1)
    _set_beam_justification(purlin, z_justification=0)  # Top
    purlin.get_Parameter(BuiltInParameter.STRUCTURAL_BEND_DIR_ANGLE).Set(math.radians(elemento.rotacion))
    purlin.LookupParameter("Mark").Set(elemento.marca)
    _align_section_center(doc, purlin, elemento.centro_seccion, level_base)

def _solid_centroid(element):
    """Centroid (feet) of the element's solid geometry, or None when Revit cannot provide it."""
    try:
        options = Options()
        options.ComputeReferences = False
        total, acc = 0.0, [0.0, 0.0, 0.0]
        for geometry in element.get_Geometry(options):
            parts = geometry.GetInstanceGeometry() if isinstance(geometry, GeometryInstance) else [geometry]
            for solid in parts:
                if isinstance(solid, Solid) and solid.Volume > 1e-9:
                    centroid = solid.ComputeCentroid()
                    total += solid.Volume
                    acc[0] += centroid.X * solid.Volume
                    acc[1] += centroid.Y * solid.Volume
                    acc[2] += centroid.Z * solid.Volume
        if total <= 0.0:
            return None
        return (acc[0] / total, acc[1] / total, acc[2] / total)
    except Exception:
        return None

def check_brace_placement(doc, created, level_base, tolerance_m=PLACEMENT_CHECK_TOLERANCE_M):
    """Diagnostic only (nothing is moved): compares every bracing piece with what the generator
    predicted from the section outline: bounding-box centre and size (position and out-of-plane
    layer), and the centroid of the solid (which way an L points). A large deviation means Revit
    placed or rotated a section differently from what the generator assumed.
    `created` is a list of (revit element, ElementoEstructural). Returns a list of warning strings."""
    if not created:
        return []
    doc.Regenerate()
    tolerance_ft = m_to_ft(tolerance_m)
    deviations = []
    for element, elemento in created:
        box = element.get_BoundingBox(None)
        if box is None or elemento.centro_seccion is None:
            continue
        expected_center = (m_to_ft(elemento.centro_seccion[0]),
                           m_to_ft(elemento.centro_seccion[1]),
                           m_to_ft(elemento.centro_seccion[2]) + level_base.Elevation)
        actual_center = ((box.Min.X + box.Max.X) / 2, (box.Min.Y + box.Max.Y) / 2, (box.Min.Z + box.Max.Z) / 2)
        worst = max(abs(e - a) for e, a in zip(expected_center, actual_center))
        if elemento.bbox_size is not None:
            actual_size = (box.Max.X - box.Min.X, box.Max.Y - box.Min.Y, box.Max.Z - box.Min.Z)
            worst = max(worst, max(abs(m_to_ft(e) - a) for e, a in zip(elemento.bbox_size, actual_size)))
        if elemento.centroid is not None:
            centroid = _solid_centroid(element)
            if centroid is not None:
                expected_centroid = (m_to_ft(elemento.centroid[0]), m_to_ft(elemento.centroid[1]),
                                     m_to_ft(elemento.centroid[2]) + level_base.Elevation)
                worst = max(worst, max(abs(e - a) for e, a in zip(expected_centroid, centroid)))
        if worst > tolerance_ft:
            deviations.append((ft_to_m(worst), elemento.marca))
    if not deviations:
        return []
    deviations.sort(reverse=True)
    shown = ", ".join("{} ({:.0f} mm)".format(mark, dev * 1000) for dev, mark in deviations[:6])
    return ["**Warning** - Placement check: {} of {} bracing pieces are more than {:.0f} mm away from the expected "
            "position or orientation (largest first: {}). Check those pieces in Revit."
            .format(len(deviations), len(created), tolerance_m * 1000, shown)]

def get_profile_dimensions(doc, profile_name: str, category, cache: dict = None) -> models.ProfileDimensions:
    """ProfileDimensions of a profile by name; `cache` ({(name, category): dims}) avoids searching the
    document again on every call (the window asks for them while the user types)."""
    key = (profile_name, category)
    if cache is not None and key in cache:
        return cache[key]
    dims = _get_profile_dimensions(_find_symbol(doc, profile_name, category))
    if cache is not None:
        cache[key] = dims
    return dims

def get_framing_profile_dimensions(doc, profile_name: str, cache: dict = None) -> models.ProfileDimensions:
    return get_profile_dimensions(doc, profile_name, BuiltInCategory.OST_StructuralFraming, cache)

def build_profile_catalog(doc, inputs: models.BuildingInputs, cache: dict = None) -> dict:
    """Reads the real Revit data of every profile referenced in `inputs` and builds the
    Revit-agnostic catalog that building_generator.py needs.
    height = section height (h / D / Height), width = width (b / B / Width)."""
    framing = BuiltInCategory.OST_StructuralFraming
    catalog = {
        inputs.perfil_columna: get_profile_dimensions(doc, inputs.perfil_columna, BuiltInCategory.OST_StructuralColumns, cache),
        inputs.perfil_viga: get_profile_dimensions(doc, inputs.perfil_viga, framing, cache),
    }
    extra_profiles = []
    if inputs.lateral_bracing_mode != models.LateralBracingMode.NONE:
        extra_profiles.append(inputs.lateral_brace.profile)
    if inputs.roof_bracing_mode != models.RoofBracingMode.NONE:
        extra_profiles.append(inputs.roof_brace.profile)
    if inputs.roof_purlin_profile:
        extra_profiles.append(inputs.roof_purlin_profile)
    for profile_name in extra_profiles:
        if profile_name not in catalog:
            catalog[profile_name] = get_profile_dimensions(doc, profile_name, framing, cache)
    return catalog



# -----------------------------------------------
# MAIN FUNCTION
# -----------------------------------------------

def _create_grids(doc, nave: models.NaveGeometria, level_base) -> list:
    """Creates the grid lines of the structural axes. Names that already exist in the project are
    avoided by continuing the series (see building_generator.resolve_grid_names). Returns "Note" messages."""
    if not nave.grids:
        return []
    existing = [g.Name for g in FilteredElementCollector(doc).OfClass(Grid).ToElements()]
    grids, notes = building_generator.resolve_grid_names(nave.grids, existing)
    z = level_base.Elevation
    for g in grids:
        line = Line.CreateBound(XYZ(m_to_ft(g.start[0]), m_to_ft(g.start[1]), z),
                                XYZ(m_to_ft(g.end[0]), m_to_ft(g.end[1]), z))
        grid = Grid.Create(doc, line)
        grid.Name = g.name
    return ["**Note** - " + n for n in notes]


def crear_nave_en_revit(doc, nave: models.NaveGeometria,
                        inputs: models.BuildingInputs, level_base, level_top) -> list:
    """Creates every element of `nave` in the model. Returns a list of warning strings for the
    user (empty when everything looks as expected)."""
    symbol_col = _find_symbol(doc, inputs.perfil_columna, BuiltInCategory.OST_StructuralColumns)
    symbol_viga = _find_symbol(doc, inputs.perfil_viga, BuiltInCategory.OST_StructuralFraming)
    symbol_girt = _find_symbol(doc, inputs.girt_profile, BuiltInCategory.OST_StructuralFraming)
    symbol_roof_strut = _find_symbol(doc, inputs.roof_strut_profile, BuiltInCategory.OST_StructuralFraming)

    symbol_brace_lateral = None
    if inputs.lateral_bracing_mode != models.LateralBracingMode.NONE:
        symbol_brace_lateral = _find_symbol(doc, inputs.lateral_brace.profile, BuiltInCategory.OST_StructuralFraming)
    symbol_brace_roof = None
    if inputs.roof_bracing_mode != models.RoofBracingMode.NONE:
        symbol_brace_roof = _find_symbol(doc, inputs.roof_brace.profile, BuiltInCategory.OST_StructuralFraming)

    symbol_roof_purlin = None
    if inputs.roof_purlin_profile:
        symbol_roof_purlin = _find_symbol(doc, inputs.roof_purlin_profile, BuiltInCategory.OST_StructuralFraming)

    warnings = []
    with revit.Transaction("Generate parametric building"):
        level_top.Elevation = level_base.Elevation + m_to_ft(inputs.alto)

        for symbol in (symbol_col, symbol_viga, symbol_girt, symbol_roof_strut,
                       symbol_brace_lateral, symbol_brace_roof, symbol_roof_purlin):
            if symbol is not None and not symbol.IsActive:
                symbol.Activate()

        girt_levels = _create_girt_levels(doc, level_base, nave.girt_heights)

        braces_created = []
        for elemento in nave.elementos:
            if elemento.tipo == "columna":
                _crear_columna(doc, elemento, symbol_col, level_base, level_top, inputs.alto)
            elif elemento.tipo == "viga":
                _crear_viga(doc, elemento, symbol_viga, level_base, level_top)
            elif elemento.tipo == "girt":
                girt_level = girt_levels[round(elemento.punto_inicio[2], 6)]
                _crear_girt(doc, elemento, symbol_girt, level_base, girt_level)
            elif elemento.tipo == "roof_strut":
                _crear_roof_strut(doc, elemento, symbol_roof_strut, level_base, level_top)
            elif elemento.tipo in ("brace_lateral_x", "brace_lateral_k"):
                braces_created.append((_crear_arriostramiento(doc, elemento, symbol_brace_lateral, level_base), elemento))
            elif elemento.tipo == "brace_roof_x":
                braces_created.append((_crear_arriostramiento(doc, elemento, symbol_brace_roof, level_base), elemento))
            elif elemento.tipo == "roof_purlin":
                _crear_correa_techo(doc, elemento, symbol_roof_purlin, level_base, level_top)

        warnings.extend(check_brace_placement(doc, braces_created, level_base))
        warnings.extend(_create_grids(doc, nave, level_base))
    return warnings
