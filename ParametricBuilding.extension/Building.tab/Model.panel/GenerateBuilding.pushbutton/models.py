# -*- coding: utf-8 -*-
# System vocabulary: enums (RoofType...), dataclasses (BuildingInputs, StructuralElement,
# FramePoints...), unit constants and the unit conversion helpers.
# No Revit imports here: this file is shared by the pure-geometry layer.
from enum import Enum
from dataclasses import dataclass, field
from typing import Optional

class RoofType (Enum):
    GABLE = "gable" # gable: symmetric, ridge at the centre
    MONO_PITCH = "mono_pitch"   # mono-pitch: asymmetric, one column taller
    FLAT = "flat"         # flat: angle = 0, horizontal beam

class LateralBracingMode(Enum):
    NONE = "none"
    END_BAYS = "end_bays"                       # first and last bay
    END_AND_MIDDLE_BAYS = "end_and_middle_bays" # first/last + central bay(s)

class RoofBracingMode(Enum):
    NONE = "none"
    END_BAYS = "end_bays"
    END_BAYS_PLUS_BORDERS = "end_bays_plus_borders"
    END_AND_MIDDLE_BAYS = "end_and_middle_bays"
    END_AND_MIDDLE_BAYS_PLUS_BORDERS = "end_and_middle_bays_plus_borders"
    ALL_BAYS = "all_bays"

class BracingPattern(Enum):
    X = "x"     # St. Andrew's cross
    K = "k"     # two diagonals converging at the top mid-point of the bay

# Revit families the bracing code recognises (profile kind is derived from the family name)
BRACE_L_FAMILY_NAME = "M_L Equal Angles"     # params: Width, Height, Flange Thickness, Web Thickness
BRACE_ROUND_FAMILY_NAME = "M_HSS Round"      # params: Diameter, Wall Nominal Thickness

# --- Primary bracing sections -------------------------------------------------------------------
# Every bracing group (lateral faces / roof) has its own BraceOptions. The plane of a bracing cell
# has three directions: a = diagonal axis, p = in-plane direction perpendicular to the diagonal
# (pointing "up": +Z on lateral faces, up-slope on the roof) and q = out-of-plane normal
# (pointing outside the building: -X / +X on the lateral faces, up on the roof).

class BraceArrangement(Enum):
    SINGLE = "single"            # one profile per diagonal (L, round, W, tube...)
    DOUBLE_L_T = "double_l_t"    # two separate L profiles back to back (T shape), plate between them
    DOUBLE_L_X = "double_l_x"    # two separate L profiles in opposite corners (X shape), two plates

class WebOrientation(Enum):
    """Single W / tube / rectangular profile: which direction the section depth takes."""
    IN_PLANE = "in_plane"            # depth along p, web inside the bracing plane
    PERPENDICULAR = "perpendicular"  # depth along q, web perpendicular to the plane

class FlangeSide(Enum):
    """L profiles are always placed back to back against the plate. This says on which side, along p,
    the flange (the leg perpendicular to the plate) sits: at the upper or the lower edge of the bar."""
    UP = "up"
    DOWN = "down"

class XVariant(Enum):
    """Double L in X: the two possible mirror images of the pair of angles."""
    A = "a"
    B = "b"

class DiagonalChoice(Enum):
    """Double-L X bracing: the diagonal that stays continuous; the other one is split at the crossing."""
    A = "a"     # the diagonal that rises along +y
    B = "b"

@dataclass
class BraceOptions:
    profile: Optional[str] = None
    arrangement: BraceArrangement = BraceArrangement.SINGLE
    flange: FlangeSide = FlangeSide.UP              # single L and DOUBLE_L_T
    web: WebOrientation = WebOrientation.IN_PLANE   # single non-L, non-round profiles
    x_variant: XVariant = XVariant.A                # DOUBLE_L_X
    continuous: DiagonalChoice = DiagonalChoice.A   # double-L X crossings: diagonal left unsplit
    plate_thickness: float = 0.010                  # m, S: gusset plate in the bracing plane
    tie_plate_thickness: float = 0.010              # m, S2: perpendicular tie plate (DOUBLE_L_X only)

    def validate(self, label: str):
        if self.plate_thickness < 0 or self.tie_plate_thickness < 0:
            raise ValueError("{}: plate thicknesses cannot be negative.".format(label))

# Revit family that holds the C purlin types (the form filters the purlin combo with it,
# and revit_interface reads its D / B parameters)
ROOF_PURLIN_FAMILY_NAME = "Calibre delgado-Vigueta"

class PurlinWebSide(Enum):
    LOW = "low"     # web on the lower side of the slope (eave side)
    HIGH = "high"   # web on the higher side of the slope (ridge / high eave side)

class GridCorner(Enum):
    """Corner (seen in plan with +Y up) where the grid numbering starts: letter A and number 1 sit there."""
    BOTTOM_LEFT = "bottom_left"      # x = 0,     y = 0
    BOTTOM_RIGHT = "bottom_right"    # x = width, y = 0
    TOP_LEFT = "top_left"            # x = 0,     y = length
    TOP_RIGHT = "top_right"          # x = width, y = length

@dataclass
class BuildingInputs:
    eave_height: float                     # eave height: top of the column [m]
    width: float                    # width between the structural axes of the columns [m]
    bay_spacing: float               # distance between frames along the building length [m]
    bay_count: int                  # number of bays
    roof_angle: float                   # degrees - ignored when flat
    roof_type: RoofType             # roof type
    column_profile: str             # column profile (Revit type name)
    beam_profile: str                # main beam profile (Revit type name)
    girt_profile: str               # profile used for lateral girts
    girt_bay_count: int             # number of bracing bays on each lateral face
    roof_strut_profile: str         # profile used for roof struts
    roof_strut_bay_count: int       # bracing bays across the full roof width
    low_side: Optional[str] = None # low side, required for MONO_PITCH:
                                    # "left" or "right"
    low_column_height: Optional[float] = None   # only for MONO_PITCH; height of the low column
    base_offset: float = 0.0        # m, vertical offset from Level 0 for the lowest bracing plane
    grid_corner: GridCorner = GridCorner.BOTTOM_LEFT                     # where grid numbering starts
    lateral_bracing_mode: LateralBracingMode = LateralBracingMode.NONE   # primary bracing on lateral faces
    lateral_bracing_pattern: BracingPattern = BracingPattern.X           # X or K, lateral faces only
    lateral_brace: BraceOptions = field(default_factory=BraceOptions)    # section of the lateral bracing
    roof_bracing_mode: RoofBracingMode = RoofBracingMode.NONE            # primary roof bracing, always X
    roof_brace: BraceOptions = field(default_factory=BraceOptions)       # section of the roof bracing
    # Roof purlins (correas de cubierta in Spanish). None = no purlins. Lengths in meters.
    roof_purlin_profile: Optional[str] = None
    roof_purlin_web: PurlinWebSide = PurlinWebSide.LOW   # which side of the slope the C web faces
    roof_purlin_max_spacing: float = 1.5      # m, maximum axis-to-axis distance measured ALONG the slope
    roof_purlin_edge_offset: float = 0.150    # m, column outer face -> outer edge of the purlin rectangle, along the slope
    roof_purlin_ridge_offset: float = 0.150   # m, ridge -> nearest edge of the purlin rectangle, along the slope (GABLE)

    def __post_init__(self):
        if self.lateral_bracing_mode != LateralBracingMode.NONE:
            if not self.lateral_brace.profile:
                raise ValueError("A lateral bracing profile is required when lateral bracing is enabled.")
            self.lateral_brace.validate("Lateral bracing")
        if self.roof_bracing_mode != RoofBracingMode.NONE:
            if not self.roof_brace.profile:
                raise ValueError("A roof bracing profile is required when roof bracing is enabled.")
            self.roof_brace.validate("Roof bracing")
        if self.roof_purlin_profile:
            if self.roof_purlin_max_spacing <= 0:
                raise ValueError("roof_purlin_max_spacing must be greater than 0.")
            if self.roof_purlin_edge_offset < 0 or self.roof_purlin_ridge_offset < 0:
                raise ValueError("Roof purlin offsets cannot be negative.")


@dataclass
class FramePoints:
    """Frame points in the frame's local coordinates (XZ plane)"""
    base_left: tuple     # (x, z)
    top_left: tuple      # (x, z)
    base_right: tuple     # (x, z)
    top_right: tuple      # (x, z)
    ridge: Optional[tuple] = None    # (x, z)

@dataclass
class StructuralElement:
    mark: str          # marks such as "LZN_CP", "CZP_VP", etc.
    kind: str           # element kind: "column", "beam", "girt", ...
    start: tuple # (x, y, z) in metres
    end: tuple    # (x, y, z) in metres
    profile: str         # family type name
    rotation: float     # cross-section rotation [deg]
    top_offset: float
    section_center: Optional[tuple] = None  # (x, y, z) m: where the element's bounding box should be
                                            # centred; lets the Revit layer verify placement
    bbox_size: Optional[tuple] = None       # (sx, sy, sz) m: expected size of that bounding box (bracing)
    centroid: Optional[tuple] = None        # (x, y, z) m: expected centroid of the solid (bracing); tells
                                            # which way an L points

# definicion de unidades y transformacion
M_TO_FT = 0.3048

def m_to_ft(value: float) -> float:
    return value / M_TO_FT

def ft_to_m(value: float) -> float:
    return value * M_TO_FT

@dataclass
class GridLine:
    name: str
    kind: str           # "transversal" (letters, along x) or "longitudinal" (numbers, along y)
    index: int          # position in the naming sequence of its series, from 0
    start: tuple        # (x, y) m
    end: tuple          # (x, y) m

@dataclass
class BuildingGeometry:
    elements: list[StructuralElement]
    total_length: float
    width: float
    peak_height: float                              # highest point of the building [m]
    slope_angle: float                              # slope of the first roof plane [rad]
    girt_heights: list[float]
    grids: list = field(default_factory=list)       # list[GridLine]

@dataclass
class GirtSegment:
    lower_bound: float  #m, local height of the lower limit of the 
    upper_bound: float  #m, local height of the upper limit of the section
    bay_count: int      #number of divisions inside this section
    upper_needs_girt: bool  #False if the upper limit already have an existing beam

PROFILE_KIND_RECT = "RECT"      # I / H / channel / tube...: enveloping rectangle width x height
PROFILE_KIND_L = "L"            # equal angle: enveloping square b x b
PROFILE_KIND_ROUND = "ROUND"    # solid / hollow round: diameter

@dataclass
class ProfileDimensions:
    height: float   # m - cross-section height (h / D / Height), read from the real Revit family
    width: float = 0.0  # m - cross-section width (b / B / Width); 0.0 when the profile does not need it
    kind: str = PROFILE_KIND_RECT   # PROFILE_KIND_*
    thickness: float = 0.0          # m - leg thickness (L profiles only)

@dataclass
class BracingSegment:
    lower_bound: float         # m, local position of the segment's lower limit
    upper_bound: float         # m, local position of the segment's upper limit
    bay_count: int             # number of bays (divisions) within this segment
    upper_needs_element: bool  # False if the upper bound already coincides with an existing element
