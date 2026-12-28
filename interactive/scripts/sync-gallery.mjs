// Copy the bundled images, responses, labels, credits and fonts out of the Python package, which owns them.
import { cpSync, rmSync } from "node:fs";
import path from "node:path";

const root = path.join(import.meta.dirname, "..");
const source = path.join(root, "..", "src", "oci_vision");
const target = path.join(root, "src", "gallery");

rmSync(target, { recursive: true, force: true });
for (const entry of ["images", "responses", "ground_truth", "manifest.json"]) {
  cpSync(path.join(source, "gallery", entry), path.join(target, entry), { recursive: true });
}
cpSync(path.join(source, "viewer", "static", "fonts"), path.join(target, "fonts"), { recursive: true });
