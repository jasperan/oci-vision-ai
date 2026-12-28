import manifest from "@/gallery/manifest.json";
import boardResponse from "@/gallery/responses/departures_board_text.json";
import billResponse from "@/gallery/responses/restaurant_bill_document.json";
import facesResponse from "@/gallery/responses/apollo11_crew_faces.json";
import labelsResponse from "@/gallery/responses/waterhole_classification.json";
import objectsResponse from "@/gallery/responses/waterhole_detection.json";
import smallResponse from "@/gallery/responses/waterhole_small_detection.json";
import truthFile from "@/gallery/ground_truth/waterhole_detection.json";
import { bounds, hundredths, matchDetections, money, points, type Found, type Point, type Polygon } from "./vision";

type Credit = { author: string; url: string; license: string; license_url?: string; changes: string };

export function photo(id: string): { credit: Credit; source: string } {
  const { credit, provenance } = manifest.images.find((image) => image.id === id)!;
  return { credit, source: provenance.source };
}

const locate = (prefix: string) =>
  (object: { name: string; confidence?: number; bounding_polygon: Polygon }, i: number): Found => {
    const polygon = points(object.bounding_polygon);
    // Hand labels carry no confidence.
    return { id: `${prefix}-${i}`, name: object.name, confidence: object.confidence ?? 1, polygon, box: bounds(polygon) };
  };

export const rawObjects = objectsResponse.image_objects;
export const detections = rawObjects.map(locate("object"));
export const smallDetections = smallResponse.image_objects.map(locate("small"));
export const truth = truthFile.objects.map(locate("truth"));
export const classes = truthFile.evaluated_classes;
export const matches = matchDetections(detections, truth, classes);
export const photoLabels = labelsResponse.labels;

export const boardLines = boardResponse.image_text.lines.map((line) => ({
  text: line.text, confidence: line.confidence, polygon: points(line.bounding_polygon),
}));

export const faces = facesResponse.detected_faces.map((face) => ({
  confidence: face.confidence,
  quality: face.quality_score,
  polygon: points(face.bounding_polygon),
  landmarks: face.landmarks,
}));

/** Something read from the bill. dropped: in the table, but not among the line items. */
export type Part = { polygon: Point[]; kind: "field" | "item" | "dropped" };
export type Check = { name: string; working: string; stated: string; computed: string; ok: boolean; evidence: Part[]; note?: string };

/** The bill, which the service reads twice: as a table and as grouped line items. */
function readBill() {
  const [page] = billResponse.pages;
  const read = ({ text, bounding_polygon }: { text: string; bounding_polygon: Polygon }) =>
    ({ text, amount: hundredths(text), polygon: points(bounding_polygon) });

  const labelled = page.document_fields.filter((field) => field.field_type === "KEY_VALUE").map((field) => ({
    name: field.field_label!.name,
    confidence: field.field_label!.confidence,
    ...read(field.field_value as { text: string; bounding_polygon: Polygon }),
  }));
  const [subtotal, total] = ["Subtotal", "Total"].map((name) => labelled.find((field) => field.name === name)!);

  const items = page.document_fields.find((field) => field.field_type === "LINE_ITEM_GROUP")!.field_value.items!.map((item) => {
    const part = (name: string) => read(item.field_value.items.find((field) => field.field_label.name === name)!.field_value);
    return { name: part("ItemName"), quantity: part("ItemQuantity"), price: part("ItemPrice"), amount: part("ItemTotalPrice") };
  });

  // Item rows are the ones with a name, "quantity rate" in one cell, and an amount.
  const rows = page.tables[0].body_rows.map(({ cells }) => cells.map(read))
    .filter((cells) => cells.length === 3 && /^\d+ [\d.]+$/.test(cells[1].text));
  const dropped = rows.filter(([name]) => !items.some((item) => item.name.text === name.text));
  const droppedParts = dropped.flat().map(({ polygon }): Part => ({ polygon, kind: "dropped" }));
  const subtotalPart: Part = { polygon: subtotal.polygon, kind: "field" };

  const check = (name: string, working: string, stated: number, computed: number, evidence: Part[], note?: string): Check =>
    ({ name, working, stated: money(stated), computed: money(computed), ok: stated === computed, evidence, note });
  const sum = (amounts: number[]) => amounts.reduce((a, b) => a + b, 0);
  const tableSum = sum(rows.map(([, , amount]) => amount.amount));
  const itemSum = sum(items.map(({ amount }) => amount.amount));

  return {
    subtotal, total, rows, items, dropped, itemSum,
    marks: [
      ...labelled.map(({ polygon }): Part => ({ polygon, kind: "field" })),
      ...items.flatMap((item) => Object.values(item).map(({ polygon }): Part => ({ polygon, kind: "item" }))),
      ...droppedParts,
    ],
    checks: [
      ...items.map(({ name, quantity, price, amount }) => check(name.text, `${quantity.text} × ${price.text}`,
        amount.amount, Number(quantity.text) * price.amount,
        [quantity, price, amount].map(({ polygon }): Part => ({ polygon, kind: "item" })))),
      check("Table rows add up to the subtotal", rows.map(([, , amount]) => money(amount.amount)).join(" + "),
        subtotal.amount, tableSum,
        [...rows.map((row): Part => ({ polygon: row[2].polygon, kind: dropped.includes(row) ? "dropped" : "item" })), subtotalPart]),
      check("Line items add up to the subtotal", items.map(({ amount }) => money(amount.amount)).join(" + "),
        subtotal.amount, itemSum, [...droppedParts, subtotalPart],
        dropped.map(([name, , amount]) => `${name.text}, ${money(amount.amount)}, is in the table but missing from the line items.`).join(" ")),
    ],
  };
}

export const bill = readBill();
