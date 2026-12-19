#! python3
import models
import building_generator
import revit_interface
from pyrevit import revit, script
import clr
clr.AddReference('RevitAPI')
from Autodesk.Revit.DB import FilteredElementCollector, Level

doc = revit.doc

import nave_form

# Revit lookups shared by the window's live preview and by the generation itself
profile_cache = {}

def profile_info(name):
    return revit_interface.get_framing_profile_dimensions(doc, name, profile_cache)

def preview_geometry(inputs):
    catalog = revit_interface.build_profile_catalog(doc, inputs, profile_cache)
    return building_generator.generar_nave(inputs, catalog)

inputs = nave_form.show_nave_form(doc, profile_info, preview_geometry)
if inputs is None:
    script.exit()  # cancelled by the user

levels = FilteredElementCollector(doc).OfClass(Level).ToElements()
level_base = next(l for l in levels if l.Name == "Level 0")
level_top = next(l for l in levels if l.Name == "Level 1")

# the profile catalog is built BEFORE the geometry is generated: building_generator needs it
profile_catalog = revit_interface.build_profile_catalog(doc, inputs, profile_cache)
nave = building_generator.generar_nave(inputs, profile_catalog)
warnings = revit_interface.crear_nave_en_revit(doc, nave, inputs, level_base, level_top)

if warnings:
    output = script.get_output()
    for message in warnings:
        output.print_md(message)