"use client";

import Image, { type StaticImageData } from "next/image";
import { useState } from "react";
import { bounds, boxArea, corners, percent, polygonArea, rectify, type Point } from "@/data/vision";
import { Photo } from "./Photo";

const CROP = 48;
const CORNERS = ["Top left", "Top right", "Bottom right", "Bottom left"];
const degrees = ([ax, ay]: Point, [bx, by]: Point) => (Math.atan2(by - ay, bx - ax) * 180) / Math.PI;
const distance = ([ax, ay]: Point, [bx, by]: Point) => Math.hypot(bx - ax, by - ay);

/** Walk the text lines in response order; cut each out by its rectangle and by its four corners. */
export function Board({ image, lines, initial }: {
  image: StaticImageData; lines: { text: string; confidence: number; polygon: Point[] }[]; initial: number;
}) {
  const [index, setIndex] = useState(initial);
  const { text, confidence, polygon } = lines[index];
  const { width, height } = image;
  const quad = polygon.map(([x, y]): Point => [x * width, y * height]);
  const box = bounds(quad);
  const boxScale = CROP / (box[3] - box[1]);

  const [tl, tr, br, bl] = quad;
  const ratio = (distance(tl, tr) + distance(bl, br)) / (distance(tl, bl) + distance(tr, br));
  const [a, d, g, b, e, h, c, f, i] = rectify(quad, CROP * ratio, CROP);
  const extra = boxArea(box) / polygonArea(quad) - 1;

  return (
    <figure className="wide split">
      <Photo image={image} alt="A station departures board photographed at a slight angle." onPick={(id) => setIndex(Number(id))}
        marks={[
          ...lines.map((line, n) => ({ id: String(n), polygon: line.polygon, color: "#ffd23f", look: "fill" as const, on: n === index })),
          { id: "bounds", polygon: corners(bounds(polygon)), color: "#fff", look: "dashed" as const },
        ]} />
      <div className="panel">
        <label className="walk">Line {index + 1} of {lines.length}, in response order
          <input type="range" min={0} max={lines.length - 1} value={index} aria-valuetext={`Line ${index + 1}: ${text}`}
            onChange={(event) => setIndex(Number(event.target.value))} />
        </label>
        <p className="reading"><b>{text}</b> <span className="muted">{percent(confidence)}</span></p>
        <h3>Cut out with its upright rectangle</h3>
        <div className="crop" style={{ width: (box[2] - box[0]) * boxScale, height: CROP }}>
          <Image src={image} alt="" style={{ transform: `scale(${boxScale}) translate(${-box[0]}px, ${-box[1]}px)` }} />
        </div>
        <h3>Straightened with its four corners</h3>
        <div className="crop" style={{ width: CROP * ratio, height: CROP }}>
          <Image src={image} alt="" style={{ transform: `matrix3d(${[a, d, 0, g, b, e, 0, h, 0, 0, 1, 0, c, f, 0, i]})` }} />
        </div>
        <table className="numbers">
          <thead><tr><th scope="col">Corner</th><th scope="col">x, y</th><th scope="col">Pixels</th></tr></thead>
          <tbody>
            {polygon.map(([x, y], n) => (
              <tr key={CORNERS[n]}><th scope="row">{CORNERS[n]}</th><td>{x.toFixed(4)}, {y.toFixed(4)}</td><td>{Math.round(x * width)}, {Math.round(y * height)}</td></tr>
            ))}
          </tbody>
        </table>
        <p role="status">Tilted {Math.abs(degrees(tl, tr)).toFixed(1)}°. The rectangle is {percent(extra, 0)} larger than the text it holds.</p>
      </div>
    </figure>
  );
}
