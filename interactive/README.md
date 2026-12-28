# How to read a vision API response

One page that teaches what the parts of an OCI Vision response mean and how far to trust them. It is
published at `https://jasperan.github.io/oci-vision-ai/learn/`, next to the inspector.

| Section | Data | What you can do |
| --- | --- | --- |
| Opening | Street dogs, recorded OCI response | Select any of the 11 detections and read its JSON |
| A box counts when it overlaps enough | Street dogs, hand labels | Drag a box over a labelled dog and watch IoU |
| The bull outranks five correct boxes | 10 scored detections, 17 labels | Move the confidence threshold and see precision, recall and the missed dogs |
| One dog, two answers | The Bear and Dog boxes | Compare three rules for overlapping boxes |
| Text comes back as four corners | Departures board, stand-in | Step through 42 lines and straighten each one |
| A face is a box and five points | Apollo 11 crew, stand-in | Align three faces by their eyes |
| Read correctly, added up wrong | Two invoices, stand-in | Redo the sums and see which one fails |

## Run it

```bash
cd interactive
npm ci
npm run dev
```

Open `http://localhost:3000`. The header links point at the inspector, so they only work once published.

## Build and check

```bash
npm run build
npm run lint
npm run verify:export
```

The export goes to `out/` and expects to be served from `/oci-vision-ai/learn/`. `verify:export` checks the
page text against the gallery files, checks the scores against what `oci-vision eval --demo` prints, and
checks that every linked asset exists.

## Where the data comes from

`scripts/sync-gallery.mjs` runs before `dev` and `build`. It copies images, responses, hand labels and fonts
from `../src/oci_vision` into `src/gallery/`, which git ignores. Change the originals, never the copies.

Numbers in the text and widgets are computed from those files. `src/data/vision.ts` follows the matching rules
in `src/oci_vision/eval/detection.py`, and `src/data/gallery.ts` redoes the invoice sums.
