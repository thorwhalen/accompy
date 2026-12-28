/**
 * Chord symbols in the spellings the tonal tables read: the twin of
 * `accompy.chord_spelling` for `library="tonal"`, the only library of this package.
 *
 * Charts spell one chord many ways (`C^7`, `CM7`, `C7M`, `CΔ`). {@link chordSpellings} gives
 * the spellings to look up for a symbol, in order: as it is written, when the tables have
 * it; in one standard spelling; then as simpler chords of the same family.
 */
import {
  LETTER_OF_SOLFEGE,
  PY_WHITESPACE,
  SOLFEGE_BASS,
  SOLFEGE_ROOT,
  TONAL_CHORD_QUALITY,
  TONAL_QUALITY_SPELLINGS,
  TONAL_ROOT_SPELLINGS,
} from "./data.generated.js";
import { pyStrip } from "./py.js";

const KNOWN = new Set<string>(TONAL_CHORD_QUALITY.map(([quality]) => quality));
const OWN_QUALITIES = new Map<string, string>(Object.entries(TONAL_QUALITY_SPELLINGS));
const OWN_ROOTS = new Map<string, string>(Object.entries(TONAL_ROOT_SPELLINGS));

/** Python's `\s`, as the inside of a character class (JavaScript's differs). */
const SPACE = PY_WHITESPACE.map((c) => `\\u{${c.toString(16)}}`).join("");
const NO_CHORD_TEXT = new RegExp(`^(?:n|n\\.?[${SPACE}]?c\\.?|no[${SPACE}]?chord)?$`, "iu");
const CHORD = /^([A-G][#b]?)([\s\S]*?)(?:\/([A-G][#b]?))?$/;
const LETTER_OF = new Map<string, string>(Object.entries(LETTER_OF_SOLFEGE));
const SOLFEGE = new RegExp(`^(?:${SOLFEGE_ROOT})`);
const BASS = new RegExp(SOLFEGE_BASS);

/** What a quality is made of, tried in this order at each point of it (Python's `_TOKEN`). */
const TOKEN = new RegExp(
  [
    `(?<gap>[${SPACE},:()/]+)`,
    "(?<half>hdim7?|[øØ]7?|h(?![a-z])7?)",
    "(?<dim>dim(?!5)|[°º]|o(?![a-z]))",
    "(?<add>add(?<addSign>[#b]?)(?<addDegree>\\p{Nd}+))",
    "(?<alt>alt)",
    "(?<sus>sus(?<susDegree>[24]?))",
    "(?<major>[Mm][Aa][Jj](?:or|OR)?|[Mm][Aa](?![DdUu])|M(?![Ii])|\\^)",
    "(?<triangle>[\\u0394\\u25b3\\u2206]7?)",
    "(?<minor>[Mm][Ii][Nn](?:or|OR)?|[Mm][Ii]|m)",
    "(?<aug>aug)",
    "(?<sign>dim|[#b+\\-]|)(?<degree>1[13]|[2-79])(?<after>[+#b\\-](?!\\p{Nd}))?",
  ].join("|"),
  "uy",
);
const SIGNS: Record<string, string> = { "+": "#", "-": "b", dim: "b" };

/** The symbol written where no chord sounds ({@link isNoChord} reads the others). */
export const NO_CHORD = "N.C.";

/** Whether a chart's symbol says that no chord sounds (`N.C.`, `NC`, `n`, `no chord`, nothing). */
export function isNoChord(symbol: string): boolean {
  return NO_CHORD_TEXT.test(symbol.replace(/^[ ()]+/, "").replace(/[ ()]+$/, ""));
}

/** What a chord's quality says: its triad, and what is stacked on it or changed. */
interface Quality {
  triad: string; // "" (major), "m", "dim", "aug"
  major: boolean; // a major seventh
  extension: number; // 0, 6, 7, 9, 11 or 13; 69 is a sixth with a ninth
  altered: string[]; // "b9", "#5", "alt"
  sus: string;
  added: string[]; // "add9"
}

const quality = (parts: Partial<Quality> = {}): Quality => ({
  triad: "",
  major: false,
  extension: 0,
  altered: [],
  sus: "",
  added: [],
  ...parts,
});

/** The standard spelling (`m7b5`, `maj9`, `7b9sus4`, `madd9`). */
function standard(q: Quality): string {
  const extension = q.extension ? String(q.extension) : "";
  let altered = q.altered.join("");
  if (altered && !extension) altered = `(${altered})`; // C(#5) is not C# with a fifth
  return q.triad + (q.major && extension ? "maj" : "") + extension + altered + q.sus + q.added.join("");
}

const LOWER: Record<number, number> = { 69: 6, 13: 11, 11: 9, 9: 7 };

/** The next simpler chord of the same family; null for a plain triad. */
function simpler(q: Quality): Quality | null {
  if (q.added.length) return { ...q, added: q.added.slice(0, -1) };
  const fifths = q.altered.filter((a) => a === "b5" || a === "#5");
  const toNinth = q.altered.filter((a) => !["11", "13"].includes(a.slice(1)));
  const beyondFifths = fifths.length !== q.altered.length;
  if (beyondFifths && q.extension > 7 && q.extension < 69 && (q.extension > 9 || toNinth.length !== fifths.length)) {
    return { ...q, extension: 7 }; // 13b9 has no natural ninth, 13 has
  }
  if (toNinth.length !== q.altered.length) return { ...q, altered: toNinth };
  if (beyondFifths) return { ...q, altered: fifths };
  if (q.extension > 7) return { ...q, extension: LOWER[q.extension]! };
  if (q.triad === "m" && fifths.includes("b5")) return quality({ triad: "dim" });
  if (q.altered.length) return { ...q, altered: [] };
  if (q.extension) return { ...q, extension: 0, major: false };
  if (q.sus && q.triad) return { ...q, triad: "" }; // sus4#5
  if (q.sus || q.triad === "aug") return quality();
  return null;
}

/** `q`, then simpler and simpler chords of its family. */
function simplerChords(q: Quality): Quality[] {
  const out: Quality[] = [];
  for (let current: Quality | null = q; current; ) {
    out.push(current);
    const next: Quality | null = simpler(current);
    // What is altered says more than the 9.
    if (next && current.extension === 9 && next.extension === 9) out.push({ ...current, extension: 7 });
    current = next;
  }
  return out;
}

/** What a chord's quality says, up to the first thing that means nothing here. */
function readQuality(written: string): Quality {
  let text = pyStrip(written);
  if (text.startsWith(":")) text = text.slice(1); // "D:min", as MusicGen writes it
  let triad = text[0] === "-" ? "m" : text[0] === "+" ? "aug" : "";
  let at = triad ? 1 : 0;
  let major = false;
  let sus = "";
  let grouped = false;
  const natural: number[] = [];
  const altered: string[] = [];
  const added: string[] = [];
  while (at < text.length) {
    TOKEN.lastIndex = at;
    const match = TOKEN.exec(text);
    if (!match) break;
    at = TOKEN.lastIndex;
    const g = match.groups as Record<string, string | undefined>;
    if (g.gap) grouped ||= /[(/]/.test(g.gap);
    else if (g.half) {
      triad = "m";
      altered.push("b5");
      natural.push(7);
    } else if (g.dim) triad = "dim";
    else if (g.add) {
      const degree = { "2": "9", "4": "11" }[g.addDegree!] ?? g.addDegree!;
      added.push(`add${g.addSign}${degree}`);
    } else if (g.alt) altered.push("alt");
    else if (g.sus) sus = `sus${g.susDegree || "4"}`;
    else if (g.major) major = true;
    else if (g.triangle) {
      major = true;
      natural.push(7);
    } else if (g.minor) triad = "m";
    else if (g.aug) triad = "aug";
    else {
      const degree = Number(g.degree);
      const sign = g.sign || g.after;
      if (degree === 7) {
        natural.push(7);
        major ||= g.sign === "#";
        if (g.after === "+" || g.after === "#") altered.push("#5");
      } else if (sign) altered.push((SIGNS[sign] ?? sign) + degree);
      else if (degree > 7 && grouped && Math.max(0, ...natural) < 6) {
        added.push(`add${degree}`); // C(9) has no seventh, C9 has one
      } else natural.push(degree);
    }
  }
  return stacked(triad, major, sus, natural, altered, added);
}

/** The quality whose parts were read, each put where it belongs in the stack. */
function stacked(
  triad: string,
  major: boolean,
  sus: string,
  natural: number[],
  altered: string[],
  added: string[],
): Quality {
  if (natural.length === 1 && natural[0] === 5 && !triad) return quality({ sus: "5" }); // a power chord
  if (natural.includes(2)) added.push("add9");
  if (natural.includes(4)) {
    if (triad === "m") added.push("add11");
    else sus ||= "sus4";
  }
  if (sus && triad === "m") triad = ""; // what is suspended is the third
  const stack = new Set(natural.filter((degree) => degree >= 6));
  if (altered.includes("alt")) stack.add(7);
  let extension = Math.max(0, ...stack);
  if (stack.has(6) && natural.find((degree) => degree >= 6) === 6 && !stack.has(7)) {
    extension = stack.has(9) ? 69 : 6;
    if (stack.has(11)) added.push("add11");
  }
  const only = altered.length === 1 ? altered[0] : "";
  if (triad === "aug" && extension) {
    triad = "";
    altered = ["#5", ...altered];
  } else if (!triad && !extension && only === "#5") {
    triad = "aug";
    altered = [];
  } else if (triad === "m" && !extension && only === "b5") {
    triad = "dim";
    altered = [];
  }
  return {
    triad,
    major: major && ![0, 6, 69].includes(extension),
    extension,
    altered: [...new Set(altered)],
    sus,
    added: [...new Set(added)],
  };
}

/**
 * The spellings of `symbol` to look up in tonal's tables, the most faithful first; the last
 * ones are simpler chords of the same family. A symbol that does not start with a note name
 * comes back as it is.
 */
export function chordSpellings(symbol: string): string[] {
  const plain = pyStrip(symbol)
    .replace(/\u266f/g, "#")
    .replace(/\u266d/g, "b");
  const text = plain
    .replace(SOLFEGE, (name) => LETTER_OF.get(name)!)
    .replace(BASS, (_, name: string) => `/${LETTER_OF.get(name)!}`);
  const match = CHORD.exec(text);
  if (!match) return [text];
  const [, root, written, bass] = match as unknown as [string, string, string, string | undefined];
  const own = (name: string) => OWN_ROOTS.get(name) ?? name;
  const qualities = KNOWN.has(written) ? [written] : [];
  for (const q of simplerChords(readQuality(written.normalize("NFKC")))) {
    const spelling = standard(q);
    if (OWN_QUALITIES.has(spelling) || KNOWN.has(spelling)) qualities.push(OWN_QUALITIES.get(spelling) ?? spelling);
  }
  const end = bass ? `/${own(bass)}` : "";
  return [...new Set(qualities)].map((q) => own(root) + q + end);
}
