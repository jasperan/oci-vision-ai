"use client";

import type { StaticImageData } from "next/image";
import { useState } from "react";
import { PALETTE, bounds, percent, type Box, type Point } from "@/data/vision";
import { Photo } from "./Photo";

type Face = { name: string; confidence: number; quality: number; polygon: Point[]; landmarks: { type: string; x: number; y: number }[] };
const CROP = 340; // Side of each square cut-out, in photo pixels.
const EYES = 58; // Distance between the eyes after alignment, in photo pixels.

/** The three faces as detected, or rotated and scaled so every pair of eyes lands in the same place. */
export function Faces({ image, faces }: { image: StaticImageData; faces: Face[] }) {
  const [aligned, setAligned] = useState(false);
  const { width, height } = image;
  return (
    <figure className="wide">
      <div className="toolbar">
        <fieldset className="switch">
          <legend>View</legend>
          <label><input type="radio" name="faces" checked={!aligned} onChange={() => setAligned(false)} />As photographed</label>
          <label><input type="radio" name="faces" checked={aligned} onChange={() => setAligned(true)} />Aligned by the eyes</label>
        </fieldset>
        <ul className="legend">
          {faces[0].landmarks.map(({ type }, i) => <li key={type}><i style={{ background: PALETTE[i] }} /><code>{type}</code></li>)}
        </ul>
      </div>
      <div className="faces">
        {faces.map(({ name, confidence, quality, polygon, landmarks }) => {
          const [l, t, r, b] = bounds(polygon);
          const cx = (l + r) / 2, cy = (t + b) / 2;
          const region: Box = [cx - CROP / 2 / width, cy - CROP / 2 / height, cx + CROP / 2 / width, cy + CROP / 2 / height];
          const [left, right] = ["LEFT_EYE", "RIGHT_EYE"].map((type) => landmarks.find((point) => point.type === type)!);
          const dx = (right.x - left.x) * width, dy = (right.y - left.y) * height;
          const gap = Math.hypot(dx, dy), roll = (Math.atan2(dy, dx) * 180) / Math.PI;
          const mx = (left.x + right.x) / 2, my = (left.y + right.y) / 2;
          // Percentages in translate() are of the whole photo, so normalized offsets work as they are.
          const transform = {
            transformOrigin: `${mx * 100}% ${my * 100}%`,
            transform: aligned
              ? `translate(${(cx - mx) * 100}%, ${(cy - 24 / height - my) * 100}%) rotate(${-roll}deg) scale(${EYES / gap})`
              : "none",
          };
          return (
            <div key={name}>
              <Photo image={image} region={region} transform={transform} alt={`${name}, with a box and five landmarks on his face.`}
                marks={[{ id: name, polygon, color: "#f1f0ea" }]}>
                <svg className="landmarks" viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
                  {landmarks.map((point, i) => <circle key={point.type} cx={point.x * width} cy={point.y * height} r={4} fill={PALETTE[i]} />)}
                </svg>
              </Photo>
              <p><b>{name}</b> <span className="muted">{percent(confidence)}, quality {percent(quality)}</span></p>
              <p className="muted">Head tilted {Math.abs(roll).toFixed(1)}° {roll > 0 ? "clockwise" : "anticlockwise"}, eyes {gap.toFixed(0)} px apart</p>
            </div>
          );
        })}
      </div>
    </figure>
  );
}
