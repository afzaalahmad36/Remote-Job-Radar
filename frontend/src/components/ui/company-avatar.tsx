// A soft square with the company's first letter. The colour is picked from the name, so the same
// company always gets the same one. Decoration only: the company name is written next to it.

const TONES = [
  "bg-indigo-100 text-indigo-700",
  "bg-sky-100 text-sky-700",
  "bg-teal-100 text-teal-700",
  "bg-violet-100 text-violet-700",
  "bg-rose-100 text-rose-700",
  "bg-orange-100 text-orange-700",
  "bg-lime-100 text-lime-800",
] as const;

function toneFor(name: string): string {
  let sum = 0;
  for (const char of name) sum += char.codePointAt(0) ?? 0;
  return TONES[sum % TONES.length]!;
}

export function CompanyAvatar({ name, size = "md" }: { name: string | null; size?: "md" | "lg" }) {
  const letter = name?.trim().charAt(0).toUpperCase() || "?";
  const box = size === "lg" ? "size-14 rounded-2xl text-xl" : "size-12 rounded-xl text-lg";
  const tone = name ? toneFor(name) : "bg-sand text-muted";
  return (
    <span
      aria-hidden="true"
      className={`grid shrink-0 place-items-center font-bold ${box} ${tone}`}
    >
      {letter}
    </span>
  );
}
