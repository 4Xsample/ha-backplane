"""Translation files and frontend card i18n checks."""

import json
import pathlib
import re
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
COMP = ROOT / "custom_components" / "backplane"
BACKEND_TR = COMP / "translations"
FRONTEND_TR = COMP / "www" / "lang"
CARD_JS = COMP / "www" / "backplane-card.js"


def _flatten(obj, prefix=""):
    out = {}
    for k, v in obj.items():
        path = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            out.update(_flatten(v, path))
        else:
            out[path] = v
    return out


def _placeholders(text):
    return sorted(re.findall(r"\{[^}]+\}", str(text)))


def test_backend_translations_match_strings():
    strings = _flatten(json.loads((COMP / "strings.json").read_text(encoding="utf-8")))
    files = sorted(BACKEND_TR.glob("*.json"))
    assert {f.stem for f in files} >= {"en", "de", "ca"}
    for path in files:
        raw = path.read_bytes()
        assert b"\r\n" not in raw, f"CRLF in {path.name}"
        data = _flatten(json.loads(raw.decode("utf-8")))
        assert set(data) == set(strings), f"{path.name}: key mismatch"
        for key, ref in strings.items():
            assert _placeholders(data[key]) == _placeholders(ref), f"{path.name}:{key}"


def test_frontend_translations_match_english_template():
    en_path = FRONTEND_TR / "en.json"
    en = json.loads(en_path.read_text(encoding="utf-8"))
    files = sorted(FRONTEND_TR.glob("*.json"))
    assert {f.stem for f in files} >= {"en", "de", "ca"}
    for path in files:
        raw = path.read_bytes()
        assert b"\r\n" not in raw, f"CRLF in {path.name}"
        data = json.loads(raw.decode("utf-8"))
        assert set(data) == set(en), f"{path.name}: missing={set(en) - set(data)} extra={set(data) - set(en)}"
        for key, ref in en.items():
            assert isinstance(data[key], str) and data[key], f"{path.name}:{key} empty"
            assert _placeholders(data[key]) == _placeholders(ref), f"{path.name}:{key}"


def test_card_js_keys_match_frontend_en_json():
    en = json.loads((FRONTEND_TR / "en.json").read_text(encoding="utf-8"))
    src = CARD_JS.read_text(encoding="utf-8")
    # Strip the I18N_EN definition itself so we only inspect usage sites in code
    body = re.sub(r"const I18N_EN = \{.*?\n\};", "", src, count=1, flags=re.S)
    used = set(re.findall(r'"((?:common|grade|card|editor|map)\.[a-z0-9_.]+)"', body))
    # dynamic grade keys: grade.healthy / grade.warning / grade.critical
    used.update({"grade.healthy", "grade.warning", "grade.critical"})
    missing = used - set(en)
    unused = set(en) - used
    assert not missing, f"Keys referenced in backplane-card.js missing from www/lang/en.json: {sorted(missing)}"
    assert not unused, f"Unused keys in www/lang/en.json: {sorted(unused)}"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_inline_i18n_en_matches_en_json():
    en = json.loads((FRONTEND_TR / "en.json").read_text(encoding="utf-8"))
    script = """
    const fs = require("fs");
    global.HTMLElement = class {};
    global.customElements = { get: () => true, define: () => {} };
    global.window = {};
    const src = fs.readFileSync(process.argv[1], "utf8");
    const out = new Function(`${src}; return I18N_EN;`)();
    process.stdout.write(JSON.stringify(out));
    """
    res = subprocess.run(["node", "-e", script, str(CARD_JS)], capture_output=True, text=True, check=True)
    inline = json.loads(res.stdout)
    assert inline == en


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_card_and_map_render_in_en_de_ca_and_fallback():
    script = """
    const fs = require("fs");
    const path = require("path");
    global.HTMLElement = class {};
    global.customElements = { get: () => true, define: () => {} };
    global.window = {};
    const cardPath = process.argv[1];
    const langDir = process.argv[2];
    const src = fs.readFileSync(cardPath, "utf8");
    const de = JSON.parse(fs.readFileSync(path.join(langDir, "de.json"), "utf8"));
    const ca = JSON.parse(fs.readFileSync(path.join(langDir, "ca.json"), "utf8"));

    const out = new Function("de", "ca", `${src}
      I18N_CACHE.de = de;
      I18N_CACHE.ca = ca;

      const states = {
        "sensor.sw_backplane": {
          state: "1",
          last_updated: "t",
          attributes: {
            backplane: true,
            system: { name: "sw1", model: "SG350-28", host: "10.0.0.1", uptime: 3600 },
            ports: [{ i: 1, n: "1", k: "eth", up: true, adm: true, spd: 1000, in: 1000, out: 500 }],
            totals: { up: 1, total: 1, in: 1000, out: 500 },
            health: { score: 100, grade: "healthy", findings: [] },
            conn: { online: true },
          },
        },
      };

      const renderBoth = (language) => {
        const hass = { language, states };
        const card = new BackplaneCard();
        card._config = { entities: ["sensor.sw_backplane"] };
        card._items = [{ entity: "sensor.sw_backplane" }];
        card._hass = hass;
        const swHtml = card._renderSwitch({ entity: "sensor.sw_backplane" });

        const map = new BackplaneMap();
        map._config = { entities: ["sensor.sw_backplane"] };
        map._hass = hass;
        map._graph = buildMapGraph(hass, map._config);
        map._lay = layoutMap(map._graph, "vertical", {}, false);
        const sideHtml = map._sidePanel();
        return { swHtml, sideHtml, title: bpT(hass, "map.title") };
      };

      return {
        en: renderBoth("en"),
        de: renderBoth("de-DE"),
        ca: renderBoth("ca-ES"),
        fallback: renderBoth("ja"),
      };
    `)(de, ca);
    process.stdout.write(JSON.stringify(out));
    """
    res = subprocess.run(["node", "-e", script, str(CARD_JS), str(FRONTEND_TR)], capture_output=True, text=True, check=True)
    data = json.loads(res.stdout)

    assert "Neighbours &amp; devices" in data["en"]["swHtml"]
    assert "All ports and hardware healthy" in data["en"]["swHtml"]
    assert "Overview" in data["en"]["sideHtml"]
    assert data["en"]["title"] == "Network map"

    assert "Nachbarn &amp; Geräte" in data["de"]["swHtml"]
    assert "Alle Ports und Hardware in Ordnung" in data["de"]["swHtml"]
    assert "Übersicht" in data["de"]["sideHtml"]
    assert data["de"]["title"] == "Netzwerkkarte"

    assert "Veïns i dispositius" in data["ca"]["swHtml"]
    assert "Tots els ports i el maquinari estan bé" in data["ca"]["swHtml"]
    assert "Resum" in data["ca"]["sideHtml"]
    assert data["ca"]["title"] == "Mapa de xarxa"

    # Unknown language falls back to English
    assert data["fallback"] == data["en"]
