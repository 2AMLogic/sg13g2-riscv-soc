"""Draw one fault into a copy of a layout. Run with a Python that has `klayout`: inject.py SRC DST TOP FAULT_JSON."""

import json
import sys

from klayout import db

src, dst, top, fault = sys.argv[1], sys.argv[2], sys.argv[3], json.loads(sys.argv[4])
layout = db.Layout()
layout.read(src)
cell = layout.cell(top)
cell.shapes(layout.layer(*fault["layer"])).insert(db.DBox(*fault["box"]))
if "label" in fault:
    text, layer, x, y = fault["label"]
    cell.shapes(layout.layer(*layer)).insert(db.DText(text, db.DTrans(float(x), float(y))))
options = db.SaveLayoutOptions()
options.gds2_write_timestamps = False
layout.write(dst, options)
