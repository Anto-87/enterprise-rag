import type { ReactNode } from "react";
import { fieldLabel } from "./format";

/**
 * Lays out a document's plain text for reading. The text arrives in a few
 * loose shapes depending on the source: email threads, chat threads, tickets
 * with "field:" labels, meeting transcripts and markdown pages. Nothing here
 * changes the text; it only decides how each line is shown.
 */
export default function DocumentContent({ content, source }: { content: string; source: string }) {
  const emails = source === "gmail" ? splitEmails(content) : null;
  if (emails) {
    return (
      <div className="space-y-4">
        {emails.map((raw, i) => (
          <Email key={i} raw={raw} />
        ))}
      </div>
    );
  }
  return <Blocks text={content} chat={source === "slack"} />;
}

// ---------------------------------------------------------------- emails

/** An email thread is stored as a quoted list of messages. */
function splitEmails(content: string): string[] | null {
  const text = content.trim();
  if (!/^\[["']/.test(text) || !/["']\]$/.test(text)) return null;
  return text
    .slice(2, -2)
    .split(/["'],\s*["'](?=From:)/)
    .map((m) =>
      m
        .replace(/\\\r?\n/g, "\n")
        .replace(/\\n/g, "\n")
        .replace(/\\+(["'])/g, "$1"),
    );
}

const HEADER = /^(From|To|Cc|Bcc|Date|Subject|Reply-To):\s*(.*)$/i;

/** "Ana Diaz <[EMAIL]>, [EMAIL]" becomes "Ana Diaz and 1 hidden address". */
function cleanAddress(value: string): string {
  const people = value
    .split(",")
    .map((p) => p.replace(/\s*<\[EMAIL\]>/g, "").trim())
    .filter(Boolean);
  const names = people.filter((p) => p !== "[EMAIL]");
  const hidden = people.length - names.length;
  if (hidden > 0) names.push(`${hidden} hidden ${hidden === 1 ? "address" : "addresses"}`);
  return names.length > 1
    ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`
    : (names[0] ?? "");
}

function Email({ raw }: { raw: string }) {
  const lines = raw.split("\n");
  const headers: Record<string, string> = {};
  let i = 0;
  for (; i < lines.length; i++) {
    const match = HEADER.exec(lines[i]);
    if (!match) break;
    headers[match[1].toLowerCase()] = match[2];
  }
  const body = lines.slice(i).join("\n").trim();
  const from = cleanAddress(headers.from ?? "") || "Unknown sender";
  const recipients = cleanAddress([headers.to, headers.cc].filter(Boolean).join(", "));

  return (
    <article className="overflow-hidden rounded-lg border border-zinc-200">
      <header className="border-b border-zinc-200 bg-zinc-50/70 px-4 py-3">
        <div className="flex items-start gap-3">
          <Avatar name={from} />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-baseline justify-between gap-x-3">
              <span className="text-sm font-semibold text-zinc-900">{from}</span>
              {headers.date && (
                <span className="text-xs tabular-nums text-zinc-500">
                  {headers.date.replace(/\s[+-]\d{4}$/, "")}
                </span>
              )}
            </div>
            {recipients && (
              <p className="mt-0.5 truncate text-xs text-zinc-500" title={recipients}>
                To {recipients}
              </p>
            )}
            {headers.subject && (
              <p className="mt-1.5 text-sm font-medium text-zinc-800">{headers.subject}</p>
            )}
          </div>
        </div>
      </header>
      <div className="px-4 py-3.5">
        <Blocks text={body} chat={false} />
      </div>
    </article>
  );
}

// ---------------------------------------------------------------- blocks

type Turn = { time?: string; speaker: string; text: string };

type Block =
  | { kind: "section"; text: string }
  | { kind: "heading"; level: number; text: string }
  | { kind: "label"; text: string }
  | { kind: "list"; ordered: boolean; items: string[] }
  | { kind: "code"; text: string }
  | { kind: "quote"; text: string }
  | { kind: "turns"; turns: Turn[] }
  | { kind: "fields"; rows: [string, string][] }
  | { kind: "para"; text: string };

const FENCE = /^\s*```/;
const SECTION = /^([a-z][a-z0-9_]*):$/;
const HEADING = /^(#{1,6})\s+(.+?)\s*#*$/;
const BULLET = /^\s*[-*•]\s+(.+)$/;
const NUMBERED = /^\s*\d{1,3}[.)]\s+(.+)$/;
// "[00:18] Priya: ..." or "00:00:12 - Priya Shah: ..."
const TIMED = /^(?:\[(\d{1,2}:\d{2}(?::\d{2})?)\]|(\d{1,2}:\d{2}(?::\d{2})?)\s+[-–—])\s*([^:]{1,40}):\s*(.*)$/;
// A chat name is short: "maya", "support-bot", "tony (Customer)".
const CHAT = /^([A-Za-z][\w.'()@&-]*(?: [\w.'()@&-]+){0,3}):\s+(\S.*)$/;
const LABEL = /^([A-Z][^:]{0,58}):$/;
const FIELD = /^([A-Z][A-Za-z /&-]{1,24}):\s+(\S.{0,90})$/;

function parse(text: string, chat: boolean): Block[] {
  const lines = text.replace(/\r\n?/g, "\n").split("\n");
  const blocks: Block[] = [];
  const turn = (line: string): Turn | null => {
    const timed = TIMED.exec(line);
    if (timed) return { time: timed[1] ?? timed[2], speaker: timed[3].trim(), text: timed[4] };
    const said = chat ? CHAT.exec(line) : null;
    return said ? { speaker: said[1].trim(), text: said[2] } : null;
  };
  const startsBlock = (line: string) =>
    FENCE.test(line) ||
    SECTION.test(line) ||
    HEADING.test(line) ||
    BULLET.test(line) ||
    NUMBERED.test(line) ||
    LABEL.test(line) ||
    line.startsWith(">") ||
    turn(line) !== null;

  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i++;
      continue;
    }

    if (FENCE.test(line)) {
      const code: string[] = [];
      i++;
      while (i < lines.length && !FENCE.test(lines[i])) code.push(lines[i++]);
      i++; // the closing fence
      blocks.push({ kind: "code", text: code.join("\n") });
      continue;
    }

    const section = SECTION.exec(line);
    if (section) {
      blocks.push({ kind: "section", text: fieldLabel(section[1]) });
      i++;
      continue;
    }

    const heading = HEADING.exec(line);
    if (heading) {
      blocks.push({ kind: "heading", level: heading[1].length, text: heading[2] });
      i++;
      continue;
    }

    if (line.startsWith(">")) {
      const quoted: string[] = [];
      while (i < lines.length && lines[i].startsWith(">")) {
        quoted.push(lines[i++].replace(/^>+\s?/, ""));
      }
      const body = quoted.join("\n").trim();
      if (body) blocks.push({ kind: "quote", text: body });
      continue;
    }

    const listPattern = BULLET.test(line) ? BULLET : NUMBERED.test(line) ? NUMBERED : null;
    if (listPattern) {
      const items: string[] = [];
      while (i < lines.length) {
        const item = listPattern.exec(lines[i]);
        if (!item) break;
        items.push(item[1]);
        i++;
      }
      blocks.push({ kind: "list", ordered: listPattern === NUMBERED, items });
      continue;
    }

    if (turn(line)) {
      const turns: Turn[] = [];
      while (i < lines.length) {
        const next = turn(lines[i]);
        if (next) {
          turns.push(next);
          i++;
        } else if (!lines[i].trim() && i + 1 < lines.length && turn(lines[i + 1])) {
          i++; // a blank line between two messages
        } else {
          break;
        }
      }
      blocks.push({ kind: "turns", turns });
      continue;
    }

    const label = LABEL.exec(line);
    if (label) {
      blocks.push({ kind: "label", text: label[1] });
      i++;
      continue;
    }

    if (FIELD.test(line) && i + 1 < lines.length && FIELD.test(lines[i + 1])) {
      const rows: [string, string][] = [];
      while (i < lines.length) {
        const field = FIELD.exec(lines[i]);
        if (!field) break;
        rows.push([field[1], field[2]]);
        i++;
      }
      blocks.push({ kind: "fields", rows });
      continue;
    }

    const para: string[] = [line];
    i++;
    while (i < lines.length && lines[i].trim() && !startsBlock(lines[i])) para.push(lines[i++]);
    blocks.push({ kind: "para", text: para.join("\n") });
  }
  return blocks;
}

function Blocks({ text, chat }: { text: string; chat: boolean }) {
  const blocks = parse(text, chat);
  return (
    <div className="space-y-3 text-sm leading-6 text-zinc-700 [overflow-wrap:anywhere]">
      {blocks.map((block, i) => (
        <BlockView key={i} block={block} first={i === 0} />
      ))}
    </div>
  );
}

function BlockView({ block, first }: { block: Block; first: boolean }) {
  switch (block.kind) {
    case "section":
      return (
        <h4
          className={`text-xs font-semibold uppercase tracking-wider text-zinc-500 ${
            first ? "" : "border-t border-zinc-100 pt-4"
          }`}
        >
          {block.text}
        </h4>
      );
    case "heading":
      return (
        <h4
          className={`font-semibold tracking-tight text-zinc-900 ${
            block.level <= 2 ? "pt-1 text-base" : "text-sm"
          }`}
        >
          <Inline text={block.text} />
        </h4>
      );
    case "label":
      return <p className="pt-0.5 text-sm font-semibold text-zinc-900">{block.text}</p>;
    case "list": {
      const List = block.ordered ? "ol" : "ul";
      return (
        <List
          className={`space-y-1.5 pl-5 marker:text-zinc-400 ${
            block.ordered ? "list-decimal" : "list-disc"
          }`}
        >
          {block.items.map((item, i) => (
            <li key={i} className="pl-1">
              <Inline text={item} />
            </li>
          ))}
        </List>
      );
    }
    case "code":
      return (
        <pre className="scroll-quiet overflow-x-auto rounded-lg bg-zinc-100 px-3.5 py-3 text-[13px] leading-5 tabular-nums text-zinc-800">
          {block.text}
        </pre>
      );
    case "quote":
      return (
        <blockquote className="whitespace-pre-line border-l-2 border-zinc-200 pl-3 text-zinc-500">
          <Inline text={block.text} />
        </blockquote>
      );
    case "fields":
      return (
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 rounded-lg bg-zinc-50 px-3.5 py-2.5">
          {block.rows.map(([key, value], i) => (
            <div key={i} className="contents">
              <dt className="text-zinc-500">{key}</dt>
              <dd className="text-zinc-800">
                <Inline text={value} />
              </dd>
            </div>
          ))}
        </dl>
      );
    case "turns":
      return (
        <ul className="space-y-3">
          {block.turns.map((t, i) => (
            <li key={i} className="flex gap-3">
              <Avatar name={t.speaker} />
              <div className="min-w-0 flex-1">
                <div className="flex items-baseline gap-2">
                  <span className="text-sm font-semibold text-zinc-900">{t.speaker}</span>
                  {t.time && <span className="text-xs tabular-nums text-zinc-400">{t.time}</span>}
                </div>
                <p className="whitespace-pre-line">
                  <Inline text={t.text} />
                </p>
              </div>
            </li>
          ))}
        </ul>
      );
    case "para":
      return (
        <p className="whitespace-pre-line">
          <Inline text={block.text} />
        </p>
      );
  }
}

// ---------------------------------------------------------------- inline

const INLINE = /(\*\*[^*\n]+\*\*|\*[^*\s](?:[^*\n]*[^*\s])?\*|`[^`\n]+`|\[(?:EMAIL|PHONE|SSN|CARD)\]|https?:\/\/[^\s)>\]]+)/g;

const redacted: Record<string, string> = {
  "[EMAIL]": "email hidden",
  "[PHONE]": "phone hidden",
  "[SSN]": "ID number hidden",
  "[CARD]": "card number hidden",
};

function Inline({ text }: { text: string }) {
  const parts = text.split(INLINE);
  return (
    <>
      {parts.map((part, i): ReactNode => {
        if (i % 2 === 0) return part;
        if (part.startsWith("**")) {
          return (
            <strong key={i} className="font-semibold text-zinc-900">
              {part.slice(2, -2)}
            </strong>
          );
        }
        if (part.startsWith("*")) {
          return <em key={i}>{part.slice(1, -1)}</em>;
        }
        if (part.startsWith("`")) {
          return (
            <code key={i} className="rounded bg-zinc-100 px-1 py-0.5 text-[13px] text-zinc-800">
              {part.slice(1, -1)}
            </code>
          );
        }
        if (redacted[part]) {
          return (
            <span
              key={i}
              title="Personal data removed before indexing"
              className="rounded-full bg-zinc-100 px-1.5 py-0.5 text-xs text-zinc-500"
            >
              {redacted[part]}
            </span>
          );
        }
        // Addresses in the dataset are made up, so they are shown but not linked.
        return (
          <span key={i} className="text-zinc-500 underline decoration-zinc-300 underline-offset-2">
            {part}
          </span>
        );
      })}
    </>
  );
}

function Avatar({ name }: { name: string }) {
  const initials = name
    .split(/[\s._-]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase() ?? "")
    .join("");
  return (
    <span
      aria-hidden="true"
      className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-zinc-200 text-[11px] font-semibold text-zinc-600"
    >
      {initials || "?"}
    </span>
  );
}
