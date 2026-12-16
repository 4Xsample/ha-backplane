"""Front panel: small one-row switches keep all SFP cages in that row (issue #8)."""

import json
import pathlib
import re
import shutil
import subprocess

import pytest

HARNESS = pathlib.Path(__file__).resolve().parent / "panel_harness.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def port(i, name):
    return {"i": i, "n": name, "a": "", "k": "eth", "up": i == 1, "adm": True, "spd": 1000, "in": 0, "out": 0}


def render(ports, sfp, part=0):
    data = {"ports": ports, "config": {"sfp_ports": sfp}, "part": part}
    return subprocess.run(["node", str(HARNESS)], input=json.dumps(data), capture_output=True, text=True, check=True).stdout


def ports_y(svg):
    return {int(m.group(1)): float(m.group(2)) for m in re.finditer(r'data-port="(\d+)"[^>]*transform="translate\([-\d.]+ ([-\d.]+)\)"', svg)}


def height(svg):
    return float(re.search(r'viewBox="0 0 [\d.]+ ([\d.]+)"', svg).group(1))


@pytest.mark.parametrize("sfp", [1, 2, 3, 4])
def test_small_switch_sfp_stay_in_one_row(sfp):
    ports = [port(i, f"Port {i}") for i in range(1, 5)] + [port(4 + k, f"SFP {4 + k}") for k in range(1, sfp + 1)]
    for part in (0, 2):
        svg = render(ports, sfp, part)
        ys = ports_y(svg)
        assert len(ys) == len(ports) or part == 2
        assert len(set(ys.values())) == 1, ys
        # every port fits inside the chassis
        assert max(ys.values()) + 36 <= height(svg)


def test_big_switch_keeps_two_row_sfp():
    ports = [port(i, str(i)) for i in range(1, 29)]
    svg = render(ports, 4)
    ys = ports_y(svg)
    assert len(set(ys[p] for p in range(25, 29))) == 2
