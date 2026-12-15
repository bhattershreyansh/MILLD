import { useId, useState, type FormEvent } from "react";
import { buildBasicAuthHeader, getKnowledgeStatus } from "../api/client";
import { EmployeePanel } from "../components/EmployeePanel";
import { KnowledgePanel } from "../components/KnowledgePanel";
import { RoutingPanel } from "../components/RoutingPanel";
import { SheetsPanel } from "../components/SheetsPanel";

interface AdminPageProps {
  onNavigate: (path: string) => void;
}

const STORAGE_KEY = "milld_admin_auth";

export function AdminPage({ onNavigate }: AdminPageProps) {
  const [authHeader, setAuthHeader] = useState<string | null>(() =>
    sessionStorage.getItem(STORAGE_KEY)
  );
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);
  const [signingIn, setSigningIn] = useState(false);
  const [routingRefreshKey, setRoutingRefreshKey] = useState(0);

  const userId = useId();
  const passId = useId();

  const handleSignIn = async (e: FormEvent) => {
    e.preventDefault();
    setAuthError(null);
    setSigningIn(true);
    const header = buildBasicAuthHeader(username.trim(), password);
    try {
      await getKnowledgeStatus(header);
      sessionStorage.setItem(STORAGE_KEY, header);
      setAuthHeader(header);
      setPassword("");
    } catch (err) {
      setAuthError(
        err instanceof Error ? err.message : "Invalid admin credentials."
      );
    } finally {
      setSigningIn(false);
    }
  };

  const handleSignOut = () => {
    sessionStorage.removeItem(STORAGE_KEY);
    setAuthHeader(null);
  };

  const handleUnauthorized = () => {
    sessionStorage.removeItem(STORAGE_KEY);
    setAuthHeader(null);
    setAuthError("Session expired or invalid credentials. Please sign in again.");
  };

  return (
    <main className="min-h-dvh w-full">
      <header className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-b border-[#E6DDD0] bg-[#FBF7ED] px-3 pb-2 sm:px-6 sm:pb-0">
        <div className="flex min-w-0 items-center gap-2 sm:gap-4">
          <img
            src="/milld-logo.png"
            width={260}
            height={124}
            alt="MILLD High Protein Atta"
            className="h-auto w-24 shrink-0 sm:w-32"
          />
          <h1 className="text-sm font-semibold leading-tight text-[#2C221E] sm:text-lg">
            Admin Dashboard
          </h1>
        </div>
        <div className="flex shrink-0 items-center gap-1 sm:gap-2">
          <a
            href="/"
            onClick={(e) => {
              e.preventDefault();
              onNavigate("/");
            }}
            className="rounded-lg border border-[#D8CBB8] bg-white px-3 py-1.5 text-xs font-medium text-[#2C221E] hover:bg-[#F3ECE1]"
          >
            Back to Chat
          </a>
          {authHeader && (
            <button
              type="button"
              onClick={handleSignOut}
              className="rounded-lg border border-transparent px-2.5 py-1.5 text-xs font-medium text-[#7A6A62] hover:bg-[#EDE5D9] hover:text-[#2C221E]"
            >
              Sign Out
            </button>
          )}
        </div>
      </header>

      {!authHeader ? (
        <form
          onSubmit={handleSignIn}
          className="mx-auto mt-12 w-[calc(100%-2rem)] max-w-sm space-y-4 rounded-2xl border border-[#E6DDD0] bg-white p-6 shadow-sm"
        >
          <div>
            <h2 className="text-base font-semibold text-[#2C221E]">Admin Sign In</h2>
            <p className="mt-1 text-xs text-[#7A6A62]">
              Enter your configured admin username and password.
            </p>
          </div>

          {authError && (
            <div
              role="alert"
              className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700"
            >
              {authError}
            </div>
          )}

          <div>
            <label htmlFor={userId} className="block text-xs font-medium text-[#4A3A33]">
              Username
            </label>
            <input
              id={userId}
              type="text"
              required
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="mt-1 w-full rounded-lg border border-[#D8CBB8] px-3 py-2 text-sm focus:border-[#C98A2C] focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor={passId} className="block text-xs font-medium text-[#4A3A33]">
              Password
            </label>
            <input
              id={passId}
              type="password"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1 w-full rounded-lg border border-[#D8CBB8] px-3 py-2 text-sm focus:border-[#C98A2C] focus:outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={signingIn}
            className="w-full rounded-lg bg-[#C98A2C] px-4 py-2 text-sm font-medium text-white hover:bg-[#B27720] disabled:opacity-50"
          >
            {signingIn ? "Signing in..." : "Sign In"}
          </button>
        </form>
      ) : (
        <div className="grid w-full gap-4 px-3 py-4 md:grid-cols-2 sm:gap-6 sm:px-6 sm:py-6">
          <KnowledgePanel
            authHeader={authHeader}
            onUnauthorized={handleUnauthorized}
          />
          <SheetsPanel
            authHeader={authHeader}
            onUnauthorized={handleUnauthorized}
          />
          <div className="md:col-span-2">
            <RoutingPanel
              authHeader={authHeader}
              refreshKey={routingRefreshKey}
              onUnauthorized={handleUnauthorized}
            />
          </div>
          <div className="md:col-span-2">
            <EmployeePanel
              authHeader={authHeader}
              onEmployeesChanged={() => setRoutingRefreshKey((k) => k + 1)}
              onUnauthorized={handleUnauthorized}
            />
          </div>
        </div>
      )}
    </main>
  );
}
