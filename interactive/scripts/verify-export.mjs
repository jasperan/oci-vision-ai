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
  .replace(/<[^>]+>/g, " ").replace(/&#x27;/g, "'").replace(/\s+/g, " ").replace(/ ([,.:])/g, "$1");
const expect = (what, found) => { if (!found) problems.push(what); };
const says = (phrase) => expect(`the text "${phrase}"`, text.includes(phrase));

// Counts and scores that follow from the data.
const objects = load("responses/waterhole_detection.json").image_objects;
const labelled = load("ground_truth/waterhole_detection.json").objects;
const percent = (value) => `${(value * 100).toFixed(1)}%`;
says(`returned ${objects.length} boxes`);
says(`${labelled.length} labelled animals`);
for (const { name, confidence } of objects) says(`${name} ${percent(confidence)}`);
says(`of ${load("responses/departures_board_text.json").image_text.lines.length}, in response order`);
for (const { confidence, quality_score } of load("responses/apollo11_crew_faces.json").detected_faces) {
  says(`${percent(confidence)}, quality ${percent(quality_score)}`);
}

// The figures "eval --demo", "compare --demo" and "workflow receipt --demo" print. The page computes its own in
// TypeScript, so a mismatch means the two implementations have drifted apart.
says("precision is 62.5% and recall is 45.5%");
says("5 right 3 wrong 6 missed");
says("0.53");
says("Precision reaches 100% there because only two boxes are left, and recall is down to 18.2%");
says("Elephant Camel 89.2% Horse 85.2%, Camel 78.9%");
says("Springbok, far left Giraffe 86.7% Bird 79.5%");
says("The line items come to 300.00");
says("The page says 500.00");
says("TRIPLE SEZ FRIED RICE, 200.00, is in the table but missing from the line items.");

// Sentences whose wording, not just their numbers, depends on the data.
says("The camel outranks three correct boxes");
says("Two of the six did get a box");
says("All nine lines that score under 75%");
const boxOf = ({ bounding_polygon: { normalized_vertices: v } }) => {
  const xs = v.map(({ x }) => x), ys = v.map(({ y }) => y);
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
};
const shared = ([l, t, r, b], [l2, t2, r2, b2]) =>
  Math.max(0, Math.min(r, r2) - Math.max(l, l2)) * Math.max(0, Math.min(b, b2) - Math.max(t, t2));
const area = (box) => shared(box, box);
const animals = labelled.map(boxOf), found = objects.map(boxOf);
const boxed = (animal) => found.some((box) => shared(animal, box) / (area(animal) + area(box) - shared(animal, box)) >= 0.5);
const crowded = (animal) => animals.some((other) => other !== animal && shared(animal, other) > 0);
expect("animals without a box to be crowded ones, as the page says", animals.every((animal) => boxed(animal) || crowded(animal)));

// Every photo shown is credited, with its links.
const waterholeSections = 4;
for (const { id, credit } of load("manifest.json").images.filter(({ id }) => id !== "waterhole_small")) {
  const line = `Photo: ${credit.author}, ${credit.license}, ${credit.changes}`;
  const shown = text.split(line).length - 1;
  expect(`the credit "${line}"`, shown === (id === "waterhole" ? waterholeSections : 1));
  expect(`a link to the source of ${id}`, html.includes(`href="${credit.url}"`));
  if (credit.license_url) expect(`a link to the license of ${id}`, html.includes(`href="${credit.license_url}"`));
}

// Links back to the inspector, and assets that resolve under the published folder.
for (const href of ["../", "../compare.html", "https://github.com/jasperan/oci-vision-ai"]) {
  expect(`a link to ${href}`, html.includes(`href="${href}"`));
}
const assets = new Set([...html.matchAll(/(?:src|href)="(\/[^"?]*)/g)].map((match) => match[1]));
expect("four photos", [...assets].filter((asset) => asset.endsWith(".jpg")).length === 4);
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
