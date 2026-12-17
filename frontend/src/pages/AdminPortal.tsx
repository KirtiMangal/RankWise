import { useEffect, useState, type FormEvent } from "react";
import { ScrollText, Settings, UserPlus } from "lucide-react";
import { apiRequest, ApiError } from "../api/client";
import { ErrorAlert } from "../components/UiBadges";
import type { AuditEventItem, Institution, Role, User } from "../types";

interface AdminPortalProps {
  institution: Institution;
  onPolicyUpdated: () => Promise<void>;
}

export function AdminPortal({ institution, onPolicyUpdated }: AdminPortalProps) {
  const [tab, setTab] = useState<"users" | "policy" | "audit">("users");
  const [users, setUsers] = useState<User[]>([]);
  const [audits, setAudits] = useState<AuditEventItem[]>([]);
  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [role, setRole] = useState<Role>("recruiter");
  const [password, setPassword] = useState("RankWise#2026");
  const [allowNeedsReview, setAllowNeedsReview] = useState(institution.policyConfig.allow_needs_review_apply);
  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  async function loadAll() {
    setError(null);
    try {
      const [uRes, aRes] = await Promise.all([
        apiRequest<{ items: User[] }>("/users"),
        apiRequest<{ items: AuditEventItem[] }>("/audit-events"),
      ]);
      setUsers(uRes.items);
      setAudits(aRes.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Failed to load admin records.");
    }
  }

  useEffect(() => {
    void loadAll();
  }, []);

  async function handleCreateUser(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setStatusMsg(null);
    try {
      await apiRequest("/users", {
        method: "POST",
        body: JSON.stringify({ email, displayName, role, password }),
      });
      setEmail("");
      setDisplayName("");
      setStatusMsg("User created and audited.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Failed to create user.");
    }
  }

  async function toggleUserStatus(u: User) {
    setError(null);
    try {
      await apiRequest(`/users/${u.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status: u.status === "active" ? "deactivated" : "active" }),
      });
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Failed to update user.");
    }
  }

  async function handleSavePolicy() {
    setError(null);
    setStatusMsg(null);
    try {
      await apiRequest("/institution/policy", {
        method: "PATCH",
        body: JSON.stringify({ allow_needs_review_apply: allowNeedsReview }),
      });
      setStatusMsg("Institution policy updated.");
      await onPolicyUpdated();
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Failed to save policy.");
    }
  }

  return (
    <div className="space-y-6">
      <nav aria-label="Administrator sections" className="flex gap-3 border-b border-slate-200 pb-3.5">
        {[
          { id: "users", label: "Users & Roles", icon: UserPlus },
          { id: "policy", label: "Institution Policy", icon: Settings },
          { id: "audit", label: "Audit Log", icon: ScrollText },
        ].map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setTab(item.id as typeof tab)}
              className={`inline-flex items-center gap-2 rounded-lg px-4 py-2.5 text-base font-medium ${
                tab === item.id ? "bg-blue-700 text-white" : "bg-white text-slate-700 ring-1 ring-slate-200"
              }`}
            >
              <Icon className="h-4 w-4" aria-hidden="true" />
              {item.label}
            </button>
          );
        })}
      </nav>

      <ErrorAlert message={error} onDismiss={() => setError(null)} />
      {statusMsg && (
        <div role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-base text-emerald-900">
          {statusMsg}
        </div>
      )}

      {tab === "users" && (
        <div className="grid gap-6 lg:grid-cols-12">
          <form onSubmit={handleCreateUser} className="space-y-3.5 rounded-xl border border-slate-200 bg-white p-6 lg:col-span-4">
            <h2 className="text-lg font-semibold text-slate-900">Invite / Create User</h2>
            <input
              required
              type="email"
              placeholder="Email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3.5 py-2 text-base"
            />
            <input
              required
              placeholder="Display Name"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3.5 py-2 text-base"
            />
            <select
              aria-label="Role"
              value={role}
              onChange={(e) => setRole(e.target.value as Role)}
              className="w-full rounded-lg border border-slate-300 px-3.5 py-2 text-base"
            >
              <option value="student">student</option>
              <option value="placement_officer">placement_officer</option>
              <option value="recruiter">recruiter</option>
              <option value="university_admin">university_admin</option>
            </select>
            <input
              required
              type="password"
              placeholder="Initial Password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3.5 py-2 text-base"
            />
            <button
              type="submit"
              className="w-full rounded-lg bg-blue-700 px-4 py-2.5 text-base font-semibold text-white"
            >
              Create User
            </button>
          </form>

          <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white lg:col-span-8">
            <table className="w-full text-left text-base">
              <thead className="border-b border-slate-200 bg-slate-50 text-sm uppercase text-slate-600">
                <tr>
                  <th className="px-4 py-3">Name</th>
                  <th className="px-4 py-3">Email</th>
                  <th className="px-4 py-3">Role</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {users.map((u) => (
                  <tr key={u.id}>
                    <td className="px-4 py-3 font-medium">{u.displayName}</td>
                    <td className="px-4 py-3 text-slate-600">{u.email}</td>
                    <td className="px-4 py-3 font-mono text-sm">{u.role}</td>
                    <td className="px-4 py-3 text-sm">{u.status}</td>
                    <td className="px-4 py-3">
                      <button
                        type="button"
                        onClick={() => void toggleUserStatus(u)}
                        className="rounded border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
                      >
                        {u.status === "active" ? "Deactivate" : "Activate"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "policy" && (
        <div className="space-y-4 rounded-xl border border-slate-200 bg-white p-6">
          <h2 className="text-lg font-semibold text-slate-900">
            {institution.name} — Governance Policy
          </h2>
          <label className="flex items-center gap-3 text-base text-slate-800">
            <input
              type="checkbox"
              checked={allowNeedsReview}
              onChange={(e) => setAllowNeedsReview(e.target.checked)}
            />
            Allow students with <code>needs_review</code> eligibility status to submit provisional applications
          </label>
          <div className="rounded-lg bg-slate-50 p-4 text-sm text-slate-700">
            <div>Configured Stages: {institution.allowedStages.join(" → ")}</div>
            <div className="mt-1.5">
              Recruiter Visible Fields: {institution.policyConfig.recruiter_visible_fields.join(", ")}
            </div>
            <div className="mt-1.5">
              Confirmed Placement Statuses: {institution.policyConfig.confirmed_placement_statuses.join(", ")}
            </div>
          </div>
          <button
            type="button"
            onClick={() => void handleSavePolicy()}
            className="rounded-lg bg-blue-700 px-4 py-2.5 text-base font-semibold text-white"
          >
            Save Policy
          </button>
        </div>
      )}

      {tab === "audit" && (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 uppercase text-slate-600">
              <tr>
                <th className="px-4 py-3">Timestamp</th>
                <th className="px-4 py-3">Action</th>
                <th className="px-4 py-3">Resource</th>
                <th className="px-4 py-3">Actor</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {audits.map((a) => (
                <tr key={a.id}>
                  <td className="px-4 py-3 text-slate-500">{new Date(a.createdAt).toLocaleString()}</td>
                  <td className="px-4 py-3 font-mono font-semibold text-slate-800">{a.action}</td>
                  <td className="px-4 py-3 text-slate-600">
                    {a.resourceType}:{a.resourceId}
                  </td>
                  <td className="px-4 py-3 font-mono text-slate-500">{a.actorUserId ?? "system"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
