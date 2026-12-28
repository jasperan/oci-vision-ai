import { photo } from "@/data/gallery";

/** Who took the photo and which model answered. The wording follows the credit in the gallery manifest. */
export function Source({ id, cropped }: { id: string; cropped?: boolean }) {
  const { credit, source } = photo(id);
  return (
    <p className="source">
      Photo: <a href={credit.url}>{credit.author}</a>,{" "}
      {credit.license_url ? <a href={credit.license_url}>{credit.license}</a> : credit.license}, {credit.changes}
      {cropped && ", shown cropped"}. Recorded response: {source}.
    </p>
  );
}
