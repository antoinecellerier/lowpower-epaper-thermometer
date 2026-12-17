"""Read the fetched EasyEDA footprints as text; emit {lcsc: {name, pads: [[num, x, y]]}}."""
import json, os, re, sys
root = sys.argv[1]; out = {}
for d in sorted(os.listdir(root)):
    pd = os.path.join(root, d, "lib.pretty")
    if not os.path.isdir(pd): continue
    f = sorted(os.listdir(pd))[0]
    txt = open(os.path.join(pd, f), errors="replace").read()
    pads = []
    for m in re.finditer(r'\(pad\s+"?([^"\s]*)"?\s+(\w+)\s+(\w+)\s+\(at\s+(-?[\d.]+)\s+(-?[\d.]+)', txt):
        num, kind, shape, x, y = m.groups()
        if kind == "np_thru_hole" or num == "": continue
        pads.append([num, float(x), float(y)])
    out[d] = {"name": f, "pads": pads}
json.dump(out, open(sys.argv[2], "w"))
print({k: len(v["pads"]) for k, v in out.items()})
