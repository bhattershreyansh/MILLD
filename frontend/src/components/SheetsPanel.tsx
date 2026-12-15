import { useEffect, useState } from "react";
import { getGoogleSheetsStatus } from "../api/client";
import type { GoogleSheetsStatus } from "../types";

interface SheetsPanelProps {
  authHeader: string;
  onUnauthorized: () => void;
}

export function SheetsPanel({ authHeader, onUnauthorized }: SheetsPanelProps) {
  const [status, setStatus] = useState<GoogleSheetsStatus | null>(null);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const check = async () => {
    setChecking(true);
    setError(null);
    try {
      const data = await getGoogleSheetsStatus(authHeader);
      setStatus(data);
    } catch (err: unknown) {
      if (err && typeof err === "object" && "status" in err && err.status === 401) {
        onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to check Google Sheets status.");
    } finally {
      setChecking(false);
    }
  };

  useEffect(() => {
    void check();
  }, [authHeader]);

  return (
    <section className="rounded-xl border border-[#E6DDD0] bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-base font-semibold text-[#2C221E]">Google Sheets</h2>
        {status && (
          <span
            className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
              status.connected
                ? "bg-emerald-50 text-emerald-700"
                : status.state === "unconfigured"
                  ? "bg-stone-100 text-stone-700"
                  : "bg-red-50 text-red-700"
            }`}
          >
            {status.state}
          </span>
        )}
      </div>

      {status && (
        <div className="mt-3 space-y-1 text-xs text-[#6B5B53]">
          <p>
            Worksheet:{" "}
            <span className="font-medium text-[#2C221E]">
              {status.worksheet_name || "Complaints"}
            </span>
          </p>
          {status.spreadsheet_url && (
            <p>
              Spreadsheet:{" "}
              <a
                href={status.spreadsheet_url}
                target="_blank"
                rel="noopener noreferrer"
                className="text-[#A56A14] underline hover:text-[#7E4F0B]"
              >
                Open Google Sheet
              </a>
            </p>
          )}
        </div>
      )}

      {(error || status?.error) && (
        <div
          role="alert"
          className="mt-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800"
        >
          {error || status?.error}
        </div>
      )}

      <div className="mt-4">
        <button
          type="button"
          onClick={() => void check()}
          disabled={checking}
          className="rounded-lg border border-[#D8CBB8] bg-[#FAF7F2] px-3.5 py-2 text-xs font-medium text-[#2C221E] hover:bg-[#F0E7D8] disabled:opacity-50"
        >
          {checking ? "Checking..." : "Check Connection"}
        </button>
      </div>
    </section>
  );
}
