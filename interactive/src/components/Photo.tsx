import Image, { type StaticImageData } from "next/image";
import type { CSSProperties, ReactNode } from "react";
import { bounds, polygonArea, type Box, type Point } from "@/data/vision";

export type Mark = {
  id: string;
  polygon: Point[];
  color: string;
  caption?: string;
  /** dashed: labelled by hand. fill: tinted, for text. */
  look?: "dashed" | "fill";
  dim?: boolean;
  on?: boolean;
};

const at = (value: number) => `${value * 100}%`;

/** Give each caption the first free spot around its box, assuming the photo is about 780 px wide. */
function placeCaptions(marks: Mark[], aspect: number) {
  const height = (20 / 780) * aspect;
  const taken: Box[] = [];
  return marks.filter((mark) => mark.caption).map((mark) => {
    const [l, t, r, b] = bounds(mark.polygon);
    const width = (mark.caption!.length * 7.2 + 12) / 780;
    const spots: Point[] = [
      [l, t - height], [r - width, t - height], [l, b], [r - width, b], [l, t], [r - width, t], [l, b - height],
    ];
    const free = spots.find(([x, y]) => x >= 0 && y >= 0 && x + width <= 1 && y + height <= 1
      && taken.every((o) => x >= o[2] || x + width <= o[0] || y >= o[3] || y + height <= o[1])) ?? spots[4];
    const [x, y] = free;
    taken.push([x, y, x + width, y + height]);
    // Anchor to the edge of the box the caption touches, so it stays attached at any size.
    const style: CSSProperties = {
      ...(x === l ? { left: at(l) } : { right: at(1 - r) }),
      ...(y === t - height ? { bottom: at(1 - t) } : y === b - height ? { bottom: at(1 - b) } : { top: at(y) }),
    };
    return { mark, style };
  });
}

/** An image, or a region of it, with marks drawn in the coordinates the response uses. */
export function Photo({ image, alt, region = [0, 0, 1, 1], marks = [], onPick, preload, transform, className = "", children }: {
  image: StaticImageData;
  alt: string;
  region?: Box;
  marks?: Mark[];
  onPick?: (id: string) => void;
  preload?: boolean;
  transform?: CSSProperties;
  className?: string;
  children?: ReactNode;
}) {
  const [l, t, r, b] = region;
  const w = r - l, h = b - t;
  const { width, height } = image;
  // Hand labels first, then large to small, so every result stays visible and reachable.
  const drawn = marks.map((mark) => ({ mark, order: mark.look === "dashed" ? 2 : polygonArea(mark.polygon) })).sort((a, z) => z.order - a.order);
  return (
    <div className={`photo ${className}`} style={{ aspectRatio: `${w * width} / ${h * height}` }}>
      <div className="plane" style={{ width: at(1 / w), left: at(-l / w), top: at(-t / h), ...transform }}>
        <Image src={image} alt={alt} preload={preload} draggable={false} />
        <svg viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
          {drawn.map(({ mark }) => {
            const path = mark.polygon.map(([x, y]) => `${x * width},${y * height}`).join(" ");
            return (
              <g key={mark.id} className={`${mark.look ?? ""} ${mark.dim ? "dim" : ""} ${mark.on ? "on" : ""}`}
                style={{ "--c": mark.color } as CSSProperties}
                onPointerEnter={onPick && (() => onPick(mark.id))} onClick={onPick && (() => onPick(mark.id))}>
                <polygon className="halo" points={path} />
                <polygon points={path} />
              </g>
            );
          })}
        </svg>
        <div className="captions" aria-hidden="true">
          {placeCaptions(marks, width / height).map(({ mark, style }) => (
            <span key={mark.id} className={`${mark.dim ? "dim" : ""} ${mark.on ? "on" : ""}`}
              style={{ ...style, "--c": mark.color } as CSSProperties}>{mark.caption}</span>
          ))}
        </div>
        {children}
      </div>
    </div>
  );
}
