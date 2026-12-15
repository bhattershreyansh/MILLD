import { useId, useState } from "react";
import { ApiError, getScrapedPages } from "../api/client";
import type { KnowledgePage } from "../types";

interface ScrapedPagesProps {
  authHeader: string;
  onUnauthorized: () => void;
}

export function ScrapedPages({ authHeader, onUnauthorized }: ScrapedPagesProps) {
  const [pages, setPages] = useState<KnowledgePage[] | null>(null);
  const [selected, setSelected] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const selectId = useId();
  const page = pages?.[selected];

  const togglePreview = async () => {
    if (pages) {
      setPages(null);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const latest = await getScrapedPages(authHeader);
      setSelected(0);
      setPages(latest);
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 401) {
        onUnauthorized();
      } else {
        setError(err instanceof Error ? err.message : "Unable to load scraped pages.");
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="mt-4 border-t border-[#E6DDD0] pt-4">
      <button
        type="button"
        aria-expanded={pages !== null}
        disabled={loading}
        onClick={() => void togglePreview()}
        className="rounded-lg border border-[#D8CBB8] bg-[#FAF7F2] px-3.5 py-2 text-xs font-medium text-[#2C221E] hover:bg-[#F3ECE1] disabled:opacity-50"
      >
        {loading ? "Loading pages…" : pages ? "Hide scraped pages" : "View scraped pages"}
      </button>
      {error && <p role="alert" className="mt-2 text-sm text-red-700">{error}</p>}
      {pages && page && (
        <div className="mt-4 min-w-0 space-y-3">
          <label htmlFor={selectId} className="block text-sm font-medium text-[#2C221E]">
            Page from the last successful sync ({pages.length} total)
          </label>
          <select
            id={selectId}
            value={selected}
            onChange={(e) => setSelected(Number(e.target.value))}
            className="block w-full rounded-lg border border-[#D8CBB8] bg-white px-3 py-2 text-sm"
          >
            {pages.map((item, index) => (
              <option key={item.url} value={index}>{item.title}</option>
            ))}
          </select>
          <article className="rounded-lg border border-[#E6DDD0] bg-[#FAF7F2] p-4">
            <h3 className="text-base font-semibold text-[#2C221E]">{page.title}</h3>
            <p className="mt-1 text-xs text-[#6B5B53] [overflow-wrap:anywhere]">{page.url}</p>
            <div
              tabIndex={0}
              aria-label="Extracted page text"
              className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap text-sm leading-relaxed text-[#2C221E] [overflow-wrap:anywhere]"
            >
              {page.text}
            </div>
          </article>
        </div>
      )}
    </div>
  );
}
