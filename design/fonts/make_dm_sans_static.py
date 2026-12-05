"""Write single-weight DM Sans files from the variable font, at its 14 pt text design.

The iPhone app looks fonts up by PostScript name, and Android picks bold from a font family's
weights; both need one file per weight. Run from the repository root with fontTools installed
(pip install fonttools): python3 design/fonts/make_dm_sans_static.py
"""
from pathlib import Path

from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

FONTS = Path(__file__).resolve().parent
WEIGHTS = {"Regular": 400, "Medium": 500, "SemiBold": 600, "Bold": 700}

for style, weight in WEIGHTS.items():
    # fontTools names each file from the font's style table, for example DMSans-14ptSemiBold.
    font = instantiateVariableFont(TTFont(FONTS / "DMSans-Variable.ttf"), {"opsz": 14, "wght": weight},
                                   updateFontNames=True)
    font.save(FONTS / f"DMSans-{style}.ttf")
    print(f"DMSans-{style}.ttf", font["name"].getDebugName(6))
