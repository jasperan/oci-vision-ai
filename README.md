# OCI Vision inspector

See every result [OCI Vision](https://docs.oracle.com/en-us/iaas/Content/vision/using/home.htm) returns on your image, with its confidence, and score it against your own labels.

You will want to. Here it is 95.5% sure that a dog is a bull:

<a href="https://jasperan.github.io/oci-vision-ai/"><img src="docs/images/studio.webp" width="100%" alt="The studio showing a street photo with a box around each detected dog. The view switches from the raw response to a comparison with hand labels, then the confidence threshold is dragged up until the wrong labels disappear along with most of the right ones."></a>

It works from a browser, a terminal or Python, and covers labels, objects, text, faces and documents.

**[Open the studio in your browser](https://jasperan.github.io/oci-vision-ai/)**, or run it yourself. Demo mode replays saved responses, so you do not need an Oracle Cloud account.

```bash
git clone https://github.com/jasperan/oci-vision-ai && cd oci-vision-ai
pip install -e .
oci-vision web --demo
```

## What it is good for

### Measure a response, not just look at it

OCI Vision returned 11 boxes for the photo above. We labelled 17 objects in it by hand. Trees were not among them, so the box around the tree is not scored; of the other 10, 8 are right and 2 are wrong. Nine labelled objects have no correct box, including the dog that was called a bull.

```console
$ oci-vision eval --demo

Detection against ground truth  IoU ≥ 0.5
  Class  Labelled  Predicted  Correct  Precision  Recall    AP
  Bear          0          1        0       0.0%     n/a   n/a
  Bull          0          1        0       0.0%     n/a   n/a
  Car           2          2        2     100.0%  100.0%  1.00
  Dog          14          5        5     100.0%   35.7%  0.36
  Van           1          1        1     100.0%  100.0%  1.00
  All          17         10        8      80.0%   47.1%

Right box, wrong label  2
  Dog called Bull at 95.5% confidence
  Dog called Bear at 90.8% confidence
```

Raising the threshold past 95.5% removes both mistakes and leaves 3 of the 17 objects. Lowering it finds nothing more: the other eight dogs were never returned.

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

### Check that an invoice adds up

`oci-vision document` reads fields and tables, then redoes the arithmetic. In this invoice the quantity went from 2 to 3 and nobody updated the totals. The check allows for discounts, shipping, several taxes and tax-inclusive prices, and stays silent when it cannot account for every amount.

<img src="docs/images/studio-invoice.webp" width="100%" alt="An invoice with its fields and table cells outlined. The subtotal is marked in red, and the panel says the line items come to 1,314.00 where the page says 974.00.">

### See what changed between two images

`oci-vision compare` lists the differences by name, and the studio points at them.

<img src="docs/images/studio-compare.webp" width="100%" alt="Two versions of an invoice side by side. The changed quantity, amount and issue date are outlined on both, and listed in a table underneath.">

### Stay in the terminal

`oci-vision cockpit` is the same inspector in a terminal, with the image drawn in block characters.

<img src="docs/images/cockpit.webp" width="100%" alt="The terminal cockpit: a list of images on the left, the street photo with coloured boxes in the middle, and labels and objects on the right.">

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
| `compare LEFT RIGHT` | Changed fields, cells and object counts |
| `batch IMAGE...` | Totals over several images |
| `workflow receipt\|shelf\|inspection\|archive-search` | One answer: does it add up, what is there, which document says this |
| `eval [KIND] [PREDICTIONS TRUTH]` | Precision, recall, F1, AP, and which labels were confused |
| `web` `cockpit` | The inspector, in a browser or a terminal |
| `showcase --output-dir DIR` | A static copy of the studio that any web host can serve |
| `record-demo IMAGE --feature F` | Save a real response so `--demo` can replay it |

Results print as text. Add `--output-format json` for the data, or `html` for a report: one file that holds the image and the full inspector, and opens without a network.

```bash
oci-vision analyze street_dogs.jpg --demo --output-format html --output dogs.html
oci-vision analyze street_dogs.jpg --demo --save-overlay dogs.png
oci-vision compare invoice_1001.jpg invoice_1001_revised.jpg --demo
oci-vision workflow archive-search invoice_1001.jpg,invoice_1001_revised.jpg --query "02 Apr" --demo
oci-vision showcase --demo --output-dir site
```

## Python

```python
from oci_vision import VisionClient

client = VisionClient(demo=True)  # VisionClient() calls OCI
report = client.analyze("street_dogs.jpg", features=["detection"], threshold=0.9)

for obj in report.detection.objects:
    print(obj.name, f"{obj.confidence:.1%}", obj.bounding_polygon.position)
```

Results are Pydantic models, the same ones in demo and live mode. `client.raw(image)` returns OCI's response untouched. Metrics are in `oci_vision.eval`, drawing in `oci_vision.core.renderer`.

## What is real in the demo

Only the street photo is a recorded OCI Vision response. The other four images are stand-ins in the same format, and every screen says so.

| Image | Results come from |
| --- | --- |
| `street_dogs.jpg` | OCI Vision, classification 1.5.97 and detection 1.3.557. We drew the 17 labels by hand, for objects at least 40 px on their shorter side. |
| `departures_board.jpg` | A rendered layout. Text and polygons are exact; confidences come from RapidOCR. |
| `apollo11_crew.jpg` | OpenCV YuNet, on a public domain NASA photo |
| `invoice_1001.jpg`, `invoice_1001_revised.jpg` | A rendered layout. Text and polygons are exact; confidences come from RapidOCR. |

One photo is an example, not a benchmark. It tells you to measure the model on your own images, and nothing about how it does in general. [`scripts/build_gallery_fixtures.py`](scripts/build_gallery_fixtures.py) rebuilds the stand-ins, and `oci-vision record-demo` replaces them with real responses.

## Limits

- OCI Vision takes JPEG and PNG up to 5 MB. Document Understanding takes JPEG, PNG, PDF and TIFF up to 8 MB and five pages. Local files are checked for size and format before anything is sent; page counts and Object Storage files are not.
- A response holds at most 130 labels and 130 objects unless you raise `--max-results`. The tool says so when it hits the limit.
- The web studio has no login. It listens on your machine only and refuses requests that other websites make through your browser. If you change `--host`, put it behind something, and name the host with `--allow-host`.
- The studio takes images. Send PDFs through the command line; fields and tables are read from every page, but nothing is drawn.
- Metrics cover axis-aligned boxes. Rotated polygons are scored by the box around them.
- The live path in this version has been tested against stand-ins for the SDK, not yet against the real services.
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
