const labels: Record<string, string> = {
  slack: "Slack",
  gmail: "Gmail",
  linear: "Linear",
  confluence: "Confluence",
  google_drive: "Google Drive",
  jira: "Jira",
  hubspot: "HubSpot",
  github: "GitHub",
  fireflies: "Fireflies",
};

// A small dot of colour per source, so a list can be scanned at a glance.
const dots: Record<string, string> = {
  slack: "bg-fuchsia-500",
  gmail: "bg-red-500",
  linear: "bg-indigo-500",
  confluence: "bg-blue-500",
  google_drive: "bg-emerald-500",
  jira: "bg-sky-500",
  hubspot: "bg-orange-500",
  github: "bg-zinc-700",
  fireflies: "bg-violet-500",
};

export const sourceLabel = (source: string) => labels[source] ?? source;

export function SourceDot({ source }: { source: string }) {
  return (
    <span
      aria-hidden="true"
      className={`inline-block h-1.5 w-1.5 shrink-0 rounded-full ${dots[source] ?? "bg-zinc-400"}`}
    />
  );
}

export default function SourceBadge({ source }: { source: string }) {
  return (
    <span className="inline-flex shrink-0 items-center gap-1.5 rounded-full bg-zinc-100 px-2 py-0.5 text-xs font-medium text-zinc-600">
      <SourceDot source={source} />
      {sourceLabel(source)}
    </span>
  );
}
