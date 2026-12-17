import { useEffect, useState } from "react";
import { GraduationCap, LogOut } from "lucide-react";
import { apiRequest, getAuthToken, setAuthToken } from "./api/client";
import { AdminPortal } from "./pages/AdminPortal";
import { LoginPage } from "./pages/LoginPage";
import { OfficerPortal } from "./pages/OfficerPortal";
import { RecruiterPortal } from "./pages/RecruiterPortal";
import { StudentPortal } from "./pages/StudentPortal";
import type { Institution, User } from "./types";

export function App() {
  const [user, setUser] = useState<User | null>(null);
  const [institution, setInstitution] = useState<Institution | null>(null);
  const [checkingSession, setCheckingSession] = useState(true);

  async function fetchMe() {
    try {
      const data = await apiRequest<{ user: User; institution: Institution }>("/me");
      setUser(data.user);
      setInstitution(data.institution);
    } catch {
      setUser(null);
      setInstitution(null);
      setAuthToken(null);
    } finally {
      setCheckingSession(false);
    }
  }

  useEffect(() => {
    if (getAuthToken()) {
      void fetchMe();
    } else {
      setCheckingSession(false);
    }
  }, []);

  async function handleLogout() {
    try {
      await apiRequest("/auth/logout", { method: "POST" });
    } catch {
      // Ignore logout transport errors
    }
    setAuthToken(null);
    setUser(null);
    setInstitution(null);
  }

  if (checkingSession) {
    return (
      <div className="flex min-h-screen items-center justify-center text-base text-slate-600">
        Loading RankWise session...
      </div>
    );
  }

  if (!user || !institution) {
    return <LoginPage onLoginSuccess={fetchMe} />;
  }

  return (
    <div className="min-h-screen bg-slate-50 text-base text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-4 sm:px-6 lg:px-8">
          <div className="flex items-center gap-3">
            <GraduationCap className="h-8 w-8 text-blue-700" aria-hidden="true" />
            <div>
              <div className="text-xl font-bold text-slate-900">RankWise</div>
              <div className="text-sm text-slate-600">{institution.name}</div>
            </div>
          </div>

          <div className="flex items-center gap-4">
            <div className="text-right">
              <div className="text-base font-semibold text-slate-900">{user.displayName}</div>
              <div className="text-sm capitalize text-slate-600">{user.role.replace("_", " ")}</div>
            </div>
            <button
              type="button"
              onClick={() => void handleLogout()}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-300 px-3.5 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
            >
              <LogOut className="h-4 w-4" aria-hidden="true" />
              Sign out
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
        {user.role === "student" && <StudentPortal user={user} institution={institution} />}
        {user.role === "placement_officer" && <OfficerPortal institution={institution} />}
        {user.role === "recruiter" && <RecruiterPortal institution={institution} />}
        {user.role === "university_admin" && (
          <AdminPortal institution={institution} onPolicyUpdated={fetchMe} />
        )}
      </main>
    </div>
  );
}

export default App;
