import { useEffect, useState } from "react";
import { api, type DocumentDetail } from "../api";
import DocumentContent from "./DocumentContent";
import SourceBadge from "./SourceBadge";
import { prettyTitle, readingTime } from "./format";
import { Card, Skeleton, formatCount } from "./ui";

/** Shows one document's full text. `doc` only needs its ID, title and source. */
export default function DocumentPanel({
  userId,
  doc: summary,
  onClose,
}: {
  userId: string;
  doc: { doc_id: string; title: string; source_type: string };
  onClose: () => void;
}) {
  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let current = true;
    api
      .getDocument(userId, summary.doc_id)
      .then((d) => current && setDoc(d))
      .catch((e: Error) => current && setError(e.message));
    return () => {
      current = false;
    };
  }, [userId, summary.doc_id]);

  return (
    <Card className="flex max-h-[calc(100vh-7rem)] flex-col overflow-hidden shadow-raised">
      <div className="flex items-start gap-3 border-b border-zinc-100 px-5 py-4">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-zinc-500">
            <SourceBadge source={summary.source_type} />
            {doc && (
              <>
                <span className="tabular-nums">{formatCount(doc.content.length)} characters</span>
                <span aria-hidden="true">·</span>
                <span>{readingTime(doc.content.length)}</span>
              </>
            )}
          </div>
          <h3 className="mt-2 text-base font-semibold leading-snug tracking-tight text-zinc-900">
            {prettyTitle(summary.title, summary.source_type)}
          </h3>
        </div>
        <button
          onClick={onClose}
          aria-label="Close document"
          className="-mr-1.5 -mt-1 rounded-md p-1.5 text-zinc-400 transition hover:bg-zinc-100 hover:text-zinc-900"
        >
          <svg viewBox="0 0 16 16" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round">
            <path d="M3.5 3.5l9 9M12.5 3.5l-9 9" />
          </svg>
        </button>
      </div>

      <div className="scroll-quiet min-h-0 flex-1 overflow-y-auto px-5 py-4">
        {error && <p className="text-sm text-red-700">Could not load the document: {error}</p>}
        {!doc && !error && <Skeleton lines={5} />}
        {doc && <DocumentContent content={doc.content} source={doc.source_type} />}
      </div>

      <div className="border-t border-zinc-100 px-5 py-2.5 text-xs text-zinc-400">
        Shown as indexed, with personal data removed · ID {summary.doc_id}
      </div>
    </Card>
  );
}
