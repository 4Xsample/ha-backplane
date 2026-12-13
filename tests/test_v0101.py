"""Network map (v0.10.1): VPN as chain, mesh, star or explicit links between sites."""

import re

from test_v0100 import STATES, dev, port, run

STATES3 = dict(STATES)
STATES3["sensor.gw3_backplane"] = dev("gw-03", [port(1, "wan", inn=10, out=10), port(2, "lan1", mac_n=2)], descr="Linux gw-03 6.6 #1")


def cfg(**vpn):
    return {
        "vpn": {"label": "Tailscale", **vpn},
        "sites": [
            {"name": "Site A", "entities": ["sensor.gw_backplane"]},
            {"name": "Site B", "entities": ["sensor.core_backplane", "sensor.access_backplane", "sensor.edge_backplane"]},
            {"name": "Site C", "entities": ["sensor.gw3_backplane"]},
        ],
    }


def labels(svg):
    """(x, y) of every VPN label pill."""
    out = []
    for g in re.findall(r'<g class="vpn".*?</g>', svg, re.S):
        m = re.search(r'<text x="([-\d.]+)" y="([-\d.]+)"', g)
        out.append((float(m.group(1)), float(m.group(2))))
    return out


def no_overlap(pts):
    for i, a in enumerate(pts):
        for b in pts[i + 1:]:
            assert abs(a[0] - b[0]) > 90 or abs(a[1] - b[1]) > 24, (a, b)


def test_three_sites_three_frames():
    r = run(STATES3, cfg())
    assert [f["name"] for f in r["frames"]] == ["Site A", "Site B", "Site C"]


def test_chain_is_default_and_backward_compatible():
    r = run(STATES3, cfg())
    assert r["svg"].count('class="vpn"') == 2
    r2 = run(STATES3, {**cfg(), "vpn": True})
    assert r2["svg"].count('class="vpn"') == 2


def test_mesh_connects_every_pair_without_label_overlap():
    for narrow in (False, True):
        for layout in ("vertical", "horizontal"):
            c = cfg(mode="mesh")
            c["layout"] = layout
            r = run(STATES3, c, narrow=narrow)
            assert r["svg"].count('class="vpn"') == 3
            no_overlap(labels(r["svg"]))


def test_star_uses_named_hub():
    r = run(STATES3, cfg(mode="star", hub="site c"))
    assert r["svg"].count('class="vpn"') == 2
    # unknown hub falls back to the first site
    r = run(STATES3, cfg(mode="star", hub="nope"))
    assert r["svg"].count('class="vpn"') == 2


def test_explicit_links_with_own_latency():
    states = dict(STATES3)
    states["sensor.lat_ac"] = {"state": "187.4", "attributes": {}}
    r = run(states, cfg(links=[{"from": "Site A", "to": "Site C", "latency_entity": "sensor.lat_ac"}, {"from": "Site A", "to": "Nowhere"}]))
    assert r["svg"].count('class="vpn"') == 1
    assert "187 ms" in r["svg"]


def test_link_label_is_escaped():
    r = run(STATES3, cfg(links=[{"from": "Site A", "to": "Site B", "label": "<img src=x onerror=alert(1)>"}]))
    assert "<img" not in r["svg"]
    assert "&lt;img" in r["svg"]


def test_site_without_router_uses_isp_gateway():
    # Site B has no router of its own, the ISP box found over LLDP ends the VPN line
    r = run(STATES3, cfg())
    gw = r["pos"]["x:10.1.1.1"]
    ends = []
    for d in re.findall(r'<g class="vpn" data-vpn="1"><path d="([^"]+)"', r["svg"]):
        nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", d)]
        ends += [(nums[0], nums[1]), (nums[-2], nums[-1])]
    assert any(abs(y - gw["y"]) < 0.01 and abs(abs(x - gw["x"]) - 78) < 0.01 for x, y in ends)
