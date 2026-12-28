// Check the built page against the gallery it teaches from, and that every asset it links exists.
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";

const root = path.join(import.meta.dirname, "..");
const out = path.join(root, "out");
const base = "/oci-vision-ai/learn/";
const gallery = path.join(root, "..", "src", "oci_vision", "gallery");
const load = (file) => JSON.parse(readFileSync(path.join(gallery, file), "utf8"));
const problems = [];

if (!existsSync(path.join(out, "index.html"))) {
  console.error("out/index.html is missing. Run npm run build first.");
  process.exit(1);
}
const html = readFileSync(path.join(out, "index.html"), "utf8");
// What a reader sees: no scripts or tags, and React's text separators removed.
const text = html
  .replace(/<script[\s\S]*?<\/script>|<style[\s\S]*?<\/style>|<!--.*?-->/g, "")
  .replace(/<[^>]+>/g, " ").replace(/&#x27;/g, "'").replace(/\s+/g, " ");
const expect = (what, found) => { if (!found) problems.push(what); };
const says = (phrase) => expect(`the text "${phrase}"`, text.includes(phrase));

// Counts and scores that follow from the data.
const objects = load("responses/street_dogs_detection.json").image_objects;
const labelled = load("ground_truth/street_dogs_detection.json").objects;
const percent = (value) => `${(value * 100).toFixed(1)}%`;
says(`returned ${objects.length} boxes`);
says(`${labelled.length} labelled objects`);
for (const { name, confidence } of objects) says(`${name} ${percent(confidence)}`);
says(`of ${load("responses/departures_board_text.json").image_text.lines.length}, in response order`);
for (const { confidence } of load("responses/apollo11_crew_faces.json").detected_faces) says(percent(confidence));

// The figures "oci-vision eval --demo" and "workflow receipt" print. The page computes its own in
// TypeScript, so a mismatch means the two implementations have drifted apart.
says("precision is 80% and recall is 47%");
says("8 right 2 wrong 9 missed");
says("0.59");
says("The line items come to £1,314.00");
says("The page says £974.00");
expect("three stand-in notices", text.split("Stand-in data, not an OCI response.").length - 1 === 3);

// Links back to the inspector, and assets that resolve under the published folder.
for (const href of ["../", "../compare.html", "https://github.com/jasperan/oci-vision-ai"]) {
  expect(`a link to ${href}`, html.includes(`href="${href}"`));
}
const assets = new Set([...html.matchAll(/(?:src|href)="(\/[^"?]*)/g)].map((match) => match[1]));
expect("four photos (the original invoice loads on request)", [...assets].filter((asset) => asset.endsWith(".jpg")).length === 4);
expect("preloaded fonts", [...assets].some((asset) => asset.endsWith(".woff2")));
for (const asset of assets) {
  expect(`${asset} inside ${base}`, asset.startsWith(base) && existsSync(path.join(out, asset.slice(base.length))));
}
expect("no third-party scripts, styles or fonts", !/<(?:script|link|img)[^>]+(?:src|href)="https?:/.test(html));

if (problems.length) {
  console.error(`The export is missing:\n${problems.map((problem) => `  - ${problem}`).join("\n")}`);
  process.exit(1);
}
console.log(`Export verified: ${objects.length} detections, ${labelled.length} labels, ${assets.size} local assets.`);
