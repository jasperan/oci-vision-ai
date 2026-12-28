import boardResponse from "@/gallery/responses/departures_board_text.json";
import facesResponse from "@/gallery/responses/apollo11_crew_faces.json";
import invoiceResponse from "@/gallery/responses/invoice_1001_document.json";
import revisedResponse from "@/gallery/responses/invoice_1001_revised_document.json";
import labelsResponse from "@/gallery/responses/street_dogs_classification.json";
import objectsResponse from "@/gallery/responses/street_dogs_detection.json";
import truthFile from "@/gallery/ground_truth/street_dogs_detection.json";
import { bounds, matchDetections, pennies, points, pounds, type Found, type Point, type Polygon } from "./vision";

const locate = (prefix: string) =>
  (object: { name: string; confidence: number; bounding_polygon: Polygon }, i: number): Found => {
    const polygon = points(object.bounding_polygon);
    return { id: `${prefix}-${i}`, name: object.name, confidence: object.confidence, polygon, box: bounds(polygon) };
  };

export const rawObjects = objectsResponse.image_objects;
export const detectorVersion = objectsResponse.object_detection_model_version;
export const detections = rawObjects.map(locate("object"));
export const truth = truthFile.objects.map(locate("truth"));
export const classes = truthFile.evaluated_classes;
export const matches = matchDetections(detections, truth, classes);
export const photoLabels = labelsResponse.labels;

export const boardLines = boardResponse.image_text.lines.map((line) => ({
  text: line.text, confidence: line.confidence, polygon: points(line.bounding_polygon),
}));

export const faces = facesResponse.detected_faces.map((face) => ({
  confidence: face.confidence,
  polygon: points(face.bounding_polygon),
  landmarks: face.landmarks,
}));

export type Check = { name: string; working: string; stated: string; computed: string; ok: boolean; evidence: Point[][] };

function readInvoice(response: typeof invoiceResponse) {
  const [page] = response.pages;
  const [table] = page.tables;
  const header = table.header_rows[0].cells.map((cell) => cell.text);
  const rows = table.body_rows.map((row) => Object.fromEntries(row.cells.map((cell, i) =>
    [header[i], { text: cell.text, polygon: points(cell.bounding_polygon) }])));
  const field = (label: string) => {
    const { text, confidence, bounding_polygon } = page.document_fields.find((f) => f.field_label.name === label)!.field_value;
    return { text, confidence, amount: pennies(text), polygon: points(bounding_polygon) };
  };
  const subtotal = field("Subtotal"), vat = field("TotalTax"), total = field("InvoiceTotal");
  const check = (name: string, working: string, stated: number, computed: number, evidence: Point[][]): Check =>
    ({ name, working, stated: pounds(stated), computed: pounds(computed), ok: stated === computed, evidence });
  const amounts = rows.map((row) => pennies(row.Amount.text));
  const lineSum = amounts.reduce((a, b) => a + b, 0);

  return {
    lineSum, subtotal, vat, total,
    marks: [
      ...page.document_fields.map((f) => ({ polygon: points(f.field_value.bounding_polygon), kind: "field" })),
      ...[...table.header_rows, ...table.body_rows].flatMap((row) =>
        row.cells.map((cell) => ({ polygon: points(cell.bounding_polygon), kind: "cell" }))),
    ],
    checks: [
      ...rows.map((row, i) => check(row.Description.text, `${row.Qty.text} × ${row["Unit price"].text}`,
        amounts[i], Number(row.Qty.text) * pennies(row["Unit price"].text),
        [row.Qty.polygon, row["Unit price"].polygon, row.Amount.polygon])),
      check("Line items add up to Subtotal", amounts.map(pounds).join(" + "), subtotal.amount, lineSum,
        [...rows.map((row) => row.Amount.polygon), subtotal.polygon]),
      check("Subtotal plus VAT is Total Due", `${subtotal.text} + ${vat.text}`, total.amount, subtotal.amount + vat.amount,
        [subtotal.polygon, vat.polygon, total.polygon]),
    ],
  };
}

export const invoice = readInvoice(invoiceResponse);
export const revised = readInvoice(revisedResponse as typeof invoiceResponse);
