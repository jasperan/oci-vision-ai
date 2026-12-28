"use client";

import type { StaticImageData } from "next/image";
import { useState, type CSSProperties } from "react";
import { iou, percent, score, share, type Box, type Found, type Match } from "@/data/vision";
import { Photo, type Mark } from "./Photo";

// Every score in this response lies in this range, and the highest cut still keeps one box.
const LOW = 0.8, HIGH = 0.902;
const x = (value: number) => ((value - LOW) / (HIGH - LOW)) * 100;
const SCALE_STOPS = [0.8, 0.82, 0.84, 0.86, 0.88, 0.9];

/** One cut-out per labelled object, all at the same scale. */
function Cutouts({ image, objects }: { image: StaticImageData; objects: Found[] }) {
  return (
    <ul className="cutouts">
      {objects.map(({ id, name, box: [l, t, r, b] }) => {
        const w = Math.round((r - l) * image.width), h = Math.round((b - t) * image.height);
        return (
          <li key={id} style={{ "--w": w } as CSSProperties} title={`${name}, ${w} × ${h} px`}>
            <Photo image={image} region={[l, t, r, b]} alt={`${name}, ${w} by ${h} pixels`} />
          </li>
        );
      })}
    </ul>
  );
}

/** Move the confidence cut and see what it keeps, what it loses, and what it never had. */
export function Threshold({ image, region, matches, truth, note }: {
  image: StaticImageData; region: Box; matches: Match[]; truth: Found[]; note: string;
}) {
  const [cut, setCut] = useState(LOW);
  const kept = matches.filter(({ prediction }) => prediction.confidence >= cut);
  const now = score(kept, truth.length);
  const foundIds = new Set(kept.map((match) => match.truth?.id));
  const size = ({ box: [l, t, r, b] }: Found) => (r - l) * (b - t);
  const bySize = [...truth].sort((a, b) => size(b) - size(a));
  const found = bySize.filter(({ id }) => foundIds.has(id));
  const missed = bySize.filter(({ id }) => !foundIds.has(id));
  const boxed = (object: Found) => kept.some(({ prediction }) => iou(prediction.box, object.box) >= 0.5);
  const rows = [
    { name: "Found", objects: found },
    { name: "Missed, boxed under a wrong name", objects: missed.filter(boxed) },
    { name: "Missed, no box", objects: missed.filter((object) => !boxed(object)) },
  ];

  const marks: Mark[] = [
    ...missed.map(({ id, polygon }): Mark => ({ id, polygon, color: "#fff", look: "dashed" })),
    ...kept.map(({ prediction, truth: hit }): Mark => ({
      id: prediction.id, polygon: prediction.polygon, color: hit ? "#8ce99a" : "#ff6f61",
      caption: `${prediction.name} ${percent(prediction.confidence)}`,
    })),
  ];

  // Scores only change where a detection drops out, so the curves are steps between those points.
  const stops = [...matches].sort((a, b) => a.prediction.confidence - b.prediction.confidence).map((m) => m.prediction.confidence);
  const curve = (key: "precision" | "recall") => {
    const levels = stops.map((stop) => score(matches.filter((m) => m.prediction.confidence >= stop), truth.length)[key]);
    return `M0 ${100 - levels[0] * 100}` + stops.map((stop, i) =>
      `H${Math.min(x(stop), 100)}${i + 1 < levels.length && stop < HIGH ? `V${100 - levels[i + 1] * 100}` : ""}`).join("");
  };
  // Stack dots whose scores are too close to sit side by side.
  const lanes: number[] = [];
  const dots = [...matches].sort((a, b) => a.prediction.confidence - b.prediction.confidence).map((match) => {
    const left = Math.min(x(match.prediction.confidence), 100);
    let lane = lanes.findIndex((last) => left - last >= 4);
    if (lane < 0) lane = lanes.length;
    lanes[lane] = left;
    return { match, left, lane };
  });

  return (
    <>
      <figure className="wide split">
        <Photo image={image} region={region} marks={marks}
          alt={`The waterhole photo. ${now.right} boxes are right, ${now.wrong} wrong, and ${now.missed} labelled animals were missed.`} />
        <div className="panel">
          <dl className="scores">
            <div><dt>Precision</dt><dd>{share(now.precision)}</dd></div>
            <div><dt>Recall</dt><dd>{share(now.recall)}</dd></div>
            <div><dt>F1</dt><dd>{now.f1.toFixed(2)}</dd></div>
          </dl>
          <p className="key" role="status">
            <span className="right">{now.right} right</span><span className="wrong">{now.wrong} wrong</span><span className="missed">{now.missed} missed</span>
          </p>
          <div className="chart">
            <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
              <path className="grid" d="M0 0H100M0 50H100M0 100H100" />
              <path className="recall" d={curve("recall")} />
              <path className="precision" d={curve("precision")} />
            </svg>
            <span className="name" style={{ top: `${100 - score(matches, truth.length).precision * 100}%` }}>Precision</span>
            <span className="name" style={{ top: `${100 - score(matches, truth.length).recall * 100}%` }}>Recall</span>
            <i className="cut" style={{ left: `${x(cut)}%` }} />
          </div>
          <div className="dots" aria-hidden="true">
            {dots.map(({ match, left, lane }) => (
              <i key={match.prediction.id} className={match.prediction.confidence >= cut ? "" : "off"}
                style={{ left: `${left}%`, bottom: lane * 11, "--c": match.truth ? "var(--right)" : "var(--wrong)" } as CSSProperties} />
            ))}
          </div>
          <input type="range" min={LOW * 100} max={(HIGH * 100).toFixed(1)} step={0.1} value={(cut * 100).toFixed(1)} aria-label="Minimum confidence"
            aria-valuetext={`${percent(cut)}. Precision ${share(now.precision)}, recall ${share(now.recall)}`}
            onChange={(event) => setCut(Number(event.target.value) / 100)} />
          <div className="axis" aria-hidden="true">
            {SCALE_STOPS.map((stop) => <span key={stop} style={{ left: `${x(stop)}%` }}>{percent(stop, 0)}</span>)}
          </div>
          <p>Keeping boxes at <output>{percent(cut)}</output> and up.</p>
          <p className="muted">{note}</p>
        </div>
      </figure>
      <figure className="wide sheet">
        {rows.map(({ name, objects }) => (
          <div key={name}><h3>{name}: {objects.length}</h3><Cutouts image={image} objects={objects} /></div>
        ))}
        <figcaption>Every labelled animal cut out of the photo at the same scale, largest first. Move the threshold and animals change rows.</figcaption>
      </figure>
    </>
  );
}
