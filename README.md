# OCI Vision inspector

See every result [OCI Vision](https://docs.oracle.com/en-us/iaas/Content/vision/using/home.htm) returns on your image, with its confidence, and score it against your own labels.

You will want to. Here it is 89.2% sure that an elephant is a camel:

<a href="https://jasperan.github.io/oci-vision-ai/"><img src="docs/images/studio.webp" width="100%" alt="The studio showing a photo of a waterhole in Namibia with a box around each detected animal. The elephant is labelled Camel 89.2%. The view switches from the raw response to a comparison with hand labels, then the confidence threshold is dragged up until the wrong labels disappear along with most of the right ones."></a>

<sub>Photo: [Pavel Špindler](https://commons.wikimedia.org/wiki/File:Napajedlo_v_Okaukuejo,_Etosha_-_Namibie_-_panoramio.jpg), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/), resized, with results drawn on it. The same photo appears in the screenshots below.</sub>

It works from a browser, a terminal or Python, and covers labels, objects, text, faces and documents.

**[Open the studio in your browser](https://jasperan.github.io/oci-vision-ai/)**, or run it yourself. Demo mode replays responses recorded from OCI, so you do not need an Oracle Cloud account.

```bash
git clone https://github.com/jasperan/oci-vision-ai && cd oci-vision-ai
pip install -e .
oci-vision web --demo
```

## What it is good for

### Measure a response, not just look at it

OCI Vision returned 9 boxes for the photo above. We labelled 11 animals in it by hand: 10 springbok and the elephant. The tree is not scored, because we did not label trees. Of the other 8 boxes, 5 are right and 3 are wrong.

```console
$ oci-vision eval --demo

Detection against ground truth  IoU ≥ 0.5
  Class     Labelled  Predicted  Correct  Precision  Recall    AP
  Camel            0          1        0       0.0%     n/a   n/a
  Deer            10          5        5     100.0%   50.0%  0.50
  Elephant         1          0        0        n/a    0.0%  0.00
  Giraffe          0          2        0       0.0%     n/a   n/a
  All             11          8        5      62.5%   45.5%

Right box, wrong label  3
  Elephant called Camel at 89.2% confidence
  Deer called Giraffe at 86.7% confidence
  Deer called Giraffe at 81.5% confidence
```

Raising the threshold past 89.2% removes all three mistakes and leaves 2 of the 11 animals. Lowering it finds nothing more: four springbok were never returned.

To score your own image, save the result with `oci-vision analyze photo.jpg -f json -o result.json`, and list what is really there in a second file:

```json
{
  "evaluated_classes": ["Dog", "Car", "Van"],
  "objects": [
    {
      "name": "Dog",
      "bounding_polygon": {
        "normalized_vertices": [{"x": 0.1, "y": 0.2}, {"x": 0.4, "y": 0.2}, {"x": 0.4, "y": 0.9}, {"x": 0.1, "y": 0.9}]
      }
    }
  ]
}
```

Then run `oci-vision eval detection result.json truth.json`. Coordinates are fractions of the width and height. Predictions outside `evaluated_classes` are ignored; leave the list out to score them all.

### Check that a receipt adds up

`oci-vision document` reads fields and tables, then redoes the arithmetic. This bill is correct: its rows add up to the 500.00 it states. The line items that OCI returned for it come to 300.00, because one dish is missing from them. The check says which one.

<img src="docs/images/studio-receipt.webp" width="100%" alt="A photographed restaurant bill with its fields outlined. The panel says the line items come to 300.00 where the page says 500.00, because Triple Sez Fried Rice, 200.00, is in the table but missing from the line items. That amount is marked on the bill.">

The check allows for discounts, shipping, several taxes and tax-inclusive prices, and stays silent when it cannot account for every amount.

### See what changed between two images

`oci-vision compare` lists the differences, and the studio points at them. Here is the same photo sent at 2048 and at 512 pixels wide. At 512 pixels three of the objects go unfound, and the elephant becomes a horse as well as a camel.

<img src="docs/images/studio-compare.webp" width="100%" alt="The waterhole photo at two sizes, side by side. The boxes whose labels differ are outlined on both, and listed in a table underneath.">

For documents it names the fields and table cells that changed.

### Stay in the terminal

`oci-vision cockpit` is the same inspector in a terminal, with the image drawn in block characters.

<img src="docs/images/cockpit.webp" width="100%" alt="The terminal cockpit: a list of images on the left, the waterhole photo with coloured boxes in the middle, and labels and objects on the right.">

## Use it on your own images

Install the OCI SDK, set up credentials once, and leave out `--demo`:

```bash
pip install -e ".[live]"
oci setup config            # from the OCI CLI; writes ~/.oci/config
oci-vision config           # checks it
oci-vision analyze photo.jpg
```

Your group needs a policy for each service you use, in the tenancy's root compartment:

```text
allow group <name> to use ai-service-vision-family in tenancy
allow group <name> to use ai-service-document-family in tenancy
```

Images can also come from Object Storage as `oci://bucket/object` or `oci://bucket@namespace/object`. The usual variables work: `OCI_CLI_PROFILE`, `OCI_CLI_CONFIG_FILE`, and `OCI_VISION_COMPARTMENT_ID` if you do not want to use the tenancy root.

Oracle bills each feature you request. Classification, detection, text and faces go out in one request, documents in a second. `--document-type receipt` (or `passport`, `payslip` and so on) tells Document Understanding which keys to look for; the default is `invoice`. The web studio sends nothing until you choose an image.

## Commands

| Command | What it does |
| --- | --- |
| `analyze IMAGE` | Every feature, or `--features detection,text` |
| `classify` `detect` `ocr` `faces` `document` | One feature |
| `compare LEFT RIGHT` | Changed objects, fields and cells |
| `batch IMAGE...` | Totals over several images |
| `workflow receipt\|shelf\|inspection\|archive-search` | One answer: does it add up, what is there, which document says this |
| `eval [KIND] [PREDICTIONS TRUTH]` | Precision, recall, F1, AP, and which labels were confused |
| `web` `cockpit` | The inspector, in a browser or a terminal |
| `showcase --output-dir DIR` | A static copy of the studio that any web host can serve |
| `record-demo IMAGE --feature F` | Save a real response so `--demo` can replay it |

Results print as text. Add `--output-format json` for the data, or `html` for a report: one file that holds the image and the full inspector, and opens without a network.

```bash
oci-vision analyze waterhole.jpg --demo --output-format html --output waterhole.html
oci-vision analyze waterhole.jpg --demo --save-overlay overlay.png
oci-vision compare waterhole.jpg waterhole_small.jpg --demo
oci-vision workflow receipt restaurant_bill.jpg --demo
oci-vision showcase --demo --output-dir site
```

## Python

```python
from oci_vision import VisionClient

client = VisionClient(demo=True)  # VisionClient() calls OCI
report = client.analyze("waterhole.jpg", features=["detection"], threshold=0.9)

for obj in report.detection.objects:
    print(obj.name, f"{obj.confidence:.1%}", obj.bounding_polygon.position)
```

Results are Pydantic models, the same ones in demo and live mode. `client.raw(image)` returns OCI's response untouched. Metrics are in `oci_vision.eval`, drawing in `oci_vision.core.renderer`.

## The demo photos

All of them are real photos, and every result is the unedited response OCI returned for that file in December 2026.

| Image | Recorded from | Photo |
| --- | --- | --- |
| `waterhole.jpg` | OCI Vision, classification 2.2.15 and detection 2.0.11 | [Pavel Špindler](https://commons.wikimedia.org/wiki/File:Napajedlo_v_Okaukuejo,_Etosha_-_Namibie_-_panoramio.jpg), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/), resized |
| `waterhole_small.jpg` | OCI Vision, detection 2.0.11 | The same, 512 pixels wide |
| `departures_board.jpg` | OCI Vision, text 1.6.259 | [Warren LeMay](https://commons.wikimedia.org/wiki/File:Departures_Board,_TWA_Flight_Center,_John_F._Kennedy_International_Airport,_Jamaica,_Queens,_New_York_City,_NY_(48589192556).jpg), CC0, cropped and resized |
| `apollo11_crew.jpg` | OCI Vision, faces 2.0.13 | [NASA](https://commons.wikimedia.org/wiki/File:Apollo_11_Crew.jpg), public domain, resized |
| `restaurant_bill.jpg` | OCI Document Understanding 2.0.34 | [Sakurakat](https://commons.wikimedia.org/wiki/File:Bill_Vishwanand_2026-01-28.jpg), CC0, resized |

We drew the labels for `waterhole.jpg` by hand, around every animal at least 75 pixels on its shorter side. That leaves out the herd at the water. Springbok are antelopes; they are labelled Deer, the closest class the detector used, so calling one a deer counts as right.

One photo is an example, not a benchmark. It tells you to measure the model on your own images, and nothing about how it does in general. [`scripts/record_gallery.py`](scripts/record_gallery.py) rebuilds the photos and records them again.

## Limits

- OCI Vision takes JPEG and PNG up to 5 MB. Document Understanding takes JPEG, PNG, PDF and TIFF up to 8 MB and five pages. Local files are checked for size and format before anything is sent; page counts and Object Storage files are not.
- A response holds at most 130 labels and 130 objects unless you raise `--max-results`. The tool says so when it hits the limit.
- The web studio has no login. It listens on your machine only and refuses requests that other websites make through your browser. If you change `--host`, put it behind something, and name the host with `--allow-host`.
- The studio takes images. Send PDFs through the command line; fields and tables are read from every page, but nothing is drawn.
- Metrics cover axis-aligned boxes. Rotated polygons are scored by the box around them.
- Local images have been run against the real services, for every feature. Object Storage images, PDFs and custom models have only been tested against a fake SDK.
- The arithmetic check needs a table with an amount column and a labelled total. It says nothing when it cannot check.

## Also here

- [`interactive/`](interactive/): an explainer you can play with, [online here](https://jasperan.github.io/oci-vision-ai/learn/)
- [`notebooks/`](notebooks/): worked examples that run without an account
- [`docs/slides/`](docs/slides/index.html): a ten-minute talk, [online here](https://jasperan.github.io/oci-vision-ai/docs/slides/)
- [`gotui/`](gotui/): a second terminal interface, written in Go, on top of the command line
- [`docs/oracle.md`](docs/oracle.md): keeping runs in Oracle Database 26ai and searching them

## Development

```bash
uv sync --extra dev
uv run pytest          # no network, no credentials
uv run ruff check .
scripts/smoke_test.sh  # builds the wheel and uses it in a clean environment
```

`core/parsing.py` turns OCI's JSON into models, `core/marks.py` turns models into things to draw, and the PNG overlay, terminal and web page all draw that one list. The test suite runs every `--demo` command on this page.

## License

[GPL-3.0](LICENSE). IBM Plex is under the [SIL Open Font License](src/oci_vision/viewer/static/fonts/OFL.txt).
