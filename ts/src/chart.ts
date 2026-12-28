/**
 * Chord charts: from text, measures, symbols or `[chord, beats]` pairs to a {@link Score}.
 *
 * Twin of `accompy.util` (normalisation, chart strings, time signatures, chord specs,
 * transposition) and `accompy.base.ensure_score`. Chord symbols are rewritten to iReal
 * spellings (`Cm7` -> `C-7`, `Cmaj7` -> `C^7`), as in Python.
 */
import {
  CHORD_SYMBOL_REPLACEMENTS,
  FLAT_KEYS,
  FLAT_NOTES,
  NOTE_TO_SEMITONE,
  SHARP_NOTES,
  UNNORMALIZED_SYMBOLS,
} from "./data.generated.js";
import { parseIrealUrl } from "./ireal.js";
import { isPySpace, pyFloorDiv, pyInt, pyMod, pySplit, pyStrip, ValueError } from "./py.js";
import { isNoChord, NO_CHORD } from "./spelling.js";

/** A chord chart: measures of chord symbols (a measure's chords share it evenly). */
export interface Score {
  measures: string[][];
  title: string;
  composer: string;
  key: string;
  timeSignature: [number, number];
}

/** A chord and how many beats it lasts. */
export type ChordSpec = [chord: string, beats: number];

/** Options shared by the chart readers (Python's keyword-only arguments). */
export interface ChartOptions {
  title?: string;
  key?: string;
  timeSignature?: [number, number];
}

function makeScore(measures: string[][], opts: ChartOptions = {}, composer = ""): Score {
  return {
    measures,
    title: opts.title ?? "Untitled",
    composer,
    key: opts.key ?? "C",
    timeSignature: opts.timeSignature ?? [4, 4],
  };
}

// Longest first (a stable sort: equal lengths keep the table's order), as in Python.
const REPLACEMENTS_LONGEST_FIRST = [...CHORD_SYMBOL_REPLACEMENTS].sort((a, b) => b[0].length - a[0].length);

function rewriteSuffix(part: string): string {
  for (const [old, replacement] of REPLACEMENTS_LONGEST_FIRST) {
    if (part.endsWith(old)) return part.slice(0, part.length - old.length) + replacement;
  }
  return part;
}

/**
 * Rewrite a chord symbol to iReal spelling (`Cmaj7` -> `C^7`, `Dm7b5` -> `Dh7`,
 * `Cdim7` -> `Co7`): each `/`-separated part has its longest matching suffix from
 * `CHORD_SYMBOL_REPLACEMENTS` rewritten, once.
 */
export function normalizeChordSymbol(symbol: string): string {
  const s = pyStrip(symbol);
  if (!s || (UNNORMALIZED_SYMBOLS as readonly string[]).includes(s)) return s;
  return s.split("/").map(rewriteSuffix).join("/");
}

/** A part of a group that names a chord by its degree: `(IV`, `bVII)`. */
const ROMAN_NUMERAL = /^\(?[b#]*[iIvV]/;

/** `(b9, #5)` or `(b9 #5)` as `(b9,#5)`, and `(add 9)` as `(add9)`. */
function withoutSpaces(alterations: string): string {
  const parts = pySplit(alterations);
  if (parts.some((part) => ROMAN_NUMERAL.test(part))) return alterations;
  let joined = "";
  let before = "";
  for (const part of parts) {
    const parted = /[0-9]/.test(before.slice(-1)) && part[0] !== "," && part[0] !== ")";
    joined += (parted ? "," : "") + part;
    before = part;
  }
  return joined;
}

/**
 * The whitespace-separated symbols of `text`. A space inside the parentheses of a symbol
 * (`G7(b9, #5)`: right after it, naming no chord) does not end it, and is left out (or is
 * a comma, when it parts two alterations).
 */
function splitSymbols(text: string): string[] {
  const joined = text.replace(/\([^()A-G]*\)/g, (group, at: number) =>
    at > 0 && !isPySpace(text[at - 1]!) ? withoutSpaces(group) : group,
  );
  return pySplit(joined);
}

/**
 * Measures of normalised chord symbols from a chart string.
 *
 * With bar lines (`| C Am | F G |`), each bar is a measure and `%` or `x` repeats the
 * previous chord; without, each whitespace-separated symbol is a bar.
 */
export function parseChordString(chordString: string): string[][] {
  const s = pyStrip(chordString);
  if (!s.includes("|")) return splitSymbols(s).map((c) => [normalizeChordSymbol(c)]);
  const measures: string[][] = [];
  let last: string | null = null;
  for (const part of s.split("|")) {
    const bar = pyStrip(part);
    if (!bar) continue;
    const normalized: string[] = [];
    for (const token of splitSymbols(bar)) {
      const chord = normalizeChordSymbol(token === "%" || token === "x" ? (last || "C") : token);
      normalized.push(chord);
      last = chord;
    }
    if (normalized.length) measures.push(normalized);
  }
  return measures;
}

/** `"3/4"` -> `[3, 4]`; anything unreadable (or empty) -> `[4, 4]`. */
export function parseTimeSig(ts: string | [number, number] | null | undefined): [number, number] {
  if (!ts) return [4, 4];
  if (Array.isArray(ts)) return ts;
  try {
    const parts = ts.split("/");
    if (parts.length < 2) return [4, 4];
    return [pyInt(parts[0]!), pyInt(parts[1]!)];
  } catch (error) {
    if (error instanceof ValueError) return [4, 4];
    throw error;
  }
}

/**
 * By how many beats durations may miss a bar line and still end on it: more than what
 * times rounded to a millisecond are off, and too short for a chord.
 */
const BAR_TOLERANCE = 0.02;

/**
 * The shortest silence, in beats, that a bar of a Score can show: its chords share it by
 * whole beats, so a shorter one would silence more than it lasts.
 */
const SHORTEST_SILENCE = 1;

/**
 * The chords normalized, silences in a row joined, and those too short to show given to the
 * chord before (at the start, to the one after), so that every beat is kept.
 */
function withWholeSilences(chords: Iterable<ChordSpec>): ChordSpec[] {
  const joined: ChordSpec[] = [];
  for (const [raw, beats] of chords) {
    const chord = normalizeChordSymbol(raw);
    if (beats <= 0) continue;
    const last = joined[joined.length - 1];
    if (last && isNoChord(chord) && isNoChord(last[0])) last[1] += Number(beats);
    else joined.push([chord, Number(beats)]);
  }
  if (joined.length < 2) return joined;
  const kept: ChordSpec[] = [];
  let lead = 0;
  for (const [chord, beats] of joined) {
    if (beats >= SHORTEST_SILENCE || !isNoChord(chord)) {
      kept.push([chord, lead + beats]);
      lead = 0;
    } else if (kept.length) kept[kept.length - 1]![1] += beats;
    else lead = beats;
  }
  return kept;
}

/**
 * A Score from `[chord, beats]` pairs. A chord that is still sounding at the end of a bar
 * goes on in the next one; a bar has no beats of its own, only chords in their order.
 * No-chord symbols take their beats like chords, a silence of less than a beat goes to
 * the chord before it; non-positive durations are dropped.
 */
export function scoreFromChordSpecs(chords: Iterable<ChordSpec>, opts: ChartOptions = {}): Score {
  const beatsPerBar = (opts.timeSignature ?? [4, 4])[0];
  const measures: string[][] = [];
  let bar: string[] = [];
  let barBeats = 0;
  for (const [chord, beats] of withWholeSilences(chords)) {
    let left = beats;
    if (bar.length) {
      const room = beatsPerBar - barBeats;
      bar.push(chord);
      barBeats += Math.min(left, room);
      left -= room;
      if (barBeats >= beatsPerBar - BAR_TOLERANCE) {
        measures.push(bar);
        bar = [];
      }
      if (left <= BAR_TOLERANCE) continue;
    }
    const fullBars = pyFloorDiv(left + BAR_TOLERANCE, beatsPerBar);
    for (let i = 0; i < fullBars; i++) measures.push([chord]);
    left -= fullBars * beatsPerBar;
    if (left > BAR_TOLERANCE || (!fullBars && left > 0)) {
      bar = [chord];
      barBeats = left;
    }
  }
  if (bar.length) measures.push(bar);
  return makeScore(measures, opts);
}

/**
 * The Score as `[chord, beats]` pairs, each chord taking its share of the bar; a bar
 * without a chord is a no-chord (`N.C.`) bar.
 */
export function scoreToChordSequence(score: Score): ChordSpec[] {
  const beatsPerBar = score.timeSignature[0];
  const out: ChordSpec[] = [];
  for (const measure of score.measures) {
    const symbols = measure.length ? measure : [NO_CHORD];
    for (const symbol of symbols) out.push([symbol, beatsPerBar / symbols.length]);
  }
  return out;
}

function isScore(value: unknown): value is Score {
  return typeof value === "object" && value !== null && !Array.isArray(value) && "measures" in value;
}

/**
 * Coerce any chart form to a {@link Score}: a Score (returned as is), a chart string or an
 * iReal URL (`irealb://`, `irealbook://`), measures (`[["C", "Am"], ["F"]]`), chord
 * symbols one per bar, or `[chord, beats]` pairs. Anything else throws a TypeError.
 */
export function ensureScore(chords: unknown, opts: ChartOptions = {}): Score {
  if (isScore(chords)) return chords;
  if (typeof chords === "string") {
    const s = pyStrip(chords);
    if (s.startsWith("irealbook://") || s.startsWith("irealb://")) return parseIrealUrl(s);
    return makeScore(parseChordString(s), opts);
  }
  if (Array.isArray(chords)) {
    const items: unknown[] = chords;
    const isMeasure = (x: unknown) => Array.isArray(x) && x.every((c) => typeof c === "string");
    if (items.length && items.every(isMeasure)) {
      return makeScore((items as string[][]).map((m) => m.map(normalizeChordSymbol)), opts);
    }
    if (!items.length) return makeScore([], opts);
    if (items.every((x) => typeof x === "string")) {
      return makeScore((items as string[]).map((x) => [normalizeChordSymbol(x)]), opts);
    }
    // Python's bool is an int, so [chord, true] is [chord, 1].
    const isSpec = (x: unknown) =>
      Array.isArray(x) && x.length === 2 && typeof x[0] === "string" && ["number", "boolean"].includes(typeof x[1]);
    if (items.every(isSpec)) {
      return scoreFromChordSpecs((items as [string, number | boolean][]).map(([c, b]) => [c, Number(b)]), opts);
    }
  }
  throw new TypeError(
    "Unsupported chords input. Expected Score, chord string, iReal URL, " +
      "list of (chord, beats) tuples, iterable of chord symbols, or measures list.",
  );
}

const NOTE_INDEX = new Map<string, number>(NOTE_TO_SEMITONE as readonly (readonly [string, number])[]);

/** Transpose a note name (`C`, `Eb`, `F#`); flats by default when going down. */
export function transposeNote(name: string, semitones: number, opts: { useFlat?: boolean | null } = {}): string {
  const index = NOTE_INDEX.get(name);
  if (index === undefined) return name;
  if (!Number.isInteger(semitones)) throw new TypeError("list indices must be integers or slices, not float");
  const useFlat = opts.useFlat ?? semitones < 0;
  return (useFlat ? FLAT_NOTES : SHARP_NOTES)[pyMod(index + semitones, 12)]!;
}

/** Transpose a chord symbol's root (and slash bass); the quality is kept as written. */
export function transposeChord(chord: string, semitones: number, opts: { useFlat?: boolean | null } = {}): string {
  if (!chord || chord === "N.C." || chord === "NC") return chord;
  const slash = chord.indexOf("/");
  if (slash >= 0) {
    return `${transposeChord(chord.slice(0, slash), semitones, opts)}/${transposeChord(chord.slice(slash + 1), semitones, opts)}`;
  }
  const match = /^([A-G][#b]?)([^\n]*)/.exec(chord); // Python's `.` stops only at \n
  if (!match) return chord;
  return transposeNote(match[1]!, semitones, opts) + match[2]!;
}

/** The Score in `targetKey` (spelled with flats for flat keys), titled `"<title> (<key>)"`. */
export function transposeScore(score: Score, targetKey: string): Score {
  const semitones = (NOTE_INDEX.get(targetKey) ?? 0) - (NOTE_INDEX.get(score.key) ?? 0);
  const useFlat = targetKey.includes("b") || (FLAT_KEYS as readonly string[]).includes(targetKey);
  return {
    measures: score.measures.map((m) => m.map((c) => transposeChord(c, semitones, { useFlat }))),
    title: `${score.title} (${targetKey})`,
    composer: score.composer,
    key: targetKey,
    timeSignature: score.timeSignature,
  };
}
