# How to read a vision API response

One page that teaches what the parts of an OCI Vision response mean and how far to trust them. It is
published at `https://jasperan.github.io/oci-vision-ai/learn/`, next to the inspector.

| Section | Data | What you can do |
| --- | --- | --- |
| Opening | Waterhole, object detection | Select any of the 9 detections and read its JSON |
| A box counts when it overlaps enough | Waterhole, hand labels | Drag a box over a labelled springbok and watch IoU |
| The camel outranks three correct boxes | 8 scored detections, 11 labels | Move the confidence threshold and see precision, recall and the missed animals |
| Two names for one animal | The Deer and Giraffe boxes, photo labels, the photo at 512 px | Compare three clean-up rules |
| Text comes back as four corners | Departures board, text detection | Step through 58 lines and straighten each one |
| A face is a box and five points | Apollo 11 crew, face detection | Align three faces by their eyes |
| The bill is right, the reading is not | Restaurant bill, Document Understanding | Redo the sums and see which one fails |

Every photo is real and every response was recorded from OCI. The page credits each photo from the gallery
manifest. The waterhole photo is by Pavel Špindler, CC BY 3.0, resized.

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
page text against the gallery files, checks the scores and sums against what the CLI prints with `--demo`, and
checks that every photo is credited and every linked asset exists.

## Where the data comes from

`scripts/sync-gallery.mjs` runs before `dev` and `build`. It copies images, responses, hand labels, credits and fonts
from `../src/oci_vision` into `src/gallery/`, which git ignores. Change the originals, never the copies.

Numbers in the text and widgets are computed from those files. `src/data/vision.ts` follows the matching rules
in `src/oci_vision/eval/detection.py`, and `src/data/gallery.ts` redoes the sums on the bill.
