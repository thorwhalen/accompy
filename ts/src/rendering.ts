/**
 * Beats of one pass of a chart, the TypeScript twin of `accompy.rendering.chord_beats`.
 *
 * The contract: pipe charts (`| C | G |`, as `parseChordString` reads them), Scores, iReal
 * URLs, `[chord, beats]` pairs, measures and one-symbol-per-bar lists. Python's string path
 * also reads plain-text, ChordPro and musicgen charts through its converter pipeline; this
 * twin does not: ChordPro and `chord:beats` strings throw a ValueError rather than give a
 * different count, so write them as pipe charts.
 */
import { ensureScore, scoreToChordSequence, type ChordSpec } from "./chart.js";
import { pyStrip, pySum, ValueError } from "./py.js";
import { resolveSkeleton } from "./skeletons.js";

/** Options of `chordBeats` (Python's keyword-only arguments; `bpm` is accepted and unused). */
export interface ChordBeatsOptions {
  bpm?: number;
  timeSignature?: readonly [number, number] | string | null;
  rhythmicSkeleton?: string | readonly number[] | null;
}

/** The forms `chordBeats` reads; anything else is rejected by the chart reader. */
export type ChordBeatsInput = string | readonly unknown[] | { measures: unknown };

const SIGNATURE = /^([0-9]+)\/([0-9]+)$/u;

/** `[beats, unit]` from `[3, 4]` or `"3/4"`; a ValueError for anything else (Python `chord_parsers.check_time_signature`). */
function checkSignature(timeSignature: unknown): [number, number] {
  let parts: unknown[] | null = null;
  if (typeof timeSignature === "string") {
    const m = SIGNATURE.exec(pyStrip(timeSignature));
    parts = m ? [Number(m[1]), Number(m[2])] : null;
  } else if (Array.isArray(timeSignature) && timeSignature.length === 2) {
    parts = [...timeSignature];
  }
  if (parts === null || !parts.every((n) => typeof n === "number" && Number.isInteger(n) && n > 0)) {
    throw new ValueError(
      `time_signature must be (beats, unit) of positive ints or "beats/unit", not ${JSON.stringify(timeSignature)}`,
    );
  }
  return parts as [number, number];
}

/** ChordPro (`{title: x}`, `[C]word`) and `chord:beats` strings: read by Python, not by this twin. */
const UNSUPPORTED_TEXT = /\{[a-z_]+\s*:|\[[A-G][^\]\s]*\]|(?:^|\s)[A-G][#b♯♭]?[^\s:|]*:\d|^[ \t]*[A-Za-z]{2,}[ \t]*:/mu;

const isIreal = (chords: unknown): boolean =>
  typeof chords === "string" && /^(?:irealbook|irealb):\/\//u.test(pyStrip(chords));

function isScoreLike(chords: unknown): boolean {
  return typeof chords === "object" && chords !== null && !Array.isArray(chords) && "measures" in chords;
}

function isBeatPairs(chords: unknown): boolean {
  return (
    Array.isArray(chords) &&
    chords.length > 0 &&
    chords.every(
      (c) => Array.isArray(c) && c.length === 2 && typeof c[0] === "string" && ["number", "boolean"].includes(typeof c[1]),
    )
  );
}

/** The signature to count `chords` in; null keeps whatever the input says (Python `_bar_signature`). */
function barSignature(
  chords: unknown,
  timeSignature: ChordBeatsOptions["timeSignature"],
  rhythmicSkeleton: ChordBeatsOptions["rhythmicSkeleton"],
): [number, number] | null {
  if (timeSignature !== undefined && timeSignature !== null) return checkSignature(timeSignature);
  const own = isScoreLike(chords) || isBeatPairs(chords) || isIreal(chords);
  if (own || rhythmicSkeleton === undefined || rhythmicSkeleton === null) return null;
  const beats = pySum(resolveSkeleton(rhythmicSkeleton));
  return Number.isInteger(beats) && beats > 0 ? [beats, 4] : null;
}

/**
 * The beats of one pass of `chords`: what a renderer loops. A string chart without a
 * signature of its own takes `timeSignature`, else the skeleton's measure length (a waltz
 * skeleton makes 3-beat bars), else 4/4; a Score, an iReal URL and `[chord, beats]` pairs
 * keep what they have unless a `timeSignature` is given.
 *
 * @example
 * chordBeats("| C | G | Am | F |"); // 16
 * chordBeats("| C | G | Am | F |", { timeSignature: "3/4" }); // 12
 * chordBeats("| C | G | Am | F |", { rhythmicSkeleton: "waltz_whole" }); // 12
 */
export function chordBeats(chords: ChordBeatsInput, opts: ChordBeatsOptions = {}): number {
  if (typeof chords === "string" && !isIreal(chords) && UNSUPPORTED_TEXT.test(chords)) {
    throw new ValueError("chordBeats reads pipe charts, not ChordPro or chord:beats text; write it as a pipe chart");
  }
  const signature = barSignature(chords, opts.timeSignature, opts.rhythmicSkeleton); // checks a given signature, pairs included
  if (isBeatPairs(chords)) {
    const pairs = chords as [string, number | boolean][];
    for (const [sym, beats] of pairs) {
      if (typeof beats === "boolean" || beats < 0) throw new ValueError(`a chord lasts 0 beats or more, not ${String(beats)} ('${sym}')`);
    }
    return pySum(pairs.map(([, beats]) => Number(beats))); // beats as given, never regrouped into bars
  }
  const bars = signature;
  let score = ensureScore(typeof chords === "string" ? pyStrip(chords) : chords, bars ? { timeSignature: bars } : {});
  if ((isScoreLike(chords) || isIreal(chords)) && signature !== null) score = { ...score, timeSignature: signature };
  const sequence: ChordSpec[] = scoreToChordSequence(score);
  return pySum(sequence.map(([, beats]) => beats));
}
