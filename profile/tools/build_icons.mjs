// Dev helper (not used at render time): npm i simple-icons && node build_icons.mjs <out.json>
// Writes profile/icons.json -> { slug: { title, hex, path[, stroke][, evenodd] } }
import * as si from "simple-icons";
import { writeFileSync } from "node:fs";
const slugs = ["python","javascript","html5","css","react","redux","nodedotjs","vite","jsonwebtokens","springboot","fastapi",
  "apachemaven","postgresql","mysql","pandas","numpy","scikitlearn","jupyter","git","github","githubactions","postman",
  "intellijidea","swagger","opencv","docker","leetcode"];
const out = {};
for (const slug of slugs) {
  const icon = Object.values(si).find((v) => v && v.slug === slug);
  if (!icon) { console.error("missing", slug); continue; }
  out[slug] = { title: icon.title, hex: icon.hex, path: icon.path };
}
// Original glyphs (24x24 grid) for marks that simple-icons does not ship.
out["java"] = { title: "Java", hex: "E76F00", stroke: true,
  path: "M8.5 3.2c1.6 1.5-1.4 2.4.3 4M12.2 2.4c1.9 1.7-1.6 2.7.2 4.6M5 11.2h11v3.3a4 4 0 0 1-4 4H9a4 4 0 0 1-4-4zM16 12.2h1.3a2 2 0 0 1 0 4H16M4 21h13" };
out["linkedin"] = { title: "LinkedIn", hex: "0A66C2", evenodd: true,
  path: "M4.5 3h15A1.5 1.5 0 0 1 21 4.5v15a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 19.5v-15A1.5 1.5 0 0 1 4.5 3zM6 10v8h2.5v-8zM7.25 6.2a1.45 1.45 0 1 0 0 2.9 1.45 1.45 0 0 0 0-2.9zM10.5 10v8H13v-4.3c0-1.1.6-1.8 1.5-1.8s1.3.6 1.3 1.7V18h2.5v-4.9c0-2-1.1-3.3-2.9-3.3-1.1 0-1.9.5-2.4 1.2V10z" };
writeFileSync(process.argv[2], JSON.stringify(out));
console.log("icons:", Object.keys(out).length);
