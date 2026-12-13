"""Network map card (v0.10.0): graph from LLDP / MAC tables, layout, escaping."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

HARNESS = Path(__file__).parent / "map_harness.js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def port(i, n, up=True, spd=1000, **kw):
    p = {"i": i, "n": n, "k": kw.pop("k", "eth"), "up": up, "spd": spd if up else 0, "in": kw.pop("inn", 0), "out": kw.pop("out", 0)}
    p.update(kw)
    return p


def dev(name, ports, online=True, **sys):
    return {
        "state": "ok" if online else "unavailable",
        "last_updated": "t",
        "attributes": {
            "backplane": True,
            "friendly_name": f"{name} Backplane",
            "system": {"name": name, **sys},
            "ports": ports,
            "conn": {"online": online, "down_now": 0 if online else 600},
            "health": {"score": 100, "grade": "healthy", "findings": []},
        },
    }


STATES = {
    "sensor.gw_backplane": dev("HeartOfGold", [
        port(3, "wan", inn=1000, out=1000, u=4),
        port(4, "lan2", u=62, nb={"name": "pve-01.pve", "port": "nic0", "descr": "Debian GNU/Linux 13", "ip": "10.0.0.10"}),
        port(6, "lan4", mac_n=5),
    ], descr="Linux home-gw 6.12.0 #1 SMP"),
    "sensor.core_backplane": dev("core-sw", [
        port(1, "1", nb={"name": "isp-box", "port": "LAN:1", "descr": "FRITZ!Box 6490 Cable", "ip": "10.1.1.1", "switch": True}),
        port(5, "5", nb={"name": "edge-sw", "port": "24", "ip": "10.1.1.8"}),
        port(9, "9", mac_n=3),
        port(23, "23", lag="Trk1", u=6, nb={"name": "access-sw", "port": "23"}),
        port(24, "24", lag="Trk1", u=5, nb={"name": "access-sw", "port": "24"}),
        port(54, "Trk1", k="lag", spd=2000, u=5.5, mem=["23", "24"]),
    ]),
    "sensor.access_backplane": dev("access-sw", [
        port(2, "2", mac_n=4),
        port(23, "23", lag="Trk1", nb={"name": "core-sw", "port": "23"}),
        port(24, "24", lag="Trk1", nb={"name": "core-sw", "port": "24"}),
        port(54, "Trk1", k="lag", spd=2000, mem=["23", "24"]),
    ]),
    "sensor.edge_backplane": dev("edge-sw", [port(24, "24", nb={"name": "core-sw", "port": "5"})], online=False),
}
CONFIG = {
    "vpn": {"label": "Tailscale"},
    "sites": [
        {"name": "Site A", "entities": ["sensor.gw_backplane"]},
        {"name": "Site B", "entities": ["sensor.core_backplane", "sensor.access_backplane", "sensor.edge_backplane"]},
    ],
}


def run(states=STATES, config=CONFIG, **extra):
    data = json.dumps({"states": states, "config": config, **extra})
    out = subprocess.run(["node", str(HARNESS)], input=data, capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def test_graph_devices_neighbours_uplinks_and_clients():
    r = run()
    nodes = {n["id"]: n for n in r["nodes"]}
    # router with the default OpenWrt sysName gets the hostname from sysDescr
    assert nodes["d:sensor.gw_backplane"]["name"] == "home-gw"
    assert nodes["i:d:sensor.gw_backplane"]["kind"] == "internet"
    assert nodes["x:10.0.0.10"]["name"] == "pve-01"
    assert nodes["x:10.1.1.1"]["gateway"] is True
    assert nodes["i:x:10.1.1.1"]["kind"] == "internet"
    assert nodes["c:d:sensor.gw_backplane"]["count"] == 5
    assert nodes["c:d:sensor.core_backplane"]["count"] == 3
    assert nodes["c:d:sensor.access_backplane"]["count"] == 4
    assert nodes["d:sensor.gw_backplane"]["site"] == "s0"
    assert nodes["x:10.1.1.1"]["site"] == "s1"


def test_trunk_is_one_edge_and_offline_link_is_down():
    r = run()
    edges = {e["id"]: e for e in r["edges"]}
    trunk = edges["d:sensor.access_backplane|d:sensor.core_backplane"]
    assert trunk["trunk"] and trunk["count"] == 2 and trunk["lag"] == "Trk1" and trunk["spd"] == 2000
    down = edges["d:sensor.core_backplane|d:sensor.edge_backplane"]
    assert down["down"] is True
    assert edges["d:sensor.gw_backplane|x:10.0.0.10"]["util"] == 62
    assert len([e for e in r["edges"] if "access" in e["id"] and "core" in e["id"]]) == 1


def test_tree_layout_puts_uplink_on_top_and_sites_apart():
    r = run()
    pos = r["pos"]
    assert pos["i:d:sensor.gw_backplane"]["y"] < pos["d:sensor.gw_backplane"]["y"] < pos["x:10.0.0.10"]["y"]
    assert pos["x:10.1.1.1"]["y"] < pos["d:sensor.core_backplane"]["y"] < pos["d:sensor.access_backplane"]["y"]
    a, b = r["frames"]
    assert a["name"] == "Site A" and b["name"] == "Site B"
    assert a["x"] + a["w"] < b["x"]
    narrow = run(narrow=True)["frames"]
    assert narrow[0]["y"] + narrow[0]["h"] < narrow[1]["y"]
    horizontal = run(config={**CONFIG, "layout": "horizontal"})["pos"]
    assert horizontal["i:d:sensor.gw_backplane"]["x"] < horizontal["d:sensor.gw_backplane"]["x"]


def test_svg_has_trunk_badge_down_marker_and_vpn():
    svg = run()["svg"]
    assert "Trk1 · 2×1G" in svg
    assert "down" in svg
    assert "Tailscale" in svg
    assert "SITE A" in svg


def test_hide_names_replaces_names_and_sites():
    r = run(anon=True)
    svg = r["svg"] + r["side"]
    for real in ("home-gw", "core-sw", "access-sw", "pve-01", "isp-box", "10.0.0.10"):
        assert real not in svg
    assert "SITE A" in svg and "gw-01" in svg and "sw-01" in svg


def test_untrusted_text_is_escaped():
    evil = '<img src=x onerror=alert(1)>"\'&'
    states = json.loads(json.dumps(STATES))
    states["sensor.core_backplane"]["attributes"]["system"]["model"] = evil
    states["sensor.core_backplane"]["attributes"]["ports"][0]["nb"] = {"name": evil, "port": evil, "descr": evil, "ip": evil}
    states["sensor.core_backplane"]["attributes"]["ports"][2]["n"] = evil
    states["sensor.core_backplane"]["attributes"]["ports"][2]["mac"] = [{"m": "x", "n": evil}]
    config = {**CONFIG, "title": evil, "vpn": {"label": evil}}
    config["sites"] = [{"name": evil, "entities": c["entities"]} for c in CONFIG["sites"]]
    for sel in (None, {"type": "node", "id": f"x:{evil.lower()}"}, {"type": "node", "id": "c:d:sensor.core_backplane"}):
        r = run(states=states, config=config, sel=sel)
        text = r["svg"] + r["side"]
        assert "<img" not in text and "onerror=alert" not in text.replace("onerror=alert(1)&gt;", "")
        assert '"\'&' not in text


def test_only_wan_ports_with_link_carry_the_uplink():
    states = {"sensor.gw_backplane": dev("gw", [
        port(4, "WAN/LAN1", u=1),
        port(5, "WAN/LAN2", up=False),
        port(7, "LAN8"),
    ])}
    r = run(states=states, config={"entities": ["sensor.gw_backplane"]})
    wan = [e for e in r["edges"] if e["kind"] == "wan"]
    assert len(wan) == 1 and wan[0]["down"] is False
