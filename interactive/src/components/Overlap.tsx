"use client";

import type { StaticImageData } from "next/image";
import { useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent } from "react";
import { boxArea, iou, overlap, type Box, type Found } from "@/data/vision";
import { Photo } from "./Photo";

const SMALLEST = 0.03;
const place = ([l, t, r, b]: Box): CSSProperties =>
  ({ left: `${l * 100}%`, top: `${t * 100}%`, width: `${(r - l) * 100}%`, height: `${(b - t) * 100}%` });
const clamp = (value: number, low: number, high: number) => Math.min(Math.max(value, low), high);

/** Drag a box over a labelled animal and watch the overlap score. */
export function Overlap({ image, region, target, detected }: {
  image: StaticImageData; region: Box; target: Found; detected: Found;
}) {
  const [l, t, r, b] = target.box;
  const third = (r - l) / 3;
  const aside = (r - l) * 0.4, up = (b - t) * 0.2;
  const start: Box = [l + aside, t - up, r + aside, b - up];
  const [box, setBox] = useState<Box>(start);
  const drag = useRef<{ x: number; y: number; box: Box; edges: [boolean, boolean, boolean, boolean] } | null>(null);

  function move(from: Box, dx: number, dy: number) {
    const x = clamp(dx, region[0] - from[0], region[2] - from[2]);
    const y = clamp(dy, region[1] - from[1], region[3] - from[3]);
    setBox([from[0] + x, from[1] + y, from[2] + x, from[3] + y]);
  }

  function resize(from: Box, dx: number, dy: number, [left, top, right, bottom]: boolean[]) {
    setBox([
      left ? clamp(from[0] + dx, region[0], from[2] - SMALLEST) : from[0],
      top ? clamp(from[1] + dy, region[1], from[3] - SMALLEST) : from[1],
      right ? clamp(from[2] + dx, from[0] + SMALLEST, region[2]) : from[2],
      bottom ? clamp(from[3] + dy, from[1] + SMALLEST, region[3]) : from[3],
    ]);
  }

  function grab(event: PointerEvent<HTMLButtonElement>) {
    const rect = event.currentTarget.getBoundingClientRect();
    const reach = 22;
    const left = event.clientX - rect.left < reach, right = rect.right - event.clientX < reach;
    const top = event.clientY - rect.top < reach, bottom = rect.bottom - event.clientY < reach;
    const corner = (left || right) && (top || bottom);
    drag.current = { x: event.clientX, y: event.clientY, box, edges: corner ? [left, top, right, bottom] : [false, false, false, false] };
    event.currentTarget.setPointerCapture(event.pointerId);
  }

  function pull(event: PointerEvent<HTMLButtonElement>) {
    if (!drag.current) return;
    const plane = event.currentTarget.parentElement!.getBoundingClientRect();
    const dx = (event.clientX - drag.current.x) / plane.width, dy = (event.clientY - drag.current.y) / plane.height;
    if (drag.current.edges.some(Boolean)) resize(drag.current.box, dx, dy, drag.current.edges);
    else move(drag.current.box, dx, dy);
  }

  function nudge(event: KeyboardEvent) {
    const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
    if (!step) return;
    event.preventDefault();
    const dx = (step[0] * 8) / image.width, dy = (step[1] * 8) / image.height;
    if (event.shiftKey) resize(box, dx, dy, [false, false, true, true]);
    else move(box, dx, dy);
  }

  const value = iou(box, target.box);
  const shared = overlap(box, target.box);
  const toPixels = (area: number) => Math.round(area * image.width * image.height);
  const intersection = shared ? boxArea(shared) : 0;
  const area = (value: number) => `${toPixels(value).toLocaleString("en-GB")} px²`;
  const drop = () => { drag.current = null; };

  return (
    <figure className="wide split">
      <Photo image={image} region={region} alt="The springbok grazing nearest the camera, with its hand-drawn box and a box you can move."
        marks={[{ id: target.id, polygon: target.polygon, color: "#fff", look: "dashed" }]}>
        {shared && <div className="shared" style={place(shared)} />}
        <button type="button" className="handle" style={place(box)} aria-label="Your box. Arrow keys move it, Shift with arrow keys resizes it."
          onPointerDown={grab} onPointerMove={pull} onPointerUp={drop} onPointerCancel={drop} onKeyDown={nudge}>
          <i /><i /><i /><i />
        </button>
      </Photo>
      <div className="panel">
        <dl className="scores">
          <div><dt>IoU</dt><dd>{value.toFixed(2)}</dd></div>
        </dl>
        <p className={value >= 0.5 ? "ok" : "bad"} role="status">
          {value >= 0.5 ? "A hit: at least 0.50" : "A miss: below 0.50"}
        </p>
        <table>
          <tbody>
            <tr><th scope="row">Shared by both boxes</th><td>{area(intersection)}</td></tr>
            <tr><th scope="row">Covered by either box</th><td>{area(boxArea(box) + boxArea(target.box) - intersection)}</td></tr>
          </tbody>
        </table>
        <p className="muted">Drag the yellow box, or pull a corner. With the keyboard, use the arrow keys, and hold Shift to resize.</p>
        <div className="actions">
          <button type="button" onClick={() => setBox([l + third, t, r + third, b])}>Shift by a third</button>
          <button type="button" onClick={() => setBox(detected.box)}>Use OCI’s box</button>
          <button type="button" onClick={() => setBox(start)}>Reset</button>
        </div>
      </div>
    </figure>
  );
}
