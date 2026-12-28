"use client";

import type { StaticImageData } from "next/image";
import { useState } from "react";
import type { Check } from "@/data/gallery";
import type { Point } from "@/data/vision";
import { Photo } from "./Photo";

type Version = { name: string; image: StaticImageData; alt: string; marks: { polygon: Point[]; kind: string }[]; checks: Check[] };

/** Two versions of an invoice, and the sums that can be redone from what was read. */
export function Invoice({ versions }: { versions: Version[] }) {
  const [version, setVersion] = useState(versions.length - 1);
  const { image, alt, marks, checks } = versions[version];
  const [row, setRow] = useState(() => checks.findIndex(({ ok }) => !ok));
  const active = checks[row];
  return (
    <figure className="wide halves">
      <Photo image={image} alt={alt} marks={[
        ...marks.map(({ polygon, kind }, i) => ({ id: `${kind}-${i}`, polygon, color: kind === "field" ? "#2fc27a" : "#8f7bff", look: "fill" as const })),
        ...active.evidence.map((polygon, i) => ({ id: `evidence-${i}`, polygon, color: active.ok ? "#2fc27a" : "#ff6f61", look: "fill" as const, on: true })),
      ]} />
      <div className="panel">
        <fieldset className="switch">
          <legend>Version</legend>
          {versions.map(({ name }, i) => (
            <label key={name}><input type="radio" name="invoice" checked={i === version} onChange={() => setVersion(i)} />{name}</label>
          ))}
        </fieldset>
        <ul className="checks" aria-label="Sums">
          {checks.map((check, i) => (
            <li key={check.name}>
              <button type="button" aria-pressed={i === row} onFocus={() => setRow(i)} onClick={() => setRow(i)}
                onPointerEnter={(event) => event.pointerType === "mouse" && setRow(i)}>
                <b>{check.name}</b>
                <span className="muted">{check.working} = {check.computed}</span>
                <span className={check.ok ? "ok" : "bad"}>{check.ok ? "Adds up" : `The page says ${check.stated}`}</span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    </figure>
  );
}
