import { useEffect, useId, useState, type FormEvent } from "react";
import {
  createEmployee,
  deactivateEmployee,
  listEmployees,
  updateEmployee,
} from "../api/client";
import type { Employee } from "../types";

interface EmployeePanelProps {
  authHeader: string;
  onEmployeesChanged: () => void;
  onUnauthorized: () => void;
}

export function EmployeePanel({
  authHeader,
  onEmployeesChanged,
  onUnauthorized,
}: EmployeePanelProps) {
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [department, setDepartment] = useState("");
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editName, setEditName] = useState("");
  const [editEmail, setEditEmail] = useState("");
  const [editDept, setEditDept] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const nameId = useId();
  const emailId = useId();
  const deptId = useId();

  const load = async () => {
    try {
      const data = await listEmployees(authHeader);
      setEmployees(data);
      setError(null);
    } catch (err: unknown) {
      if (err && typeof err === "object" && "status" in err && err.status === 401) {
        onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to load employees.");
    }
  };

  useEffect(() => {
    void load();
  }, [authHeader]);

  const handleAdd = async (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !department.trim()) return;
    setSaving(true);
    setError(null);
    try {
      await createEmployee(authHeader, {
        name: name.trim(),
        email: email.trim() || null,
        department: department.trim(),
      });
      setName("");
      setEmail("");
      setDepartment("");
      await load();
      onEmployeesChanged();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to add employee.");
    } finally {
      setSaving(false);
    }
  };

  const startEdit = (emp: Employee) => {
    setEditingId(emp.id);
    setEditName(emp.name);
    setEditEmail(emp.email || "");
    setEditDept(emp.department);
    setError(null);
  };

  const handleSaveEdit = async (id: number) => {
    setSaving(true);
    setError(null);
    try {
      await updateEmployee(authHeader, id, {
        name: editName.trim(),
        email: editEmail.trim() || null,
        department: editDept.trim(),
      });
      setEditingId(null);
      await load();
      onEmployeesChanged();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to update employee.");
    } finally {
      setSaving(false);
    }
  };

  const handleToggleActive = async (emp: Employee) => {
    setSaving(true);
    setError(null);
    try {
      if (emp.is_active) {
        await deactivateEmployee(authHeader, emp.id);
      } else {
        await updateEmployee(authHeader, emp.id, { is_active: true });
      }
      await load();
      onEmployeesChanged();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to update employee status.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="rounded-xl border border-[#E6DDD0] bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-base font-semibold text-[#2C221E]">Employees</h2>
        <span className="rounded bg-[#FAF7F2] px-2 py-0.5 text-[11px] text-[#7A6A62]">
          Fictional demo data
        </span>
      </div>

      {error && (
        <div
          role="alert"
          className="mt-3 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700"
        >
          {error}
        </div>
      )}

      <div className="mt-3 overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead>
            <tr className="border-b border-[#E6DDD0] text-[#7A6A62]">
              <th className="py-2 pr-3 font-medium">Name</th>
              <th className="py-2 pr-3 font-medium">Department</th>
              <th className="py-2 pr-3 font-medium">Email</th>
              <th className="py-2 pr-3 font-medium">Status</th>
              <th className="py-2 text-right font-medium">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#F1EAE0]">
            {employees.map((emp) => (
              <tr key={emp.id}>
                <td className="py-2 pr-3">
                  {editingId === emp.id ? (
                    <input
                      type="text"
                      value={editName}
                      onChange={(e) => setEditName(e.target.value)}
                      aria-label="Edit name"
                      className="w-28 rounded border border-[#D8CBB8] px-2 py-1 text-xs"
                    />
                  ) : (
                    <span className="font-medium text-[#2C221E]">{emp.name}</span>
                  )}
                </td>
                <td className="py-2 pr-3">
                  {editingId === emp.id ? (
                    <input
                      type="text"
                      value={editDept}
                      onChange={(e) => setEditDept(e.target.value)}
                      aria-label="Edit department"
                      className="w-28 rounded border border-[#D8CBB8] px-2 py-1 text-xs"
                    />
                  ) : (
                    emp.department
                  )}
                </td>
                <td className="py-2 pr-3 text-[#6B5B53]">
                  {editingId === emp.id ? (
                    <input
                      type="email"
                      value={editEmail}
                      onChange={(e) => setEditEmail(e.target.value)}
                      aria-label="Edit email"
                      className="w-36 rounded border border-[#D8CBB8] px-2 py-1 text-xs"
                    />
                  ) : (
                    emp.email || "—"
                  )}
                </td>
                <td className="py-2 pr-3">
                  <span
                    className={
                      emp.is_active ? "text-emerald-700" : "text-stone-500"
                    }
                  >
                    {emp.is_active ? "Active" : "Inactive"}
                  </span>
                </td>
                <td className="space-x-2 py-2 text-right">
                  {editingId === emp.id ? (
                    <>
                      <button
                        type="button"
                        disabled={saving}
                        onClick={() => void handleSaveEdit(emp.id)}
                        className="font-medium text-[#A56A14] hover:underline"
                      >
                        Save
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingId(null)}
                        className="text-[#7A6A62] hover:underline"
                      >
                        Cancel
                      </button>
                    </>
                  ) : (
                    <>
                      <button
                        type="button"
                        onClick={() => startEdit(emp)}
                        className="font-medium text-[#A56A14] hover:underline"
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        disabled={saving}
                        onClick={() => void handleToggleActive(emp)}
                        className="text-[#6B5B53] hover:underline"
                      >
                        {emp.is_active ? "Deactivate" : "Activate"}
                      </button>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <form onSubmit={handleAdd} className="mt-4 grid gap-2 sm:grid-cols-4">
        <div>
          <label htmlFor={nameId} className="sr-only">
            Name
          </label>
          <input
            id={nameId}
            type="text"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Name"
            className="w-full rounded-lg border border-[#D8CBB8] px-2.5 py-1.5 text-xs focus:border-[#C98A2C] focus:outline-none"
          />
        </div>
        <div>
          <label htmlFor={deptId} className="sr-only">
            Department
          </label>
          <input
            id={deptId}
            type="text"
            required
            value={department}
            onChange={(e) => setDepartment(e.target.value)}
            placeholder="Department"
            className="w-full rounded-lg border border-[#D8CBB8] px-2.5 py-1.5 text-xs focus:border-[#C98A2C] focus:outline-none"
          />
        </div>
        <div>
          <label htmlFor={emailId} className="sr-only">
            Email (optional)
          </label>
          <input
            id={emailId}
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="Email (optional)"
            className="w-full rounded-lg border border-[#D8CBB8] px-2.5 py-1.5 text-xs focus:border-[#C98A2C] focus:outline-none"
          />
        </div>
        <button
          type="submit"
          disabled={saving}
          className="rounded-lg bg-[#2C221E] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#43352F] disabled:opacity-50"
        >
          Add Employee
        </button>
      </form>
    </section>
  );
}
