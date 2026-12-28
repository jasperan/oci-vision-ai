# Changelog

## 0.4.0

The demo now shows real photos and nothing but recorded OCI responses.

### Added

- `compare` lists objects place by place when both images show the same scene.
- When the line items of a receipt fall short of its total, the check names the table row that is missing from them.
- Photo credits in the studio, the reports, the cockpit and `oci-vision gallery`.
- `record-demo --document-type`.

### Changed

- **Demo images were replaced.** `street_dogs.jpg` is now `waterhole.jpg`, `invoice_1001.jpg` is `restaurant_bill.jpg`, and `departures_board.jpg` is a photo. `invoice_1001_revised.jpg` is gone; `waterhole_small.jpg` is the second image to compare.

### Fixed

- Real receipts were misread: the header row stayed in the table body, so no sum was checked, and every field showed 0% confidence.
- Hand labels without a `confidence` were refused, although the README showed them that way.
- A receipt that prints a tax OCI does not return as a field could be reported as adding up wrongly.

## 0.3.0

The project is now an inspector: it shows OCI Vision responses on the image, and scores them.

### Added

- One inspector for the web studio, HTML reports and static sites, with zoom, a confidence threshold and linked lists.
- Ground truth: `eval --demo`, per-class precision, recall and AP, label confusions, and a view of what was missed.
- Arithmetic checks on invoices and receipts.
- `compare` names the fields and table cells that changed.
- Documents, fields and table cells keep their polygons and are drawn.
- The cockpit and the command line draw the image in the terminal.
- `--threshold`, `--max-results`, `--output`, `--allow-host`, `--version`; `oci://bucket@namespace/object`; `OCI_CLI_PROFILE`, `OCI_CLI_CONFIG_FILE` and `OCI_VISION_COMPARTMENT_ID`.
- `VisionClient.raw()` returns the untouched response, and `record-demo` stores it.

### Changed

- **Demo images were replaced.** `dog_closeup.jpg` is now `street_dogs.jpg`. `sign_board.png`, `portrait_demo.png` and `invoice_demo.png` gave way to `departures_board.jpg`, `apollo11_crew.jpg` and `invoice_1001.jpg`.
- Live classification, detection, text and face requests go out as one call instead of four.
- `workflow` prints text; add `--output-format json` for the old output.
- `showcase --output-dir` writes a static studio with a single `summary.json`.
- `--model-id` needs exactly one of classification or detection.
- Demo mode refuses your own files instead of showing them a bundled result with the same name.
- An unknown feature name is an error. It used to be ignored.
- `/gallery`, `/report/…` and `/showcase` are gone; the studio at `/` covers them.
- Requires Pillow 10.1.

### Fixed

- **Live documents called a withdrawn API.** Oracle withdrew document analysis from OCI Vision in January 2024; `document` now calls Document Understanding, reads its line items, and takes `--document-type`. It needs the `ai-service-document-family` policy.
- Results stopped at 25 per image without saying so. The limit is now 130, and reaching it is reported.
- Other websites could make a running studio call OCI through your browser.
- Reports for Object Storage images could show a bundled photo with the same name.
- Rotated phone photos were drawn sideways in exports.
- Bad output paths, sizes and formats were found only after a billed call.
- `compare` missed changes in repeated fields and in added or removed table rows.
- `detect_objects(threshold=…)` had no effect.
- Live face detection did not ask for landmarks.
- Repeated field labels were counted once.
- `workflow` and `search-runs` could print invalid JSON in narrow terminals.
- OCI errors, missing credentials and a missing SDK ended in a traceback.
- Errors that OCI reports inside a successful response were dropped.
- The web pages loaded fonts from Google despite being described as offline.
