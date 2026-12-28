"use client";

import type { StaticImageData } from "next/image";
import { useState } from "react";
import { percent, type Box, type Found, type Scores } from "@/data/vision";
import { Photo } from "./Photo";

export type Policy = { name: string; effect: string; dropped: string[]; scores: Scores };

/** The two mislabelled dogs side by side, and what each clean-up rule does to the scores. */
export function DoubleLabel({ image, views, colors, policies }: {
  image: StaticImageData; views: { region: Box; objects: Found[]; alt: string; caption: string }[];
  colors: Record<string, string>; policies: Policy[];
}) {
  const [chosen, choose] = useState(0);
  const { dropped } = policies[chosen];
  return (
    <figure className="wide trio">
      {views.map(({ region, objects, alt, caption }) => (
        <div key={caption}>
          <Photo image={image} region={region} alt={alt}
            marks={objects.filter(({ id }) => !dropped.includes(id)).map((object) => ({ id: object.id, polygon: object.polygon, color: colors[object.name] }))} />
          <ul className="legend">
            {objects.map((object) => (
              <li key={object.id} className={dropped.includes(object.id) ? "gone" : ""}>
                <i style={{ background: colors[object.name] }} /><b>{object.name}</b> {percent(object.confidence)}
              </li>
            ))}
          </ul>
          <p className="muted">{caption}</p>
        </div>
      ))}
      <div className="panel">
        <fieldset className="choices">
          <legend>When two boxes share a place</legend>
          {policies.map(({ name }, i) => (
            <label key={name}><input type="radio" name="policy" checked={i === chosen} onChange={() => choose(i)} />{name}</label>
          ))}
        </fieldset>
        <dl className="scores">
          <div><dt>Precision</dt><dd>{percent(policies[chosen].scores.precision, 0)}</dd></div>
          <div><dt>Recall</dt><dd>{percent(policies[chosen].scores.recall, 0)}</dd></div>
          <div><dt>F1</dt><dd>{policies[chosen].scores.f1.toFixed(2)}</dd></div>
        </dl>
        <p role="status">{policies[chosen].effect}</p>
      </div>
    </figure>
  );
}
