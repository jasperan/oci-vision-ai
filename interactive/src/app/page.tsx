import type { ReactNode } from "react";
import { Bill } from "@/components/Bill";
import { Board } from "@/components/Board";
import { DoubleLabel, type Policy } from "@/components/DoubleLabel";
import { Faces } from "@/components/Faces";
import { Overlap } from "@/components/Overlap";
import { Response } from "@/components/Response";
import { Source } from "@/components/Source";
import { Threshold } from "@/components/Threshold";
import crewPhoto from "@/gallery/images/apollo11_crew.jpg";
import boardPhoto from "@/gallery/images/departures_board.jpg";
import billPhoto from "@/gallery/images/restaurant_bill.jpg";
import waterholePhoto from "@/gallery/images/waterhole.jpg";
import { bill, boardLines, classes, detections, faces, matches, photoLabels, rawObjects, smallDetections, truth } from "@/data/gallery";
import { PALETTE, boxArea, iou, matchDetections, money, percent, score, share, type Box, type Found } from "@/data/vision";

// The top of the photo is empty sky.
const WATERHOLE: Box = [0, 0.36, 1, 1];
const WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"];

const SOURCE = "https://github.com/jasperan/oci-vision-ai";

const names = [...new Set(detections.map(({ name }) => name))];
const colors = Object.fromEntries(names.map((name, i) => [name, PALETTE[i]]));
const fits = (a: Found, b: Found) => iou(a.box, b.box) >= 0.5;

const all = score(matches, truth.length);
const elephant = truth.find(({ name }) => name === "Elephant")!;
const springbok = truth.filter(({ name }) => name === "Deer");
const camel = detections.find(({ name }) => name === "Camel")!;
const outranked = matches.filter((match) => match.truth && match.prediction.confidence < camel.confidence).length;
const pastCamel = score(matches.filter(({ prediction }) => prediction.confidence > camel.confidence), truth.length);
const worst = Math.min(...matches.map(({ prediction: { confidence } }) =>
  score(matches.filter(({ prediction }) => prediction.confidence >= confidence), truth.length).precision));
const deer = score(matches.filter(({ prediction }) => prediction.name === "Deer"), springbok.length);
const lowest = Math.min(...detections.map(({ confidence }) => confidence));

// An animal was located if any box fits it, whatever the label says.
const located = truth.filter((object) => detections.some((detection) => fits(detection, object)));
const unseen = truth.filter((object) => !located.includes(object));
const misnamed = located.filter((object) => !matches.some((match) => match.truth === object));
const smallestLocated = Math.min(...located.map(({ box }) => boxArea(box)));
const largestUnseen = Math.max(...unseen.map(({ box }) => boxArea(box)));

const front = truth.reduce((a, b) => (boxArea(b.box) > boxArea(a.box) ? b : a));
const frontMatch = matches.find((match) => match.truth === front)!;
const bestFit = Math.max(...matches.filter((match) => match.truth).map((match) => match.iou));
const strictness = [0.5, 0.75, 0.9].map((minimum) => ({
  minimum, ...score(matchDetections(detections, truth, classes, minimum), truth.length),
}));

// The pair of boxes that sit on the same animal, higher score first.
const second = detections.find((object, i) => detections.some((other, j) => j < i && fits(object, other)))!;
const first = detections.find((object) => object !== second && fits(object, second))!;
const rescore = (dropped: Found[]) =>
  score(matchDetections(detections.filter((object) => !dropped.includes(object)), truth, classes), truth.length);
const listed = new Set(photoLabels.map(({ name }) => name));
const unlisted = detections.filter(({ name }) => !listed.has(name));
const policies: Policy[] = [
  { name: "Keep every box", dropped: [], scores: all,
    effect: `${first.name} counts as right, ${second.name} and ${camel.name} as wrong.` },
  { name: "One box per place, higher score wins", dropped: [second.id], scores: rescore([second]),
    effect: `${second.name} goes. ${camel.name} stays, because no other box competes with it.` },
  { name: "Only names the photo labels also list", dropped: unlisted.map(({ id }) => id), scores: rescore(unlisted),
    effect: `${[...new Set(unlisted.map(({ name }) => name))].join(", ")} all go. Tree was right, and a correct Elephant box would have gone too.` },
];

const around = ({ box: [l, t, r, b] }: Found): Box => {
  const w = 0.14, h = (w * waterholePhoto.width) / waterholePhoto.height;
  const x = (l + r) / 2 - w / 2, y = (t + b) / 2 - h / 2;
  return [x, y, x + w, y + h];
};

// The same photo at two sizes, animal by animal.
const place = ({ box: [l, , r] }: Found) => {
  const x = (l + r) / 2;
  return x < 0.15 ? "far left" : x < 0.4 ? "left" : x < 0.65 ? "centre" : "right";
};
const changed = truth
  .map((animal) => {
    const [large, small] = [detections, smallDetections].map((objects) => objects.filter((object) => fits(object, animal)));
    return { animal, large, small };
  })
  .filter(({ large, small }) => large.map(({ name }) => name).join() !== small.map(({ name }) => name).join());
const list = (objects: Found[]) => objects.map(({ name, confidence }) => `${name} ${percent(confidence)}`).join(", ") || "no box";

const lineOf = (text: string) => boardLines.findIndex((line) => line.text === text);
const thai = lineOf("@3 That"), piedmont = lineOf("PrROnT"), midFlip = lineOf("618");
const doubtful = boardLines.filter(({ confidence }) => confidence < 0.75).length;

const crew = [...faces].sort((a, b) => a.polygon[0][0] - b.polygon[0][0])
  .map((face, i) => ({ ...face, name: ["Neil Armstrong", "Michael Collins", "Buzz Aldrin"][i] }));

const [dish, , dishPrice] = bill.dropped[0];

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
          OCI Vision returned {detections.length} boxes for this photo of a waterhole in Namibia. It
          is {percent(camel.confidence)} sure that the elephant is a camel.
        </p>
        <Response image={waterholePhoto} region={WATERHOLE} objects={detections} json={json} colors={colors} initial={detections.indexOf(camel)}
          alt="Springbok graze on dry grass in front of a waterhole. An elephant drinks on the far side." />
        <Source id="waterhole" cropped />
        <p>
          Each result has three parts: a name, a confidence, and a polygon whose corners are fractions of the image width
          and height. There is no fourth part that says whether the result is correct. To find that out, someone has to
          label the photo by hand and compare.
        </p>
        <p>
          We did. We drew a box around every animal at least 75 pixels across and left out the herd at the water. That
          gives {truth.length} labelled animals: {springbok.length} springbok and {truth.length - springbok.length} elephant.
          Springbok are antelopes, not deer, but Deer is the closest name the detector returned, so we count it as right. The
          rest of this page uses these labels to work out how far to trust the response.
        </p>
        <p className="source">Every response on this page was recorded from OCI. Nothing here calls the API.</p>

        <Section title="A box counts when it overlaps enough">
          <p>
            A detected box never lines up exactly with a hand-drawn one, so the comparison needs a tolerance. Intersection
            over union, or IoU, divides the area the two boxes share by the area they cover together. The usual rule is that
            the name must match and IoU must reach 0.5.
          </p>
          <Overlap image={waterholePhoto} region={[0.55, 0.62, 1, 1]} target={front} detected={frontMatch.prediction} />
          <Source id="waterhole" cropped />
          <p>
            0.5 is stricter than it sounds. Slide a box sideways by a third of its width and it is already there.
            OCI’s own box for this springbok scores {frontMatch.iou.toFixed(2)}. Raise the minimum to 0.75 and nothing
            changes. Raise it to 0.9 and the same response looks far worse:
          </p>
          <table className="numbers">
            <thead><tr><th scope="col">Minimum IoU</th><th scope="col">Right</th><th scope="col">Precision</th><th scope="col">Recall</th></tr></thead>
            <tbody>
              {strictness.map(({ minimum, right, precision, recall }) => (
                <tr key={minimum}><th scope="row">{minimum.toFixed(2)}</th><td>{right}</td><td>{share(precision)}</td><td>{share(recall)}</td></tr>
              ))}
            </tbody>
          </table>
          <p>
            A precision figure without its IoU threshold is half a number. Everything below uses 0.5. A good fit is not a
            right answer either: the Camel box fits the elephant at {iou(camel.box, elephant.box).toFixed(2)}, and the best
            correct box on the page manages {bestFit.toFixed(2)}.
          </p>
        </Section>

        <Section title={`The camel outranks ${WORDS[outranked]} correct boxes`}>
          <p>
            Precision is the share of returned boxes that are right. Recall is the share of labelled animals that were found.
            As returned, precision is {share(all.precision)} and recall is {share(all.recall)}. The common fix for a
            wrong answer is a higher confidence threshold, so try to get rid of the camel.
          </p>
          <Threshold image={waterholePhoto} region={WATERHOLE} matches={matches} truth={truth}
            note={`The lowest score returned is ${percent(lowest)}, for the tree. It is left out because trees were not labelled.`} />
          <Source id="waterhole" cropped />
          <p>
            The threshold has to pass {percent(camel.confidence)}. Precision reaches {share(pastCamel.precision)} there
            because only {WORDS[pastCamel.right]} boxes are left, and recall is down to {share(pastCamel.recall)}. On the way
            up, precision falls as low as {share(worst)}, because correct boxes drop out before the camel does. Moving
            the threshold the other way does not help either: {WORDS[all.missed]} animals were missed before you touched it, and
            no setting brings them back.
          </p>
          <p>
            {WORDS[misnamed.length].replace(/^./, (c) => c.toUpperCase())} of the {WORDS[all.missed]} did get a box, under the wrong name: the elephant, and the
            springbok on the far left that came back as a giraffe. The other {WORDS[unseen.length]} got nothing. Size does not explain
            it: the largest of them fills {percent(largestUnseen, 2)} of the frame, and the giraffe got its box
            at {percent(smallestLocated, 2)}. Crowding might. The hand-drawn boxes of all {WORDS[unseen.length]} overlap
            a neighbour’s, and every animal standing clear got a box.
          </p>
          <p>
            When the detector said Deer it was right every time, {deer.right} out of {deer.right + deer.wrong}, yet it found
            only {deer.right} of the {springbok.length} springbok. This is one photo, so treat it as a way of asking questions and
            measure on your own images.
          </p>
        </Section>

        <Section title="Two names for one animal">
          <p>
            One springbok came back twice, as {first.name} and as {second.name}. The boxes overlap at
            IoU {iou(first.box, second.box).toFixed(2)}, so they describe the same animal. Two names on one place is the most
            useful warning in this response, because you can spot it without any labels.
            The inspector lists it under “Worth a second look”.
          </p>
          <DoubleLabel image={waterholePhoto} colors={colors} policies={policies} views={[
            { region: around(first), objects: [first, second], alt: "A springbok grazing, boxed twice.", caption: "Two boxes, one on top of the other." },
            { region: around(camel), objects: [camel], alt: "An elephant drinking at the edge of the water.", caption: "One box, and nothing to contradict it." },
          ]} />
          <Source id="waterhole" cropped />
          <p>
            The photo labels are a second opinion from a different model. Its top label is {photoLabels[0].name},
            at {percent(photoLabels[0].confidence)}: the right name for most of these animals, and one the detector never used. Its{" "}
            {WORDS[photoLabels.length]} labels include neither Camel nor Elephant, so it can cast doubt on the camel but cannot
            correct it.
          </p>
          <p>
            You can also ask the same model again. We shrank the photo from 2048 to 512 pixels wide, which changes little for
            a person looking at it. These animals got a different answer:
          </p>
          <table>
            <thead><tr><th scope="col">Animal</th><th scope="col">2048 px</th><th scope="col">512 px</th></tr></thead>
            <tbody>
              {changed.map(({ animal, large, small }) => (
                <tr key={animal.id}>
                  <th scope="row">{animal === elephant ? "Elephant" : `Springbok, ${place(animal)}`}</th><td>{list(large)}</td><td>{list(small)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p>An answer that changes when the scene did not is one to check by eye.</p>
        </Section>

        <Section title="Text comes back as four corners">
          <p>
            Text is returned as lines, each with its own quadrilateral. On a sign seen from an angle, the four corners record
            the slant and the perspective. Collapse them to an upright rectangle and that is lost, along with the option of
            straightening the text before you read or display it.
          </p>
          <Board image={boardPhoto} region={[0, 0.17, 0.84, 1]} lines={boardLines} initial={0} stops={[
            { name: "Thai logo", line: thai }, { name: "Piedmont logo", line: piedmont }, { name: "Row mid-flip", line: midFlip },
          ]} />
          <Source id="departures_board" />
          <p>
            Multiply x by the image width and y by the height before measuring anything. The numbers are fractions of two
            different lengths, so angles and aspect ratios taken straight from them are wrong unless the image is square.
          </p>
          <p>
            Confidence is a better guide here than it was for the elephant. All {WORDS[doubtful]} lines that score under 75% are
            misread, mostly airline logos and small print. The Thai logo came back
            as <code>{boardLines[thai].text}</code> at {percent(boardLines[thai].confidence)} and Piedmont
            as <code>{boardLines[piedmont].text}</code> at {percent(boardLines[piedmont].confidence)}. It still lets some through.
            One row was changing when the photo was taken, and all that came back of it
            is <code>{boardLines[midFlip].text}</code>, at {percent(boardLines[midFlip].confidence)}.
          </p>
        </Section>

        <Section title="A face is a box and five points">
          <p>
            The box says where a face is. The landmarks say how it is turned: the line between the eyes gives the tilt of the
            head and the scale of the face, which is enough to line up a set of portraits.
          </p>
          <Faces image={crewPhoto} faces={crew} />
          <Source id="apollo11_crew" />
          <p>
            The names are ours, from the tags on the suits. Face detection finds faces and does not say whose they are. Also
            check which side “left” means: here <code>LEFT_EYE</code> is the eye on the left of the picture, which is the
            person’s right.
          </p>
          <p>
            Each face has two scores. Confidence is about whether this is a face at all, and quality is about how good the
            picture of it is. They need not agree, so do not use one for the other.
          </p>
        </Section>

        <Section title="The bill is right, the reading is not">
          <p>
            This restaurant bill lists {WORDS[bill.rows.length]} dishes and drinks, and they add up to its subtotal
            of {bill.subtotal.text}. OCI Document Understanding returns them twice, as a table and as line items ready for a
            program to use. The table is complete. The line items come to {money(bill.itemSum)}.
          </p>
          <Bill image={billPhoto} region={[0.14, 0.16, 0.92, 0.82]} marks={bill.marks} checks={bill.checks}
            alt="A printed restaurant bill held over a table: five items, a subtotal, two taxes and a total." />
          <Source id="restaurant_bill" cropped />
          <p>
            The {dish.text.toLowerCase()}, at {money(dishPrice.amount)}, never became a line item. No score warns you: the {WORDS[bill.items.length]} items
            that did come back have high confidence, and a missing one has none. Adding up the amounts finds the gap, and
            comparing the two readings names the dish.
          </p>
          <p>
            A check has to know what it is missing, too. The total is {money(bill.total.amount - bill.subtotal.amount)} more than
            the subtotal, and the bill explains it with two printed taxes. The response has them as lines of text but not as
            fields, so a script that compared only the fields would accuse a correct bill. That sum is left out here.
          </p>
        </Section>

        <Section title="Check the numbers">
          <p>
            Open the same photos in the <a href="../">inspector</a> or <a href="../compare.html">compare the two sizes of the
            waterhole</a>. In a checkout of the repository, these commands print the scores, differences and sums used here, with
            no OCI account:
          </p>
          <pre tabIndex={0}>{"oci-vision eval --demo\noci-vision compare waterhole.jpg waterhole_small.jpg --demo\noci-vision workflow receipt restaurant_bill.jpg --demo"}</pre>
        </Section>
      </main>
    </>
  );
}
