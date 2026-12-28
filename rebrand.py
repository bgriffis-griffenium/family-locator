#!/usr/bin/env python3
"""Our fork's name for the app. Re-run after every merge from upstream.

Swaps upstream's display name for ours in custom_components. Internal ids
(family_locator) and links to the upstream repo are left alone. The curly
apostrophe is deliberate: a straight one would end the JavaScript strings.
"""
import re
from pathlib import Path

OURS = "Marauder’s Map"
for path in Path(__file__).parent.joinpath("custom_components").rglob("*"):
    if path.suffix not in {".py", ".js", ".json", ".html"} or path.stat().st_size > 900_000:
        continue
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".py":  # bytes literals are ASCII only
        text_in = re.sub(r"""b'[^'\n]*Clan Radar[^'\n]*'""", lambda m: m[0].replace("Clan Radar", "Marauders Map"), text)
    else:
        text_in = text
    new = text_in.replace("Clan Radar map", OURS).replace("Clan Radar", OURS)
    if new != text:
        path.write_text(new, encoding="utf-8")
        print(path)
