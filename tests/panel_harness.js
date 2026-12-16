// Renders one front panel of backplane-card.js in node and prints the SVG.
const fs = require("fs");
const path = require("path");
global.HTMLElement = class {};
global.customElements = { get: () => true, define: () => {} };
global.window = {};
const src = fs.readFileSync(path.join(__dirname, "..", "custom_components", "backplane", "www", "backplane-card.js"), "utf8");
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const out = new Function("input", `${src}
  const card = new BackplaneCard();
  card._config = input.config || {};
  card._vctx = null;
  const sys = input.sys || { manufacturer: "Demo", model: "demo-sw" };
  return card._renderPanel(input.item || { entity: "sensor.demo" }, sys, input.ports, {}, null, [], null, input.part || 0);
`).call(null, input);
process.stdout.write(out);
