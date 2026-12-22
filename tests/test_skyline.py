"""The skyline in the top bar: valid SVG, and haze that follows the day's rating."""

import xml.etree.ElementTree as ET

from aire import skyline


def test_svg_is_well_formed_and_labelled():
    root = ET.fromstring(skyline.svg(2.9, "Today's forecast: moderate", uid="t"))
    assert root.get("aria-label") == "Today's forecast: moderate"
    assert root.find(".//{http://www.w3.org/2000/svg}radialGradient") is not None or "t-smog" in \
        ET.tostring(root, encoding="unicode")


def test_haze_follows_the_forecast():
    assert skyline.haze_strength(1.0) == 0 and skyline.haze_strength(3.5) == 1
    assert skyline.haze_strength(1.6) < skyline.haze_strength(2.4) < skyline.haze_strength(2.9)
    assert 0 < skyline.haze_strength(None) < 0.5  # no forecast: a faint, neutral sky
    assert 'stop-opacity="0.66' in skyline.svg(3.5) and 'stop-opacity="0.16' in skyline.svg(1.0)
