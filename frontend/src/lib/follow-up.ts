// Follow-up dates. A date has no time of day, so it is kept as the API's "YYYY-MM-DD" text (which
// also sorts and compares correctly) and "today" is the day on the user's own calendar.

/** Today plus some days, as "YYYY-MM-DD" in the user's time zone. */
export function dayFromToday(days = 0, now = new Date()): string {
  const day = new Date(now.getFullYear(), now.getMonth(), now.getDate() + days); // rolls over
  const two = (n: number) => String(n).padStart(2, "0");
  return `${day.getFullYear()}-${two(day.getMonth() + 1)}-${two(day.getDate())}`;
}

/** "6 Jan", with the year when it is not this one. */
export function dayText(day: string, today = dayFromToday()): string {
  const date = new Date(`${day}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: day.slice(0, 4) === today.slice(0, 4) ? undefined : "numeric",
    timeZone: "UTC", // the date was built in UTC, so it is written in UTC
  });
}

export const isDue = (day: string | null, today = dayFromToday()): boolean =>
  day !== null && day <= today;
