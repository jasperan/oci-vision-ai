/** The same rules as src/oci_vision/eval/detection.py and workflows/receipts.py, for use in the page. */

export type Point = [x: number, y: number];
/** Left, top, right, bottom as fractions of the image. */
export type Box = [left: number, top: number, right: number, bottom: number];
export type Polygon = { normalized_vertices: { x: number; y: number }[] };
export type Found = { id: string; name: string; confidence: number; polygon: Point[]; box: Box };
export type Scores = { right: number; wrong: number; missed: number; precision: number; recall: number; f1: number };

export const PALETTE = ["#ffd23f", "#4cc9f0", "#ff7ab6", "#8ce99a", "#ff9f5a", "#c0a6ff", "#5eead4", "#f1f0ea"];

export const percent = (value: number, digits = 1) => `${(value * 100).toFixed(digits)}%`;
/** A score: 62.5%, but 100% without the empty decimal. */
export const share = (value: number) => percent(value).replace(".0%", "%");

export const points = (polygon: Polygon): Point[] => polygon.normalized_vertices.map(({ x, y }) => [x, y]);

export function bounds(polygon: Point[]): Box {
  const xs = polygon.map(([x]) => x), ys = polygon.map(([, y]) => y);
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}

export const corners = ([l, t, r, b]: Box): Point[] => [[l, t], [r, t], [r, b], [l, b]];

export const boxArea = ([l, t, r, b]: Box) => (r - l) * (b - t);

export function polygonArea(polygon: Point[]) {
  return Math.abs(polygon.reduce((sum, [x, y], i) => {
    const [nx, ny] = polygon[(i + 1) % polygon.length];
    return sum + x * ny - nx * y;
  }, 0)) / 2;
}

export function overlap(a: Box, b: Box): Box | null {
  const box: Box = [Math.max(a[0], b[0]), Math.max(a[1], b[1]), Math.min(a[2], b[2]), Math.min(a[3], b[3])];
  return box[2] > box[0] && box[3] > box[1] ? box : null;
}

export function iou(a: Box, b: Box) {
  const shared = overlap(a, b);
  if (!shared) return 0;
  const intersection = boxArea(shared);
  return intersection / (boxArea(a) + boxArea(b) - intersection);
}

export type Match = { prediction: Found; truth: Found | null; iou: number; actual: string | null };

/** Highest confidence chooses first, and each labelled object can be found once. */
export function matchDetections(predictions: Found[], truth: Found[], classes: string[], minimum = 0.5): Match[] {
  const used = new Set<string>();
  return predictions
    .filter(({ name }) => classes.includes(name))
    .sort((a, b) => b.confidence - a.confidence)
    .map((prediction) => {
      const ranked = truth
        .map((object) => ({ object, value: iou(prediction.box, object.box) }))
        .sort((a, b) => b.value - a.value);
      const same = ranked.find(({ object }) => object.name === prediction.name && !used.has(object.id));
      if (same && same.value >= minimum) {
        used.add(same.object.id);
        return { prediction, truth: same.object, iou: same.value, actual: null };
      }
      const nearest = ranked[0];
      const confused = nearest.value >= minimum && nearest.object.name !== prediction.name;
      return { prediction, truth: null, iou: nearest.value, actual: confused ? nearest.object.name : null };
    });
}

export function score(matches: Pick<Match, "truth">[], labelled: number): Scores {
  const right = matches.filter(({ truth }) => truth).length;
  const precision = matches.length ? right / matches.length : 0;
  const recall = right / labelled;
  return {
    right, wrong: matches.length - right, missed: labelled - right, precision, recall,
    f1: right ? (2 * precision * recall) / (precision + recall) : 0,
  };
}

/** The 3 x 3 matrix, column by column, that takes four corners onto a w x h rectangle. */
export function rectify(quad: Point[], w: number, h: number): number[] {
  const target: Point[] = [[0, 0], [w, 0], [w, h], [0, h]];
  const rows = quad.flatMap(([x, y], i) => {
    const [u, v] = target[i];
    return [[x, y, 1, 0, 0, 0, -u * x, -u * y, u], [0, 0, 0, x, y, 1, -v * x, -v * y, v]];
  });
  for (let i = 0; i < 8; i++) {
    const pivot = rows.slice(i).reduce((best, row, j) => (Math.abs(row[i]) > Math.abs(rows[best][i]) ? i + j : best), i);
    [rows[i], rows[pivot]] = [rows[pivot], rows[i]];
    for (let j = 0; j < 8; j++) {
      if (j === i) continue;
      const factor = rows[j][i] / rows[i][i];
      for (let k = i; k < 9; k++) rows[j][k] -= factor * rows[i][k];
    }
  }
  const [a, b, c, d, e, f, g, i] = rows.map((row, n) => row[8] / row[n]);
  return [a, d, g, b, e, i, c, f, 1];
}

/** Whole hundredths, so sums are exact. */
export const hundredths = (text: string) => Math.round(Number(text.replace(/[^\d.]/g, "")) * 100);
export const money = (value: number) => (value / 100).toLocaleString("en-GB", { minimumFractionDigits: 2 });
