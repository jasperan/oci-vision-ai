"use client";

import type { StaticImageData } from "next/image";
import { useState, type CSSProperties } from "react";
import { percent, type Box, type Found } from "@/data/vision";
import { Photo } from "./Photo";

/** The photo, its rows, and the JSON behind whichever row is selected. */
export function Response({ image, alt, region, objects, json, colors, initial }: {
  image: StaticImageData; alt: string; region: Box; objects: Found[]; json: string[]; colors: Record<string, string>; initial: number;
}) {
  const [active, setActive] = useState(objects[initial].id);
  return (
    <figure className="wide">
      <Photo image={image} alt={alt} region={region} preload onPick={setActive} marks={objects.map((object) => ({
        id: object.id, polygon: object.polygon, color: colors[object.name],
        caption: `${object.name} ${percent(object.confidence)}`,
        on: object.id === active, dim: object.id !== active,
      }))} />
      <div className="readout">
        <ul className="rows two" aria-label="Detected objects">
          {objects.map((object) => (
            <li key={object.id}>
              <button type="button" aria-pressed={object.id === active} style={{ "--c": colors[object.name] } as CSSProperties}
                onPointerEnter={(event) => event.pointerType === "mouse" && setActive(object.id)}
                onFocus={() => setActive(object.id)} onClick={() => setActive(object.id)}>
                <i /><b>{object.name}</b><span>{percent(object.confidence)}</span>
              </button>
            </li>
          ))}
        </ul>
        <pre tabIndex={0} aria-label="JSON for the selected object">{json[objects.findIndex(({ id }) => id === active)]}</pre>
      </div>
    </figure>
  );
}
