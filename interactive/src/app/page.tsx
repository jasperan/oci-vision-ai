import type { ReactNode } from "react";
import { Board } from "@/components/Board";
import { DoubleLabel, type Policy } from "@/components/DoubleLabel";
import { Faces } from "@/components/Faces";
import { Invoice } from "@/components/Invoice";
import { Overlap } from "@/components/Overlap";
import { Response } from "@/components/Response";
import { Threshold } from "@/components/Threshold";
import crewPhoto from "@/gallery/images/apollo11_crew.jpg";
import boardPhoto from "@/gallery/images/departures_board.jpg";
import invoicePhoto from "@/gallery/images/invoice_1001.jpg";
import revisedPhoto from "@/gallery/images/invoice_1001_revised.jpg";
import dogsPhoto from "@/gallery/images/street_dogs.jpg";
import { boardLines, classes, detections, detectorVersion, faces, invoice, matches, photoLabels, rawObjects, revised, truth } from "@/data/gallery";
import { PALETTE, boxArea, iou, matchDetections, percent, pounds, score, type Box, type Found } from "@/data/vision";

// The scan has a white strip down its left edge.
const DOGS: Box = [0.0118, 0, 1, 1];
const WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"];

const SOURCE = "https://github.com/jasperan/oci-vision-ai";

const names = [...new Set(detections.map(({ name }) => name))];
const colors = Object.fromEntries(names.map((name, i) => [name, PALETTE[i]]));

const all = score(matches, truth.length);
const bull = detections.find(({ name }) => name === "Bull")!;
const bear = detections.find(({ name }) => name === "Bear")!;
const bearDog = detections.find((object) => object !== bear && iou(object.box, bear.box) > 0.5)!;
const outranked = matches.filter((match) => match.truth && match.prediction.confidence < bull.confidence).length;
const pastBull = score(matches.filter(({ prediction }) => prediction.confidence > bull.confidence), truth.length);
const missedCount = truth.length - all.right;
const byName = (name: string) => matches.filter(({ prediction }) => prediction.name === name);
const dogs = score(byName("Dog"), truth.filter(({ name }) => name === "Dog").length);
const lowest = Math.min(...detections.map(({ confidence }) => confidence));

// An object was located if any box fits it, whatever the label says.
const located = truth.filter((object) => detections.some(({ box }) => iou(box, object.box) >= 0.5));
const smallestLocated = Math.min(...located.map(({ box }) => boxArea(box)));
const largestUnseen = Math.max(...truth.filter((object) => !located.includes(object)).map(({ box }) => boxArea(box)));

const front = truth.reduce((a, b) => (a.box[0] < b.box[0] || b.name !== "Dog" || boxArea(b.box) < 0.1 ? a : b));
const frontMatch = matches.find((match) => match.truth === front)!;
const strictness = [0.5, 0.75, 0.9, 0.95].map((minimum) => ({
  minimum, ...score(matchDetections(detections, truth, classes, minimum), truth.length),
}));

const rescore = (dropped: Found[]) =>
  score(matchDetections(detections.filter((object) => !dropped.includes(object)), truth, classes), truth.length);
const listed = new Set(photoLabels.map(({ name }) => name));
const loser = bear.confidence > bearDog.confidence ? bearDog : bear;
const unlisted = [bear, bearDog].filter(({ name }) => !listed.has(name));
const policies: Policy[] = [
  { name: "Keep both, as returned", dropped: [], scores: all,
    effect: `${bear.name} counts as wrong and ${bearDog.name} counts as right.` },
  { name: "Keep the higher score", dropped: [loser.id], scores: rescore([loser]),
    effect: `${bear.name} wins by ${((bear.confidence - bearDog.confidence) * 100).toFixed(1)} points, so the correct label is the one deleted.` },
  { name: "Ask the whole-photo labels", dropped: unlisted.map(({ id }) => id), scores: rescore(unlisted),
    effect: `${unlisted.map(({ name }) => name).join(", ")} is not among the photo’s ${photoLabels.length} labels, so that box goes and the dog stays.` },
];

const around = ({ box: [l, t, r, b] }: Found): Box => {
  const w = 0.17, h = 0.32, x = Math.max((l + r) / 2 - w / 2, 0.012), y = (t + b) / 2 - h / 2;
  return [x, y, x + w, y + h];
};

const failed = revised.checks.filter(({ ok }) => !ok);
const withVat = Math.round(revised.lineSum * 1.2);

const json = rawObjects.map(({ bounding_polygon, confidence, name }) => [
  "{",
  '  "bounding_polygon": {',
  '    "normalized_vertices": [',
  bounding_polygon.normalized_vertices.map((vertex) => `      { "x": ${vertex.x}, "y": ${vertex.y} }`).join(",\n"),
  "    ]",
  "  },",
  `  "confidence": ${confidence},`,
  `  "name": "${name}"`,
  "}",
].join("\n"));

function Section({ title, children }: { title: string; children: ReactNode }) {
  return <section><h2>{title}</h2>{children}</section>;
}

const StandIn = ({ children }: { children: ReactNode }) => <p className="source">Stand-in data, not an OCI response. {children}</p>;

export default function Page() {
  return (
    <>
      <header className="bar">
        <span className="mark" aria-hidden="true" />
        <a className="name" href="../">OCI Vision</a>
        <nav aria-label="Views">
          <a href="../">Inspect</a>
          <a href="../compare.html">Compare</a>
          <a href="" aria-current="page">Learn</a>
        </nav>
        <a className="github" href={SOURCE}>Source</a>
      </header>

      <main>
        <h1>How to read a vision API response</h1>
        <p className="lede">
          OCI Vision returned {detections.length} boxes for this photo of street dogs. It is {percent(bull.confidence)} sure
          that one of them is a bull.
        </p>
        <Response image={dogsPhoto} region={DOGS} objects={detections} json={json} colors={colors} initial={detections.indexOf(bull)}
          alt="A pack of dogs running down a sunny street past two parked cars and a white van." />
        <p>
          Each result has three parts: a name, a confidence, and a polygon whose corners are fractions of the image width
          and height. There is no fourth part that says whether the result is correct. To find that out, someone has to
          label the photo by hand and compare.
        </p>
        <p>
          We did. This photo has {truth.length} labelled objects: {truth.filter(({ name }) => name === "Dog").length} dogs,{" "}
          {truth.filter(({ name }) => name === "Car").length} cars and {truth.filter(({ name }) => name === "Van").length} van.
          The rest of this page uses them to work out how far to trust the response.
        </p>
        <p className="source">Recorded response from OCI Vision object detection {detectorVersion}. Nothing on this page calls the API.</p>

        <Section title="A box counts when it overlaps enough">
          <p>
            A detected box never lines up exactly with a hand-drawn one, so the comparison needs a tolerance. Intersection
            over union, or IoU, divides the area the two boxes share by the area they cover together. The usual rule is that
            the class must match and IoU must reach 0.5.
          </p>
          <Overlap image={dogsPhoto} region={[0.06, 0.34, 0.56, 1]} target={front} detected={frontMatch.prediction} />
          <p>
            0.5 is stricter than it sounds. Slide a box sideways by a third of its width and it is already there.
            OCI’s own box for this dog scores {frontMatch.iou.toFixed(2)}, and all {all.right} correct boxes in the photo
            pass 0.75. Ask for more and the same response looks worse:
          </p>
          <table className="numbers">
            <thead><tr><th scope="col">Minimum IoU</th><th scope="col">Right</th><th scope="col">Precision</th><th scope="col">Recall</th></tr></thead>
            <tbody>
              {strictness.map(({ minimum, right, precision, recall }) => (
                <tr key={minimum}><th scope="row">{minimum.toFixed(2)}</th><td>{right}</td><td>{percent(precision, 0)}</td><td>{percent(recall, 0)}</td></tr>
              ))}
            </tbody>
          </table>
          <p>A precision figure without its IoU threshold is half a number. Everything below uses 0.5.</p>
        </Section>

        <Section title={`The bull outranks ${WORDS[outranked]} correct boxes`}>
          <p>
            Precision is the share of returned boxes that are right. Recall is the share of labelled objects that were found.
            As returned, precision is {percent(all.precision, 0)} and recall is {percent(all.recall, 0)}. The common fix for a
            wrong answer is a higher confidence threshold, so try to get rid of the bull.
          </p>
          <Threshold image={dogsPhoto} region={DOGS} matches={matches} truth={truth}
            note={`The lowest score returned is ${percent(lowest)}. The Tree box is left out because trees were not labelled.`} />
          <p>
            The threshold has to pass {percent(bull.confidence)}. Precision reaches {percent(pastBull.precision, 0)} there
            because only {WORDS[pastBull.right]} boxes are left, and recall is down to {percent(pastBull.recall, 0)}. Moving the
            threshold the other way does not help either: {WORDS[missedCount]} objects were missed before you touched it, and no
            setting brings them back.
          </p>
          <p>
            Size explains most of what is missing. Every labelled object that fills {percent(smallestLocated)} of the frame or
            more got a box. Nothing at {percent(largestUnseen)} or below did. The one large animal in the missed row is the dog
            that was called a bull. When the detector called something Dog it was right every time, {dogs.right} out
            of {dogs.right + dogs.wrong}, yet it found only {dogs.right} of the {dogs.right + dogs.missed} dogs. This is one
            photo, so treat it as a way of asking questions and measure on your own images.
          </p>
        </Section>

        <Section title="One dog, two answers">
          <p>
            The shaggy dog on the left came back twice, as {bear.name} and as {bearDog.name}. The boxes overlap at
            IoU {iou(bear.box, bearDog.box).toFixed(2)}, so they describe the same animal. Two names on one place is the most
            useful warning in this response, because you can spot it without any labels.
            The inspector lists it under “Worth a second look”.
          </p>
          <DoubleLabel image={dogsPhoto} colors={colors} policies={policies} views={[
            { region: around(bear), objects: [bear, bearDog], alt: "A shaggy tan dog running, boxed twice.", caption: "Two boxes that disagree." },
            { region: around(bull), objects: [bull], alt: "A short-haired tan dog running away from the camera.", caption: "One box, and nothing to contradict it." },
          ]} />
          <p>
            A second opinion works as a tie-break and fails as a filter. The photo labels leave out Bear and Bull, but they
            also leave out Car and Van, which are plainly there. The bull has no rival box, so nothing in the response
            flags it. That one needs a person, or a rule that rejects classes you never expect on a street.
          </p>
        </Section>

        <Section title="Text comes back as four corners">
          <p>
            Text is returned as lines, each with its own quadrilateral. On a sign seen from an angle, the four corners record
            the slant and the perspective. Collapse them to an upright rectangle and that is lost, along with the option of
            straightening the text before you read or display it.
          </p>
          <Board image={boardPhoto} lines={boardLines} initial={0} />
          <p>
            Multiply x by the image width and y by the height before measuring anything. The numbers are fractions of two
            different lengths, so angles and aspect ratios taken straight from them are wrong unless the image is square.
          </p>
          <StandIn>We rendered this board, so the text and polygons are exact. The confidences come from RapidOCR.</StandIn>
        </Section>

        <Section title="A face is a box and five points">
          <p>
            The box says where a face is. The landmarks say how it is turned: the line between the eyes gives the tilt of the
            head and the scale of the face, which is enough to line up a set of portraits.
          </p>
          <Faces image={crewPhoto} faces={faces.map((face, i) => ({ ...face, name: ["Neil Armstrong", "Michael Collins", "Buzz Aldrin"][i] }))} />
          <p>
            The names are ours, from the tags on the suits. Face detection finds faces and does not say whose they are. Also
            check which side “left” means: here <code>LEFT_EYE</code> is the eye on the left of the picture, which is the
            person’s right.
          </p>
          <StandIn>Boxes and landmarks come from OpenCV YuNet. NASA photo S69-31739, public domain.</StandIn>
        </Section>

        <Section title="Read correctly, added up wrong">
          <p>
            This invoice was revised from {invoice.checks[0].working.split(" ")[0]} lenses
            to {revised.checks[0].working.split(" ")[0]} and the totals were never updated. The subtotal reads{" "}
            {revised.subtotal.text} with {percent(revised.subtotal.confidence)} confidence, and that is what the page says.
            The line items come to {pounds(revised.lineSum)}.
          </p>
          <Invoice versions={[
            { name: "Original", image: invoicePhoto, alt: "The original invoice, with two survey lenses.", marks: invoice.marks, checks: invoice.checks },
            { name: "Revised", image: revisedPhoto, alt: "The revised invoice, with three survey lenses and the old totals.", marks: revised.marks, checks: revised.checks },
          ]} />
          <p>
            Confidence covers the reading. Whether the document makes sense is a separate check, and it has to be the right
            one: {revised.checks.length - failed.length} of the {revised.checks.length} sums pass, including subtotal plus VAT,
            because the old totals still agree with each other. With VAT at 20% the total should be {pounds(withVat)},
            and the page asks for {revised.total.text}.
          </p>
          <StandIn>We rendered both invoices, so the text and polygons are exact. The confidences come from RapidOCR.</StandIn>
        </Section>

        <Section title="Check the numbers">
          <p>
            Open the same photo in the <a href="../">inspector</a> or <a href="../compare.html">compare the two invoices</a>. In
            a checkout of the repository, these commands print the scores and sums used here, with no OCI account:
          </p>
          <pre tabIndex={0}>{"oci-vision eval --demo\noci-vision workflow receipt invoice_1001_revised.jpg --demo"}</pre>
        </Section>
      </main>
    </>
  );
}
