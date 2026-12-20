# Parametric Industrial Building Generator for Revit

Generate a complete structural-steel industrial building in Revit from a single dialog: frames, girts, roof struts, purlins, primary bracing and structural grids, all as native Revit elements.

Built with **Python + pyRevit** (CPython engine). The geometry engine has no Revit dependency, so the same core can be reused outside Revit.

## Preview

**Input window with live preview** (tab *Primary bracing*): section diagrams for each arrangement, and a 3D preview colored by member type.

<img src="docs/images/window.png" alt="Input window with live preview" width="760">

**Generated model in Revit** (15 m x 30 m gable building, 5 bays, 153 elements):

<img src="docs/images/model-3d.png" alt="Generated model in Revit" width="760">

**Bracing at an X crossing**: one diagonal (highlighted) runs continuous, the other is split at the crossing. The gap between them is the clearance reserved for the gusset plate; the plate itself is not modeled.

<img src="docs/images/bracing-sections.png" alt="Bracing sections at an X crossing" width="900">

## Why this exists

In industrial consulting (oil & gas, mining, plants), the first structural option for a steel shed is usually modeled by hand before anyone knows whether the client will pick it. That makes every extra option expensive, so fewer options get explored.

This tool turns each option into a few minutes of work: enter the dimensions, check the live preview, and generate the model. It was designed from real project practice: the bracing sections, the gusset-plate handling and the "one diagonal continuous, the other split at the crossing" convention come from how these structures are actually detailed and modeled.

## What it generates

| Element | Details |
|---|---|
| **Frames** | Columns and main rafters for gable, mono-pitch or flat roofs, any roof angle |
| **Lateral girts** | User-defined count and base offset; each girt row sits on its own generated Level |
| **Roof struts** | Longitudinal members at evenly divided positions across the roof width; they also bound the roof-bracing cells |
| **Roof purlins** | Cold-formed C sections parallel to the roof plane; maximum spacing along the slope, edge and ridge offsets, web facing the low or high side |
| **Primary bracing** | Lateral X or K, roof X; bay selection (end bays, end + central bays; the roof also supports border bays and all bays) |
| **Brace sections** | Single angle, round bar, W / tube (with web orientation), or double angle in **T** or **X** arrangement with user-defined gusset-plate thickness |
| **Structural grids** | Letters for transversal axes (A, B, ... AA, AB), numbers for longitudinal axes (columns and roof struts); numbering corner chosen by the user; existing grid names are never duplicated, the series continues and you get a note |

Every element gets a mark following a naming convention (for example `BRX_01_02_B1a` for a roof brace piece), so quantities and schedules can be traced back to the generator.

### Bracing sections, in detail

- **Single L:** two diagonals back to back against the gusset plate, flanges up or down.
- **Double L (T or X):** both diagonals sit in the plane of the column or rafter axis, as built in the workshop. In X crossings one diagonal stays continuous and the other is **split at the crossing** by the generator (3 built-up members, 6 elements), so every piece has exactly the same dimensions every time. K bracing is never split.
- Composite sections are modeled as **separate simple elements**, not composite families, so a takeoff can mix them with plain profiles without special handling.

## How it works

```mermaid
flowchart LR
    S[script.py<br/>pyRevit entry point] --> F[building_form.py<br/>WinForms window + live preview]
    F --> G[building_generator.py<br/>pure geometry, no Revit imports]
    G --> B[brace_sections.py<br/>section geometry]
    G -->|list of structural elements| R[revit_interface.py<br/>the only file that calls the Revit API]
    M[models.py<br/>enums and dataclasses] -.-> G
    M -.-> R
    M -.-> F
```

| File | Responsibility |
|---|---|
| `models.py` | Vocabulary of the system: enums, `BuildingInputs` with validation, element and grid dataclasses, unit helpers |
| `building_generator.py` | Pure geometry: inputs + profile catalog in, list of structural elements and grid lines out |
| `brace_sections.py` | Section geometry of every bracing arrangement: orientation, layers, splitting |
| `preview.py` | Backend-neutral drawing commands for the window's live preview |
| `building_form.py` | WinForms window; paints the preview with GDI+ |
| `revit_interface.py` | Creates Revit elements, levels and grids; runs the placement check |
| `script.py` | Entry point wired to the pyRevit button |

### Design decisions worth knowing

- **Geometry and Revit are separated.** `building_generator.py` never imports the Revit API. It runs and is tested from a plain Python terminal, and it is the layer that would sit behind a web endpoint.
- **The generator verifies Revit, not the other way around.** After placing the bracing, the tool compares each element's bounding box and solid centroid in Revit with what the generator predicted, and reports any piece more than 10 mm off. Nothing is silently moved; you get a list of pieces to check.
- **Section orientation was calibrated against the real family.** The Revit member frame (cross-section rotation, heel direction of angles) was measured on the loaded angle family, then every arrangement is derived from that frame instead of being tuned by eye.
- **Joins are disallowed at member ends.** Revit's automatic end cutbacks would otherwise shorten purlins and bracing; the tool turns them off so lengths match the generator.
- **Live preview without WPF.** pyRevit's CPython engine does not support WPF windows or Tkinter, so the window is WinForms, and the previews are drawn with GDI+ from commands produced by a backend-neutral module.

## Development and tests

The geometry layer runs without Revit, so it has its own pytest suite:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
```

The tests check the section geometry against hand-written shapes (heel toward the plate, plate clearances, mirrored layers), the split pieces of an X crossing, the model's invariants for every roof type, bracing pattern and section arrangement, bay and roof-cell selection, purlin spacing and offsets, frame geometry, grid naming (including more than 26 transversal axes) and input validation. The Revit-facing code (`revit_interface.py`, `building_form.py`) is not covered: it needs a running Revit.

## Sample output

[`examples/building-15x30-gable.ifc`](examples/building-15x30-gable.ifc) is the building shown above, exported from Revit with its built-in IFC exporter (IFC4x3, Coordination View), so the result can be inspected in any IFC viewer without Revit. Inputs: 6.75 m eave height, 15 m width between column axes, 5 bays of 6 m, gable roof at 15 degrees, HEB 220 frames, lateral and roof bracing in the end bays. The export is a Revit feature, not part of this tool.

## Requirements

- Autodesk Revit 2025 (English UI)
- [pyRevit](https://github.com/pyrevitlabs/pyRevit) with the CPython 3 engine
- A project with levels named **Level 0** and **Level 1**
- Structural framing and column families loaded for the profiles you want to use
- For bracing: the angle family `M_L Equal Angles` and the round family `M_HSS Round`
- For purlins: the C-section family `Calibre delgado-Vigueta` (family names are constants in `models.py`)

## Installation

1. Clone this repository.
2. In Revit, open **pyRevit > Settings > Custom Extension Directories** and add the cloned folder.
3. Reload pyRevit. A **Generate Building** button appears under the *Building* tab, *Model* panel.

## Usage

1. Open a project that meets the requirements above and click **Generate Building**.
2. Fill the four tabs: *Geometry*, *Profiles*, *Primary bracing*, *Roof purlins*. The preview updates as you type; switch between the 3D, frame, face and roof-plan views.
3. Click **Generate**. The model, levels and grids are created in a single transaction, so one *Undo* removes everything.
4. Read the output panel: placement warnings and grid-numbering notes appear there.

## Limitations

- Model generation only. Structural analysis and export to calculation software are outside this repository.
- Lateral purlins and end-wall (gable) bracing are not generated yet.
- Family and level names are fixed by convention (see Requirements).
- Tested with Autodesk Revit 2025.4.

## Roadmap

- Lateral-face purlins and end-wall bracing
- Tool to re-place bracing members when gusset or connection plates differ in thickness
- Web version of the same geometry core (FastAPI endpoint), no Revit required

## Repository layout

```
ParametricBuilding.extension/
  Building.tab/Model.panel/GenerateBuilding.pushbutton/
    script.py, models.py, building_generator.py, brace_sections.py,
    preview.py, building_form.py, revit_interface.py, bundle.yaml, icon.png
tests/            geometry tests (no Revit needed)
docs/images/      screenshots used in this README
examples/         sample IFC export of a generated building
```

## Author

**Felipe Nicolás Moyano**: Civil Engineer, BIM automation. Mendoza, Argentina.

[LinkedIn](https://www.linkedin.com/in/felipe-nicolas-moyano) · [GitHub](https://github.com/felipenicolasmoyano)

## License

MIT, see [LICENSE](LICENSE).
