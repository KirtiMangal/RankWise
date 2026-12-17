import { useState, type FormEvent } from "react";
import { GraduationCap, ShieldCheck } from "lucide-react";
import { apiRequest, ApiError, setAuthToken } from "../api/client";
import { ErrorAlert } from "../components/UiBadges";
import type { User } from "../types";

interface LoginPageProps {
  onLoginSuccess: () => Promise<void>;
}

const DEMO_ACCOUNTS = [
  { label: "Student (Aarav)", email: "aarav@northbridge.edu", role: "Eligible / Screening demo" },
  { label: "Student (Kabir — Needs Review)", email: "kabir@northbridge.edu", role: "Missing CGPA demo" },
  { label: "Placement Officer", email: "placement@northbridge.edu", role: "Roster, Criteria & Reports" },
  { label: "Recruiter (Northstar Labs)", email: "recruiter@northstar.io", role: "Scoped Candidate Review" },
  { label: "University Admin", email: "admin@northbridge.edu", role: "Users, Policy & Audit Log" },
];

export function LoginPage({ onLoginSuccess }: LoginPageProps) {
  const [email, setEmail] = useState("aarav@northbridge.edu");
  const [password, setPassword] = useState("RankWise#2026");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const data = await apiRequest<{ accessToken: string; user: User }>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      setAuthToken(data.accessToken);
      await onLoginSuccess();
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Unable to sign in.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex min-h-screen flex-col justify-center bg-slate-50 px-4 py-12 sm:px-6 lg:px-8">
      <div className="mx-auto w-full max-w-lg">
        <div className="flex items-center justify-center gap-3 text-blue-700">
          <GraduationCap className="h-10 w-10" aria-hidden="true" />
          <span className="text-3xl font-bold tracking-tight text-slate-900">RankWise</span>
        </div>
        <p className="mt-2 text-center text-base text-slate-600">
          Transparent university placement &amp; explainable eligibility management
        </p>

        <div className="mt-8 rounded-xl border border-slate-200 bg-white p-7 shadow-sm">
          <form onSubmit={handleSubmit} className="space-y-5">
            <ErrorAlert message={error} onDismiss={() => setError(null)} />

            <div>
              <label htmlFor="email" className="block text-base font-medium text-slate-700">
                University Email
              </label>
              <input
                id="email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="mt-1.5 block w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-base shadow-sm focus:border-blue-600"
              />
            </div>

            <div>
              <label htmlFor="password" className="block text-base font-medium text-slate-700">
                Password
              </label>
              <input
                id="password"
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="mt-1.5 block w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-base shadow-sm focus:border-blue-600"
              />
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full rounded-lg bg-blue-700 px-4 py-3 text-base font-semibold text-white shadow-sm hover:bg-blue-800 disabled:opacity-50"
            >
              {loading ? "Signing in..." : "Sign in"}
            </button>
          </form>

          <div className="mt-7 border-t border-slate-100 pt-5">
            <div className="flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-600">
              <ShieldCheck className="h-4 w-4 text-slate-500" aria-hidden="true" />
              Pilot Demo Accounts (Password: RankWise#2026)
            </div>
            <div className="mt-3 grid gap-2.5">
              {DEMO_ACCOUNTS.map((acct) => (
                <button
                  key={acct.email}
                  type="button"
                  onClick={() => {
                    setEmail(acct.email);
                    setPassword("RankWise#2026");
                  }}
                  className="flex items-center justify-between rounded-lg border border-slate-200 px-3.5 py-2.5 text-left text-sm hover:bg-slate-50"
                >
                  <span className="font-semibold text-slate-800">{acct.label}</span>
                  <span className="text-slate-600">{acct.role}</span>
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
