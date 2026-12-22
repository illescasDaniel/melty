#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""gpu-layers.py IN.mlt OUT.mlt: replace each qtcrop filter directly followed by a dropshadow with one
movit.rounded_shadow (same rectangle, radius and shadow, drawn on the GPU). Pairs it can't express (a circle, a
coloured or partly transparent outside, different in/out) are left alone."""
import sys
import xml.etree.ElementTree as ET


def props(f):
    return {p.get("name"): p.text or "" for p in f.findall("property")}


def main(src, dst):
    tree = ET.parse(src)
    done = skipped = 0
    for parent in tree.getroot().iter():
        filters = [c for c in parent if c.tag == "filter"]
        i = 0
        while i + 1 < len(filters):
            f, g = filters[i], filters[i + 1]
            a, b = props(f), props(g)
            i += 1
            if (a.get("mlt_service"), b.get("mlt_service")) != ("qtcrop", "dropshadow"):
                continue
            i += 1
            span = lambda e, p: (e.get("in") or p.get("in"), e.get("out") or p.get("out"))  # noqa: E731
            if a.get("circle", "0") != "0" or a.get("color", "#00000000") != "#00000000" or span(f, a) != span(g, b):
                skipped += 1
                continue
            new = {"rect": a["rect"], "radius": a.get("radius", "0"), "shadow_color": b.get("color", "#b4636363"),
                   "shadow_radius": b.get("radius", "1"), "shadow_x": b.get("x", "8"), "shadow_y": b.get("y", "8"),
                   **{k: a[k] for k in ("in", "out") if k in a}, "mlt_service": "movit.rounded_shadow"}
            for p in f.findall("property"):
                f.remove(p)
            for k, v in new.items():
                ET.SubElement(f, "property", name=k).text = v
            parent.remove(g)
            done += 1
    tree.write(dst, encoding="utf-8", xml_declaration=True)
    print(f"{done} pairs replaced, {skipped} left alone")


if __name__ == "__main__":
    main(*sys.argv[1:3])
