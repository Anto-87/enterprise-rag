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

export const sourceLabel = (source: string) => labels[source] ?? source;

export default function SourceBadge({ source }: { source: string }) {
  return (
    <span className="shrink-0 rounded-full bg-zinc-100 px-2 py-0.5 text-xs font-medium text-zinc-600">
      {sourceLabel(source)}
    </span>
  );
}
