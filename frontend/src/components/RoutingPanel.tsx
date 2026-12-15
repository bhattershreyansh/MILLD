import { useEffect, useState } from "react";
import { listEmployees, listRoutingRules, updateRoutingRule } from "../api/client";
import type { Employee, RoutingRule } from "../types";

interface RoutingPanelProps {
  authHeader: string;
  refreshKey: number;
  onUnauthorized: () => void;
}

const CATEGORY_LABELS: Record<string, string> = {
  quality: "Product Quality",
  torn_packet: "Torn / Damaged Packet",
  late_delivery: "Late Delivery",
  other: "Other Grievance",
};

export function RoutingPanel({
  authHeader,
  refreshKey,
  onUnauthorized,
}: RoutingPanelProps) {
  const [rules, setRules] = useState<RoutingRule[]>([]);
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [savingCat, setSavingCat] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    try {
      const [r, emps] = await Promise.all([
        listRoutingRules(authHeader),
        listEmployees(authHeader),
      ]);
      setRules(r);
      setEmployees(emps);
      setError(null);
    } catch (err: unknown) {
      if (err && typeof err === "object" && "status" in err && err.status === 401) {
        onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to load routing rules.");
    }
  };

  useEffect(() => {
    void load();
  }, [authHeader, refreshKey]);

  const handleChangeOwner = async (category: string, employeeId: number) => {
    setSavingCat(category);
    setError(null);
    try {
      const updated = await updateRoutingRule(authHeader, category, employeeId);
      setRules((prev) =>
        prev.map((r) => (r.category === category ? updated : r))
      );
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to update routing rule.");
    } finally {
      setSavingCat(null);
    }
  };

  const activeEmployees = employees.filter((e) => e.is_active);

  return (
    <section className="rounded-xl border border-[#E6DDD0] bg-white p-5 shadow-sm">
      <h2 className="text-base font-semibold text-[#2C221E]">Complaint Routing</h2>
      <p className="mt-1 text-xs text-[#7A6A62]">
        Deterministic owner assigned per complaint category.
      </p>

      {error && (
        <div
          role="alert"
          className="mt-3 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700"
        >
          {error}
        </div>
      )}

      <div className="mt-4 divide-y divide-[#F1EAE0]">
        {rules.map((rule) => (
          <div
            key={rule.category}
            className="flex flex-wrap items-center justify-between gap-3 py-2.5"
          >
            <div>
              <p className="text-sm font-medium text-[#2C221E]">
                {CATEGORY_LABELS[rule.category] || rule.category}
              </p>
              <p className="text-[11px] text-[#7A6A62]">{rule.category}</p>
            </div>
            <div className="flex items-center gap-2">
              <label htmlFor={`route-${rule.category}`} className="sr-only">
                Owner for {rule.category}
              </label>
              <select
                id={`route-${rule.category}`}
                value={rule.employee_id}
                disabled={savingCat === rule.category}
                onChange={(e) =>
                  void handleChangeOwner(rule.category, Number(e.target.value))
                }
                className="rounded-lg border border-[#D8CBB8] bg-[#FAF7F2] px-3 py-1.5 text-xs text-[#2C221E] focus:border-[#C98A2C] focus:outline-none disabled:opacity-50"
              >
                {activeEmployees.map((emp) => (
                  <option key={emp.id} value={emp.id}>
                    {emp.name} ({emp.department})
                  </option>
                ))}
              </select>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
