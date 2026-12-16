"""The skyline in the top bar: valid SVG, and haze that follows the day's NO₂."""

import xml.etree.ElementTree as ET

from aire import skyline


def test_svg_is_well_formed_and_labelled():
    root = ET.fromstring(skyline.svg(56, "Today's forecast: 56", uid="t"))
    assert root.get("aria-label") == "Today's forecast: 56"
    assert root.find(".//{http://www.w3.org/2000/svg}radialGradient") is not None or "t-smog" in \
        ET.tostring(root, encoding="unicode")


def test_haze_follows_the_forecast():
    assert skyline.haze_strength(10) == 0 and skyline.haze_strength(80) == 1
    assert skyline.haze_strength(20) < skyline.haze_strength(40) < skyline.haze_strength(55)
    assert 0 < skyline.haze_strength(None) < 0.5  # no forecast: a faint, neutral sky
    assert 'stop-opacity="0.66' in skyline.svg(80) and 'stop-opacity="0.16' in skyline.svg(10)
