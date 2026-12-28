"use client";

import type { StaticImageData } from "next/image";
import { useState } from "react";
import type { Check, Part } from "@/data/gallery";
import type { Box } from "@/data/vision";
import { Photo } from "./Photo";

const KINDS = {
  field: { color: "#2fc27a", name: "Fields" },
  item: { color: "#8f7bff", name: "Line items" },
  dropped: { color: "#ff6f61", name: "In the table only" },
};

/** The bill as the service read it, and the sums that can be redone from that reading. */
export function Bill({ image, region, alt, marks, checks }: {
  image: StaticImageData; region: Box; alt: string; marks: Part[]; checks: Check[];
}) {
  const [row, setRow] = useState(() => checks.findIndex(({ ok }) => !ok));
  const active = checks[row];
  return (
    <figure className="wide halves">
      <div>
        <Photo image={image} region={region} alt={alt} marks={[
          ...marks.map(({ polygon, kind }, i) => ({ id: `${kind}-${i}`, polygon, color: KINDS[kind].color, look: "fill" as const })),
          ...active.evidence.map(({ polygon, kind }, i) => ({ id: `evidence-${i}`, polygon, color: KINDS[kind].color, look: "fill" as const, on: true })),
        ]} />
        <ul className="legend">
          {Object.values(KINDS).map(({ color, name }) => <li key={name}><i style={{ background: color }} />{name}</li>)}
        </ul>
      </div>
      <div className="panel">
        <ul className="checks" aria-label="Sums">
          {checks.map((check, i) => (
            <li key={check.name}>
              <button type="button" aria-pressed={i === row} onFocus={() => setRow(i)} onClick={() => setRow(i)}
                onPointerEnter={(event) => event.pointerType === "mouse" && setRow(i)}>
                <b>{check.name}</b>
                <span className="muted">{check.working} = {check.computed}</span>
                <span className={check.ok ? "ok" : "bad"}>{check.ok ? "Adds up" : `The page says ${check.stated}`}</span>
                {check.note && <span>{check.note}</span>}
              </button>
            </li>
          ))}
        </ul>
      </div>
    </figure>
  );
}
