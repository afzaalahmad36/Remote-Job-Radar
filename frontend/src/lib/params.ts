// Reading values from a page address, which anyone can type anything into.

export type SearchParams = Record<string, string | string[] | undefined>;

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const MAX_PAGE = 5_000; // the API refuses an offset above 100,000

/** A whole number within the range, or null. */
export function whole(value: unknown, low: number, high: number): number | null {
  if (typeof value !== "string" || !/^\d{1,6}$/.test(value)) return null;
  const number = Number(value);
  return number >= low && number <= high ? number : null;
}

export const pageNumber = (value: unknown): number => whole(value, 1, MAX_PAGE) ?? 1;

export function uuid(value: unknown): string | undefined {
  return typeof value === "string" && UUID.test(value) ? value : undefined;
}
