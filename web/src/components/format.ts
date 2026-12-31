// Display-only clean-up of titles. The stored title is never changed.

const sentence = (s: string) => (s ? s[0].toUpperCase() + s.slice(1) : s);

const shortDate = (iso: string) => {
  const d = new Date(`${iso}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
};

/**
 * Some sources use file names or IDs as titles, for example
 * "1919990001-escalate-onboard-activation-urgent.json". Show those as words.
 */
export function prettyTitle(title: string, source: string): string {
  let t = title.trim().replace(/\.json$/i, "");
  if (!t) return "Untitled";
  if (/^\d{6,}$/.test(t)) return source === "slack" ? `Thread ${t}` : t;
  if (/\s/.test(t) || !/[-_]/.test(t)) return t;

  t = t.replace(/^\d{6,}[-_]/, "");
  const dated = /^(\d{4}-\d{2}-\d{2})[-_](.+)$/.exec(t);
  const words = sentence((dated ? dated[2] : t).replace(/[-_]+/g, " ").trim());
  return dated ? `${words} (${shortDate(dated[1])})` : words;
}

/** "acceptance_criteria" becomes "Acceptance criteria". */
export const fieldLabel = (key: string) => sentence(key.replace(/_+/g, " ").trim());

/** A rough reading time, at about 1,000 characters a minute. */
export function readingTime(chars: number): string {
  const minutes = Math.max(1, Math.round(chars / 1000));
  return `${minutes} min read`;
}
