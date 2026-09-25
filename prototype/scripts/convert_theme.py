#!/usr/bin/env python3
"""Convert the supplied Weasel color scheme; preserve ABGR and alpha semantics."""
import argparse
import json
from pathlib import Path
import re

import yaml


def color(value, fmt="abgr"):
    value = str(value)
    if not re.fullmatch(r"(?:0[xX]|#)[0-9a-fA-F]{3,8}", value):
        raise ValueError(f"Unsupported color: {value}")
    digits = value[1:] if value.startswith("#") else value[2:]
    if len(digits) in (3, 4):
        digits = "".join(c * 2 for c in digits)
    if len(digits) not in (6, 8):
        raise ValueError(f"Unsupported color width: {value}")
    if len(digits) == 6:
        digits = digits + "ff" if fmt == "rgba" else "ff" + digits
    channels = [digits[i:i + 2] for i in range(0, 8, 2)]
    if fmt == "abgr":
        a, b, g, r = channels
    elif fmt == "argb":
        a, r, g, b = channels
    elif fmt == "rgba":
        r, g, b, a = channels
    else:
        raise ValueError(f"Unsupported color format: {fmt}")
    return "#" + (r + g + b + a).lower()


def convert(source, destination, scheme="my_black"):
    # BaseLoader retains leading zeroes: 0x00000000 is transparent,
    # whereas 0x000000 is opaque black in Weasel.
    doc = yaml.load(Path(source).read_text(), Loader=yaml.BaseLoader)
    patch = doc["patch"]
    values = patch[f"preset_color_schemes/{scheme}"]
    fmt = values.get("color_format", "abgr")
    c = lambda key: color(values[key], fmt)
    target = Path(destination)
    target.mkdir(parents=True, exist_ok=True)
    mapped = {
        "NormalColor": c("candidate_text_color"),
        "HighlightColor": c("hilited_text_color"),
        "HighlightBackgroundColor": c("hilited_back_color"),
        "HighlightCandidateColor": c("hilited_candidate_text_color"),
        "CandidateLabelColor": c("label_color"),
        "HighlightCandidateLabelColor": c("hilited_label_color"),
        "CandidateCommentColor": c("comment_text_color"),
        "HighlightCandidateCommentColor": c("hilited_comment_text_color"),
    }
    radius = max(0, min(64, int(patch.get("style/corner_radius", "0"))))
    size = radius * 2 + 2
    background = c("back_color")
    (target / "background.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}">'
        f'<rect width="{size}" height="{size}" rx="{radius}" '
        f'fill="{background[:7]}" fill-opacity="{int(background[7:9], 16) / 255:.6f}"/></svg>\n')
    lines = ["[Metadata]", f"Name=Qiwo {scheme}", "Version=0.1", "Author=Qiwo prototype", "", "[InputPanel]"]
    lines.extend(f"{key}={value}" for key, value in mapped.items())
    lines.extend([
        "", "[InputPanel/Background]", "Image=background.svg", f"Color={c('back_color')}",
        f"BorderColor={c('border_color')}", "BorderWidth=0",
        "", "[InputPanel/Background/Margin]", f"Left={radius}", f"Right={radius}",
        f"Top={radius}", f"Bottom={radius}",
        "", "[InputPanel/Highlight]", f"Color={c('hilited_candidate_back_color')}",
        f"BorderColor={c('hilited_candidate_border_color')}", "BorderWidth=0",
        "", "[InputPanel/ContentMargin]", "Left=6", "Right=6", "Top=6", "Bottom=6",
        "", "[InputPanel/TextMargin]", "Left=7", "Right=7", "Top=7", "Bottom=7", "",
    ])
    (target / "theme.conf").write_text("\n".join(lines))
    report = {
        "scheme": scheme, "source_color_format": fmt, "mapped_colors": mapped,
        "background": c("back_color"), "corner_radius": radius,
        "limitations": [
            "Window corners use a nine-slice SVG; compositor/DPI behavior requires desktop validation.",
            "Weasel semi_hilite hover behavior is not mapped.",
            "TextMargin approximates hilite_padding; font/DPI/layout require visual validation.",
            "Preedit and candidate normal text have different source colors; Classic UI uses NormalColor.",
            "Theme selection affects Classic UI globally, not just the Rime engine.",
        ],
    }
    (target / "conversion.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--scheme", default="my_black")
    args = parser.parse_args()
    print(json.dumps(convert(args.source, args.destination, args.scheme), ensure_ascii=False, indent=2))
