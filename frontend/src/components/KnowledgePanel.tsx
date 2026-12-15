import { useEffect, useId, useState, type FormEvent } from "react";
import {
  getKnowledgeStatus,
  scanKnowledgeSections,
  syncKnowledgeBase,
} from "../api/client";
import { ScrapedPages } from "./ScrapedPages";
import type { KnowledgeScanResponse, KnowledgeStatus } from "../types";

interface KnowledgePanelProps {
  authHeader: string;
  onUnauthorized: () => void;
}

export function KnowledgePanel({ authHeader, onUnauthorized }: KnowledgePanelProps) {
  const [statusData, setStatusData] = useState<KnowledgeStatus | null>(null);
  const [websiteUrl, setWebsiteUrl] = useState("");
  const [scanResult, setScanResult] = useState<KnowledgeScanResponse | null>(null);
  const [selectedSections, setSelectedSections] = useState<string[]>([]);
  const [scanning, setScanning] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const urlInputId = useId();

  const loadStatus = async () => {
    try {
      const data = await getKnowledgeStatus(authHeader);
      setStatusData(data);
      setWebsiteUrl((prev) => prev || data.website_url);
      setError(null);
    } catch (err: unknown) {
      if (err && typeof err === "object" && "status" in err && err.status === 401) {
        onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to load knowledge status.");
    }
  };

  useEffect(() => {
    void loadStatus();
  }, [authHeader]);

  useEffect(() => {
    if (statusData?.status !== "running") return;
    const timer = window.setInterval(() => {
      void loadStatus();
    }, 2000);
    return () => window.clearInterval(timer);
  }, [statusData?.status, authHeader]);

  const handleScan = async () => {
    setError(null);
    setScanning(true);
    try {
      const res = await scanKnowledgeSections(authHeader, websiteUrl.trim() || undefined);
      setScanResult(res);
      setSelectedSections(res.sections.map((s) => s.section));
    } catch (err: unknown) {
      if (err && typeof err === "object" && "status" in err && err.status === 401) {
        onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : "Section scan failed.");
    } finally {
      setScanning(false);
    }
  };

  const handleSync = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSyncing(true);
    try {
      const payload: { website_url?: string; allowed_sections?: string[] } = {};
      if (websiteUrl.trim()) payload.website_url = websiteUrl.trim();
      if (scanResult && selectedSections.length > 0) {
        payload.allowed_sections = selectedSections;
      }
      const res = await syncKnowledgeBase(authHeader, payload);
      setStatusData(res);
    } catch (err: unknown) {
      if (err && typeof err === "object" && "status" in err && err.status === 401) {
        onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to start sync.");
    } finally {
      setSyncing(false);
    }
  };

  const toggleSection = (sec: string) => {
    setSelectedSections((prev) =>
      prev.includes(sec) ? prev.filter((s) => s !== sec) : [...prev, sec]
    );
  };

  const isRunning = statusData?.status === "running" || syncing;

  return (
    <section className="rounded-xl border border-[#E6DDD0] bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-base font-semibold text-[#2C221E]">Knowledge Base</h2>
        {statusData && (
          <span
            className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
              statusData.status === "ready"
                ? "bg-emerald-50 text-emerald-700"
                : statusData.status === "running"
                  ? "bg-amber-50 text-amber-700"
                  : statusData.status === "failed"
                    ? "bg-red-50 text-red-700"
                    : "bg-stone-100 text-stone-700"
            }`}
          >
            {statusData.status}
          </span>
        )}
      </div>

      {statusData && (
        <div className="mt-3 grid grid-cols-3 gap-3 rounded-lg bg-[#FAF7F2] p-3 text-xs">
          <div>
            <p className="text-[#7A6A62]">Pages</p>
            <p className="font-semibold text-[#2C221E]">{statusData.page_count}</p>
          </div>
          <div>
            <p className="text-[#7A6A62]">Chunks</p>
            <p className="font-semibold text-[#2C221E]">{statusData.chunk_count}</p>
          </div>
          <div>
            <p className="text-[#7A6A62]">Last Synced</p>
            <p className="font-semibold text-[#2C221E]">
              {statusData.last_synced_at
                ? new Date(statusData.last_synced_at).toLocaleString()
                : "Never"}
            </p>
          </div>
        </div>
      )}

      {(error || statusData?.last_error) && (
        <div
          role="alert"
          className="mt-3 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700"
        >
          {error || statusData?.last_error}
        </div>
      )}

      <form onSubmit={handleSync} className="mt-4 space-y-3">
        <div>
          <label
            htmlFor={urlInputId}
            className="block text-xs font-medium text-[#4A3A33]"
          >
            Official MILLD Website URL
          </label>
          <input
            id={urlInputId}
            type="url"
            value={websiteUrl}
            onChange={(e) => {
              setWebsiteUrl(e.target.value);
              setScanResult(null);
              setSelectedSections([]);
            }}
            disabled={scanning || isRunning}
            placeholder="https://milld.com/"
            className="mt-1 w-full rounded-lg border border-[#D8CBB8] px-3 py-2 text-sm focus:border-[#C98A2C] focus:outline-none"
          />
        </div>

        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => void handleScan()}
            disabled={scanning || isRunning}
            className="rounded-lg border border-[#D8CBB8] bg-[#FAF7F2] px-3.5 py-2 text-xs font-medium text-[#2C221E] hover:bg-[#F0E7D8] disabled:opacity-50"
          >
            {scanning ? "Scanning..." : "Scan Sections"}
          </button>
          <button
            type="submit"
            disabled={isRunning || (scanResult !== null && selectedSections.length === 0)}
            className="rounded-lg bg-[#C98A2C] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#B27720] disabled:opacity-50"
          >
            {isRunning ? "Syncing..." : "Sync Knowledge Base"}
          </button>
        </div>

        {scanResult && (
          <div className="rounded-lg border border-[#E6DDD0] bg-[#FAF7F2] p-3">
            <p className="text-xs font-medium text-[#2C221E]">
              Discovered {scanResult.total_pages} pages across {scanResult.sections.length}{" "}
              sections — select sections to index:
            </p>
            <div className="mt-2 max-h-48 space-y-1.5 overflow-y-auto">
              {scanResult.sections.map((sec) => (
                <label
                  key={sec.section}
                  className="flex cursor-pointer items-start gap-2 rounded px-1.5 py-1 text-xs hover:bg-white"
                >
                  <input
                    type="checkbox"
                    checked={selectedSections.includes(sec.section)}
                    onChange={() => toggleSection(sec.section)}
                    className="mt-0.5 accent-[#C98A2C]"
                  />
                  <span>
                    <span className="font-medium text-[#2C221E]">{sec.label}</span>{" "}
                    <span className="text-[#7A6A62]">({sec.count} pages)</span>
                  </span>
                </label>
              ))}
            </div>
          </div>
        )}
      </form>
      <ScrapedPages
        key={statusData?.last_synced_at ?? "no-sync"}
        authHeader={authHeader}
        onUnauthorized={onUnauthorized}
      />
    </section>
  );
}
