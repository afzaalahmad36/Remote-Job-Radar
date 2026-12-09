// The match score as a ring that fills up to the number. The arc is drawn with SVG attributes, not
// a `style`, so the strict security policy has nothing to block. The colour only repeats what the
// number says.

const RADIUS = 20;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

/** Green from 70, amber from 40, grey below. The text shades pass AA on white. */
export function scoreTone(score: number): { arc: string; text: string } {
  if (score >= 70) return { arc: "stroke-emerald-500", text: "text-emerald-700" };
  if (score >= 40) return { arc: "stroke-amber-400", text: "text-amber-700" };
  return { arc: "stroke-stone-300", text: "text-stone-600" };
}

export function ScoreRing({ score, label = "match score" }: { score: number; label?: string }) {
  const tone = scoreTone(score);
  const filled = (Math.min(100, Math.max(0, score)) / 100) * CIRCUMFERENCE;
  return (
    <p className="flex shrink-0 flex-col items-center">
      <span className="relative grid size-14 place-items-center">
        <svg viewBox="0 0 48 48" aria-hidden="true" className="absolute inset-0 size-14 -rotate-90">
          <circle
            cx="24"
            cy="24"
            r={RADIUS}
            fill="none"
            strokeWidth="4"
            className="stroke-stone-100"
          />
          <circle
            cx="24"
            cy="24"
            r={RADIUS}
            fill="none"
            strokeWidth="4"
            strokeLinecap="round"
            strokeDasharray={`${filled} ${CIRCUMFERENCE}`}
            className={tone.arc}
          />
        </svg>
        <span className={`text-base font-bold tabular-nums ${tone.text}`}>{score}</span>
      </span>
      <span className="mt-0.5 text-xs text-muted">{label}</span>
    </p>
  );
}
