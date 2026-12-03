import json
from pathlib import Path
import plistlib
import struct
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET


MAC = Path(__file__).resolve().parents[1]
ASSETS = MAC / "app" / "Assets"


class IconTest(unittest.TestCase):
    def test_icon_family_contains_retina_and_small_dock_sizes(self):
        info = plistlib.loads((MAC / "app" / "Info.plist").read_bytes())
        data = (ASSETS / info["CFBundleIconFile"]).read_bytes()
        self.assertEqual(struct.unpack_from(">4sI", data), (b"icns", len(data)))
        offset, kinds = 8, set()
        while offset < len(data):
            kind, length = struct.unpack_from(">4sI", data, offset)
            self.assertGreater(length, 8)
            kinds.add(kind)
            offset += length
        self.assertEqual(offset, len(data))
        self.assertTrue({b"ic07", b"ic08", b"ic09", b"ic10"}.issubset(kinds))
        self.assertTrue({b"icp4", b"ic04", b"is32"} & kinds)

    @unittest.skipUnless(sys.platform == "darwin", "requires AppKit")
    def test_large_icon_uses_the_master_colours_in_both_ears_and_fur(self):
        master = ET.parse(MAC.parent / "design" / "icons" / "lift-off.svg")
        def colour(part):
            return master.find(f".//*[@id='{part}']").get("fill").lower()

        script = """
ObjC.import('AppKit')
function run(argv) {
    const reps = $.NSBitmapImageRep.imageRepsWithContentsOfFile(argv[0]);
    for (let i=0; i<reps.count; ++i) {
        const rep = reps.objectAtIndex(i);
        if (Number(rep.pixelsWide) !== 1024) continue;
        const samples = [[435,338], [583,229], [454,538]].map(([x,y]) => {
            const c = rep.colorAtXY(x,y);
            return '#' + [c.redComponent, c.greenComponent, c.blueComponent]
                .map(v => Math.round(Number(v)*255).toString(16).padStart(2, '0')).join('');
        });
        return JSON.stringify(samples);
    }
    throw Error('Missing 1024 px representation');
}
"""
        output = subprocess.check_output(["osascript", "-l", "JavaScript", "-e", script, str(ASSETS / "BunnyHop.icns")], text=True)
        self.assertEqual(json.loads(output), [colour("inner-ears"), colour("inner-ears"), colour("body")])

    @unittest.skipUnless(sys.platform == "darwin", "requires AppKit")
    def test_packaged_menu_template_has_two_monochrome_representations(self):
        app = MAC / "build" / "bunny hop.app"
        if not app.exists():
            self.skipTest("build the Mac companion to check its packaged resources")
        for name in ("BunnyHop.icns", "BunnyHopMenuTemplate.png", "BunnyHopMenuTemplate@2x.png"):
            self.assertEqual((app / "Contents" / "Resources" / name).read_bytes(), (ASSETS / name).read_bytes())
        script = """
ObjC.import('AppKit')
function run(argv) {
    const image = $.NSBundle.bundleWithPath(argv[0]).imageForResource('BunnyHopMenuTemplate');
    const sizes = [], reps = image.representations;
    for (let i=0; i<reps.count; ++i) {
        const rep = reps.objectAtIndex(i), size = Number(rep.pixelsWide);
        if (size !== Number(rep.pixelsHigh)) throw Error('Menu representation is not square');
        let visible = 0, clear = 0;
        for (let y=0; y<size; ++y) for (let x=0; x<size; ++x) {
            const color = rep.colorAtXY(x,y).colorUsingColorSpace($.NSColorSpace.sRGBColorSpace);
            if (Number(color.alphaComponent) > 0) {
                if (Math.max(Number(color.redComponent),Number(color.greenComponent),Number(color.blueComponent)) > 0.005)
                    throw Error('Menu artwork contains a colour instead of template ink');
                visible++;
            } else { clear++; }
        }
        if (!visible || !clear) throw Error('Menu representation lacks a transparent silhouette');
        sizes.push(size);
    }
    return JSON.stringify(sizes);
}
"""
        output = subprocess.check_output(["osascript", "-l", "JavaScript", "-e", script, str(app)], text=True)
        self.assertEqual(sorted(json.loads(output)), [18, 36])
