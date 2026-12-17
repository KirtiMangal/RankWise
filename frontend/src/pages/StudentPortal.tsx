import { useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import { Bell, Briefcase, CheckSquare, Download, FileText, Plus, Search, Sparkles, Trash2, Upload } from "lucide-react";
import { apiRequest, ApiError, newIdempotencyKey, resolveBackendUrl } from "../api/client";
import { CheckStatusBadge, EligibilityBadge, ErrorAlert, StageBadge } from "../components/UiBadges";
import type {
  ApplicationItem,
  Institution,
  NotificationItem,
  Opportunity,
  StudentProfile,
  User,
} from "../types";

interface StudentPortalProps {
  user: User;
  institution: Institution;
}

function daysUntil(isoDate: string): string {
  const diffMs = new Date(isoDate).getTime() - Date.now();
  const days = Math.ceil(diffMs / 86_400_000);
  if (days < 0) return "Deadline passed";
  if (days === 0) return "Closes today";
  if (days === 1) return "1 day left";
  return `${days} days left`;
}

export function StudentPortal({ user, institution }: StudentPortalProps) {
  const [tab, setTab] = useState<"opportunities" | "applications" | "profile" | "notifications">("opportunities");
  const [opportunities, setOpportunities] = useState<Opportunity[]>([]);
  const [oppSearch, setOppSearch] = useState("");
  const [eligFilter, setEligFilter] = useState<"all" | "eligible" | "needs_review" | "ineligible">("all");

  const [applications, setApplications] = useState<ApplicationItem[]>([]);
  const [selectedApp, setSelectedApp] = useState<ApplicationItem | null>(null);
  const [profile, setProfile] = useState<StudentProfile | null>(null);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);

  const [applyTarget, setApplyTarget] = useState<Opportunity | null>(null);
  const [acknowledged, setAcknowledged] = useState(false);

  const [skillsInput, setSkillsInput] = useState("");
  const [projName, setProjName] = useState("");
  const [projSummary, setProjSummary] = useState("");
  const [projSkills, setProjSkills] = useState("");

  const [aiSuggestions, setAiSuggestions] = useState<{
    generated: boolean;
    notice: string;
    suggestions: Array<{ field: string; value: unknown; evidence: string; confidence: number }>;
  } | null>(null);

  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  async function loadAll() {
    setError(null);
    try {
      const [oppsRes, appsRes, notifRes] = await Promise.all([
        apiRequest<{ items: Opportunity[] }>("/opportunities"),
        apiRequest<{ items: ApplicationItem[] }>("/applications"),
        apiRequest<{ items: NotificationItem[]; unreadCount: number }>("/notifications"),
      ]);
      setOpportunities(oppsRes.items);
      setApplications(appsRes.items);
      setNotifications(notifRes.items);
      setUnreadCount(notifRes.unreadCount);

      if (user.studentId) {
        const prof = await apiRequest<StudentProfile>(`/students/${user.studentId}`);
        setProfile(prof);
        setSkillsInput((prof.skills || []).join(", "));
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Failed to load student workspace.");
    }
  }

  useEffect(() => {
    void loadAll();
  }, [user.id]);

  const filteredOpportunities = opportunities.filter((opp) => {
    if (eligFilter !== "all" && opp.myEligibility?.status !== eligFilter) {
      return false;
    }
    const q = oppSearch.trim().toLowerCase();
    if (!q) return true;
    return (
      opp.companyName.toLowerCase().includes(q) ||
      opp.title.toLowerCase().includes(q) ||
      opp.locations.some((loc) => loc.toLowerCase().includes(q)) ||
      (opp.criteria.requiredSkills || []).some((sk) => sk.toLowerCase().includes(q))
    );
  });

  async function handleApply() {
    if (!applyTarget) return;
    setError(null);
    setStatusMsg(null);
    try {
      await apiRequest(`/opportunities/${applyTarget.id}/applications`, {
        method: "POST",
        headers: { "Idempotency-Key": newIdempotencyKey() },
        body: JSON.stringify({
          acknowledgementVersion: institution.policyConfig.acknowledgement_version,
          resumeId: profile?.activeResumeId || undefined,
        }),
      });
      setStatusMsg(`Application submitted for ${applyTarget.companyName} — ${applyTarget.title}.`);
      setApplyTarget(null);
      setAcknowledged(false);
      await loadAll();
      setTab("applications");
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Application submission failed.");
    }
  }

  async function openAppTimeline(appId: string) {
    setError(null);
    try {
      const detail = await apiRequest<ApplicationItem>(`/applications/${appId}`);
      setSelectedApp(detail);
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Failed to load timeline.");
    }
  }

  async function handleWithdraw(appId: string) {
    setError(null);
    try {
      const updated = await apiRequest<ApplicationItem>(`/applications/${appId}/withdraw`, {
        method: "POST",
        body: JSON.stringify({ reason: "Withdrawn by student" }),
      });
      setSelectedApp(updated);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Cannot withdraw application.");
    }
  }

  async function handleSaveSkills() {
    if (!profile) return;
    setError(null);
    setStatusMsg(null);
    const parsedSkills = skillsInput
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    try {
      const updated = await apiRequest<StudentProfile>(`/students/${profile.id}`, {
        method: "PATCH",
        body: JSON.stringify({ skills: parsedSkills, expectedVersion: profile.version }),
      });
      setProfile(updated);
      setStatusMsg("Profile skills saved.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Could not save profile.");
    }
  }

  async function handleAddProject(e: FormEvent) {
    e.preventDefault();
    if (!profile || !projName.trim()) return;
    setError(null);
    setStatusMsg(null);
    const nextProjects = [
      ...(profile.projects || []),
      {
        name: projName.trim(),
        summary: projSummary.trim(),
        skills: projSkills.split(",").map((s) => s.trim()).filter(Boolean),
      },
    ];
    try {
      const updated = await apiRequest<StudentProfile>(`/students/${profile.id}`, {
        method: "PATCH",
        body: JSON.stringify({ projects: nextProjects, expectedVersion: profile.version }),
      });
      setProfile(updated);
      setProjName("");
      setProjSummary("");
      setProjSkills("");
      setStatusMsg("Project added to profile.");
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Could not add project.");
    }
  }

  async function handleRemoveProject(index: number) {
    if (!profile) return;
    setError(null);
    const nextProjects = (profile.projects || []).filter((_, i) => i !== index);
    try {
      const updated = await apiRequest<StudentProfile>(`/students/${profile.id}`, {
        method: "PATCH",
        body: JSON.stringify({ projects: nextProjects, expectedVersion: profile.version }),
      });
      setProfile(updated);
      setStatusMsg("Project removed.");
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Could not remove project.");
    }
  }

  async function handleResumeUpload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file || !profile) return;
    setError(null);
    setStatusMsg(null);
    try {
      const form = new FormData();
      form.append("file", file);
      const uploaded = await apiRequest<{ resumeId: string }>(`/students/${profile.id}/resume-upload`, {
        method: "POST",
        body: form,
      });
      await apiRequest(`/students/${profile.id}/resume-upload/complete`, {
        method: "POST",
        body: JSON.stringify({ resumeId: uploaded.resumeId, initiateParsing: false }),
      });
      setStatusMsg(`Resume '${file.name}' uploaded and activated.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Resume upload failed.");
    }
  }

  async function handleDownloadResume() {
    if (!profile) return;
    setError(null);
    try {
      const res = await apiRequest<{ downloadUrl: string }>(`/students/${profile.id}/resume-download-url`);
      window.open(resolveBackendUrl(res.downloadUrl), "_blank", "noopener,noreferrer");
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Could not fetch resume download link.");
    }
  }

  async function handleAnalyzeResume() {
    if (!profile) return;
    setError(null);
    try {
      const res = await apiRequest<{
        generated: boolean;
        notice: string;
        suggestions: Array<{ field: string; value: unknown; evidence: string; confidence: number }>;
      }>(`/students/${profile.id}/resume-analysis`, { method: "POST" });
      setAiSuggestions(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "AI resume parsing unavailable.");
    }
  }

  async function handleMarkRead(notifId: string) {
    try {
      await apiRequest(`/notifications/${notifId}/read`, { method: "POST" });
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Failed to mark notification read.");
    }
  }

  return (
    <div className="space-y-6">
      <nav aria-label="Student sections" className="flex flex-wrap gap-3 border-b border-slate-200 pb-3.5">
        {[
          { id: "opportunities", label: "Open Opportunities", icon: Briefcase },
          { id: "applications", label: `My Applications (${applications.length})`, icon: CheckSquare },
          { id: "profile", label: "Profile & Resume", icon: FileText },
          { id: "notifications", label: `Notifications (${unreadCount} unread)`, icon: Bell },
        ].map((item) => {
          const Icon = item.icon;
          const active = tab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setTab(item.id as typeof tab)}
              className={`inline-flex items-center gap-2 rounded-lg px-4 py-2.5 text-base font-medium ${
                active
                  ? "bg-blue-700 text-white shadow-sm"
                  : "bg-white text-slate-700 ring-1 ring-slate-200 hover:bg-slate-50"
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

      {tab === "opportunities" && (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4">
            <div className="relative flex-1 min-w-[240px]">
              <Search className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-slate-400" aria-hidden="true" />
              <input
                type="search"
                aria-label="Search opportunities"
                placeholder="Search by company, role, location, or skill..."
                value={oppSearch}
                onChange={(e) => setOppSearch(e.target.value)}
                className="w-full rounded-lg border border-slate-300 py-2 pl-9 pr-3.5 text-base"
              />
            </div>
            <div className="flex items-center gap-2">
              <label htmlFor="elig-filter" className="text-sm font-medium text-slate-700">
                Eligibility:
              </label>
              <select
                id="elig-filter"
                value={eligFilter}
                onChange={(e) => setEligFilter(e.target.value as typeof eligFilter)}
                className="rounded-lg border border-slate-300 px-3 py-2 text-base"
              >
                <option value="all">All ({opportunities.length})</option>
                <option value="eligible">Eligible Only</option>
                <option value="needs_review">Needs Review</option>
                <option value="ineligible">Ineligible</option>
              </select>
            </div>
          </div>

          <div className="grid gap-5">
            {filteredOpportunities.length === 0 ? (
              <div className="rounded-xl border border-slate-200 bg-white p-6 text-base text-slate-600">
                No published opportunities match your current search or filter.
              </div>
            ) : (
              filteredOpportunities.map((opp) => {
                const elig = opp.myEligibility;
                const alreadyApplied = applications.some(
                  (a) => a.opportunityId === opp.id && a.status !== "withdrawn",
                );
                const canApply =
                  !alreadyApplied &&
                  (elig?.status === "eligible" ||
                    (elig?.status === "needs_review" && institution.policyConfig.allow_needs_review_apply));

                return (
                  <article key={opp.id} className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
                    <div className="flex flex-wrap items-start justify-between gap-4">
                      <div>
                        <div className="flex items-center gap-2.5">
                          <span className="text-sm font-semibold uppercase tracking-wide text-blue-700">
                            {opp.companyName}
                          </span>
                          <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700">
                            {daysUntil(opp.applicationDeadline)}
                          </span>
                        </div>
                        <h2 className="mt-1 text-xl font-semibold text-slate-900">{opp.title}</h2>
                        <p className="mt-1.5 text-base text-slate-600">{opp.description}</p>
                        <div className="mt-3 flex flex-wrap gap-4 text-sm text-slate-600">
                          <span>Locations: {opp.locations.join(", ") || "Unspecified"}</span>
                          <span>Deadline: {new Date(opp.applicationDeadline).toLocaleString()}</span>
                          <span>Criteria v{opp.currentCriteriaVersion}</span>
                        </div>
                      </div>
                      <div className="flex flex-col items-end gap-2.5">
                        {elig && <EligibilityBadge status={elig.status} />}
                        {alreadyApplied ? (
                          <span className="rounded-lg bg-slate-100 px-3.5 py-2 text-sm font-semibold text-slate-700">
                            Already Applied
                          </span>
                        ) : (
                          <button
                            type="button"
                            disabled={!canApply}
                            onClick={() => setApplyTarget(opp)}
                            className="rounded-lg bg-blue-700 px-4 py-2 text-base font-semibold text-white hover:bg-blue-800 disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-500"
                          >
                            Apply
                          </button>
                        )}
                      </div>
                    </div>

                    {elig && elig.checks.length > 0 && (
                      <div className="mt-5 rounded-lg border border-slate-100 bg-slate-50 p-4">
                        <div className="text-sm font-semibold text-slate-800">
                          Explainable Eligibility Checks
                        </div>
                        <ul className="mt-2.5 grid gap-2 sm:grid-cols-2">
                          {elig.checks.map((chk) => (
                            <li key={chk.key} className="flex items-start justify-between gap-2 rounded bg-white px-3 py-2 text-sm ring-1 ring-slate-200/70">
                              <div>
                                <span className="font-semibold text-slate-800">{chk.key}: </span>
                                <span className="text-slate-600">{chk.reason}</span>
                              </div>
                              <CheckStatusBadge status={chk.status} />
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </article>
                );
              })
            )}
          </div>
        </div>
      )}

      {applyTarget && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="apply-modal-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
        >
          <div className="w-full max-w-lg rounded-xl bg-white p-6 shadow-xl">
            <h3 id="apply-modal-title" className="text-xl font-semibold text-slate-900">
              Confirm Application — {applyTarget.companyName}
            </h3>
            <p className="mt-2 text-base text-slate-600">
              Submitting records a snapshot of your current profile, active resume, and eligibility criteria v
              {applyTarget.currentCriteriaVersion}.
            </p>
            <label className="mt-4 flex items-start gap-3 text-base text-slate-700">
              <input
                type="checkbox"
                checked={acknowledged}
                onChange={(e) => setAcknowledged(e.target.checked)}
                className="mt-1.5"
              />
              <span>
                I acknowledge the placement terms ({institution.policyConfig.acknowledgement_version}) and confirm my
                profile details are accurate.
              </span>
            </label>
            <div className="mt-6 flex justify-end gap-3">
              <button
                type="button"
                onClick={() => {
                  setApplyTarget(null);
                  setAcknowledged(false);
                }}
                className="rounded-lg border border-slate-300 px-4 py-2 text-base font-medium text-slate-700"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={!acknowledged}
                onClick={() => void handleApply()}
                className="rounded-lg bg-blue-700 px-4 py-2 text-base font-semibold text-white disabled:opacity-50"
              >
                Submit Application
              </button>
            </div>
          </div>
        </div>
      )}

      {tab === "applications" && (
        <div className="grid gap-5 lg:grid-cols-12">
          <div className="rounded-xl border border-slate-200 bg-white lg:col-span-5">
            <div className="border-b border-slate-100 px-5 py-3.5 text-base font-semibold text-slate-900">
              Your Applications
            </div>
            {applications.length === 0 ? (
              <p className="p-5 text-base text-slate-500">You have not applied to any opportunities yet.</p>
            ) : (
              <ul className="divide-y divide-slate-100">
                {applications.map((app) => (
                  <li key={app.id}>
                    <button
                      type="button"
                      onClick={() => void openAppTimeline(app.id)}
                      className={`flex w-full items-center justify-between px-5 py-4 text-left hover:bg-slate-50 ${
                        selectedApp?.id === app.id ? "bg-blue-50/60" : ""
                      }`}
                    >
                      <div>
                        <div className="text-base font-semibold text-slate-900">{app.companyName}</div>
                        <div className="text-sm text-slate-700">{app.opportunityTitle}</div>
                        <div className="mt-0.5 text-sm text-slate-500">
                          Submitted {new Date(app.submittedAt).toLocaleDateString()}
                        </div>
                      </div>
                      <StageBadge status={app.status} />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-6 lg:col-span-7">
            {!selectedApp ? (
              <p className="text-base text-slate-500">Select an application to view its timestamped stage timeline.</p>
            ) : (
              <div className="space-y-5">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h3 className="text-lg font-semibold text-slate-900">
                      {selectedApp.companyName} — {selectedApp.opportunityTitle}
                    </h3>
                    <p className="text-sm text-slate-600">
                      Criteria v{selectedApp.criteriaVersion} · Acknowledgement {selectedApp.acknowledgementVersion}
                    </p>
                  </div>
                  <div className="flex items-center gap-2.5">
                    <StageBadge status={selectedApp.status} />
                    {institution.policyConfig.withdrawal_allowed_statuses.includes(selectedApp.status) && (
                      <button
                        type="button"
                        onClick={() => void handleWithdraw(selectedApp.id)}
                        className="rounded-lg border border-rose-300 px-3 py-1.5 text-sm font-semibold text-rose-700 hover:bg-rose-50"
                      >
                        Withdraw
                      </button>
                    )}
                  </div>
                </div>

                <div>
                  <h4 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
                    Status Timeline
                  </h4>
                  <ol className="mt-3 space-y-3.5 border-l-2 border-blue-200 pl-4">
                    {(selectedApp.timeline || []).map((t) => (
                      <li key={t.id} className="text-base">
                        <div className="font-semibold capitalize text-slate-900">{t.toStatus}</div>
                        {t.reason && <div className="text-sm text-slate-600">{t.reason}</div>}
                        <div className="text-xs text-slate-500">
                          {new Date(t.createdAt).toLocaleString()}
                        </div>
                      </li>
                    ))}
                  </ol>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {tab === "profile" && profile && (
        <div className="space-y-6">
          <div className="grid gap-6 lg:grid-cols-2">
            <section className="rounded-xl border border-slate-200 bg-white p-6">
              <div className="flex items-center justify-between">
                <h2 className="text-lg font-semibold text-slate-900">Authoritative Academic Record</h2>
                <span className="rounded-full bg-slate-100 px-3 py-1 text-sm font-medium text-slate-700">
                  Read-only ({profile.academicSource || "Registrar"})
                </span>
              </div>
              <dl className="mt-4 grid grid-cols-2 gap-4 text-base">
                <div>
                  <dt className="text-sm text-slate-500">Roll Number</dt>
                  <dd className="font-medium text-slate-900">{profile.rollNumber}</dd>
                </div>
                <div>
                  <dt className="text-sm text-slate-500">Department</dt>
                  <dd className="font-medium text-slate-900">{profile.department ?? "Missing"}</dd>
                </div>
                <div>
                  <dt className="text-sm text-slate-500">Graduation Year</dt>
                  <dd className="font-medium text-slate-900">{profile.graduationYear ?? "Missing"}</dd>
                </div>
                <div>
                  <dt className="text-sm text-slate-500">CGPA</dt>
                  <dd className="font-medium text-slate-900">
                    {profile.cgpa !== null && profile.cgpa !== undefined
                      ? `${profile.cgpa} / ${profile.cgpaScale}`
                      : "Missing (Needs Review)"}
                  </dd>
                </div>
                <div>
                  <dt className="text-sm text-slate-500">Active Backlogs</dt>
                  <dd className="font-medium text-slate-900">{profile.backlogCount ?? "Missing"}</dd>
                </div>
                <div>
                  <dt className="text-sm text-slate-500">Profile Completeness</dt>
                  <dd className="font-medium text-blue-700">{profile.completeness?.percent ?? 0}%</dd>
                </div>
              </dl>
              <div className="mt-4 h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
                <div
                  className="h-full rounded-full bg-blue-600 transition-all"
                  style={{ width: `${profile.completeness?.percent ?? 0}%` }}
                />
              </div>
            </section>

            <section className="space-y-5 rounded-xl border border-slate-200 bg-white p-6">
              <h2 className="text-lg font-semibold text-slate-900">Editable Skills &amp; Resume</h2>
              <div>
                <label htmlFor="skills-input" className="block text-sm font-medium text-slate-700">
                  Skills (comma-separated)
                </label>
                <div className="mt-1.5 flex gap-2.5">
                  <input
                    id="skills-input"
                    type="text"
                    value={skillsInput}
                    onChange={(e) => setSkillsInput(e.target.value)}
                    className="flex-1 rounded-lg border border-slate-300 px-3.5 py-2 text-base"
                  />
                  <button
                    type="button"
                    onClick={() => void handleSaveSkills()}
                    className="rounded-lg bg-blue-700 px-4 py-2 text-base font-semibold text-white hover:bg-blue-800"
                  >
                    Save
                  </button>
                </div>
              </div>

              <div className="border-t border-slate-100 pt-4">
                <div className="text-sm font-medium text-slate-700">
                  Resume Upload (PDF, DOCX, TXT · Active ID: {profile.activeResumeId ?? "None"})
                </div>
                <div className="mt-2.5 flex flex-wrap items-center gap-3">
                  <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-slate-300 px-3.5 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50">
                    <Upload className="h-4 w-4" aria-hidden="true" />
                    Upload Resume
                    <input type="file" accept=".pdf,.docx,.txt" onChange={handleResumeUpload} className="sr-only" />
                  </label>
                  {profile.activeResumeId && (
                    <>
                      <button
                        type="button"
                        onClick={() => void handleDownloadResume()}
                        className="inline-flex items-center gap-2 rounded-lg border border-slate-300 px-3.5 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
                      >
                        <Download className="h-4 w-4" aria-hidden="true" />
                        Download Resume
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleAnalyzeResume()}
                        className="inline-flex items-center gap-2 rounded-lg border border-blue-200 bg-blue-50 px-3.5 py-2 text-sm font-semibold text-blue-800 hover:bg-blue-100"
                      >
                        <Sparkles className="h-4 w-4" aria-hidden="true" />
                        AI Parse Suggestions
                      </button>
                    </>
                  )}
                </div>

                {aiSuggestions && (
                  <div className="mt-4 rounded-lg border border-blue-200 bg-blue-50/60 p-4 text-sm">
                    <div className="font-semibold text-blue-900">
                      AI-Generated Suggestions — Review before adding
                    </div>
                    <p className="text-sm text-slate-600">{aiSuggestions.notice}</p>
                    <ul className="mt-2.5 space-y-2">
                      {aiSuggestions.suggestions.map((s, idx) => (
                        <li key={idx} className="flex items-center justify-between rounded bg-white px-3 py-2 ring-1 ring-blue-100">
                          <span>
                            <strong>{s.field}:</strong> {String(s.value)} ({s.evidence})
                          </span>
                          {s.field === "skills" && (
                            <button
                              type="button"
                              onClick={() => {
                                const current = skillsInput
                                  .split(",")
                                  .map((x) => x.trim())
                                  .filter(Boolean);
                                if (!current.includes(String(s.value))) {
                                  setSkillsInput([...current, String(s.value)].join(", "));
                                }
                              }}
                              className="font-semibold text-blue-700 hover:underline"
                            >
                              Add to input
                            </button>
                          )}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            </section>
          </div>

          <section className="rounded-xl border border-slate-200 bg-white p-6">
            <h2 className="text-lg font-semibold text-slate-900">Projects ({(profile.projects || []).length})</h2>
            <div className="mt-4 grid gap-6 lg:grid-cols-12">
              <div className="space-y-3 lg:col-span-7">
                {(profile.projects || []).length === 0 ? (
                  <p className="text-base text-slate-500">No projects added yet. Add one to strengthen your profile.</p>
                ) : (
                  (profile.projects || []).map((proj, idx) => (
                    <div key={idx} className="flex items-start justify-between gap-3 rounded-lg border border-slate-200 p-4">
                      <div>
                        <div className="text-base font-semibold text-slate-900">{proj.name}</div>
                        {proj.summary && <p className="mt-1 text-sm text-slate-600">{proj.summary}</p>}
                        {proj.skills.length > 0 && (
                          <div className="mt-2 flex flex-wrap gap-1.5">
                            {proj.skills.map((sk) => (
                              <span key={sk} className="rounded bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
                                {sk}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                      <button
                        type="button"
                        aria-label={`Remove project ${proj.name}`}
                        onClick={() => void handleRemoveProject(idx)}
                        className="rounded p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-700"
                      >
                        <Trash2 className="h-4 w-4" aria-hidden="true" />
                      </button>
                    </div>
                  ))
                )}
              </div>

              <form onSubmit={handleAddProject} className="space-y-3 rounded-lg border border-slate-200 bg-slate-50 p-4 lg:col-span-5">
                <div className="text-base font-semibold text-slate-900">Add Project</div>
                <input
                  required
                  placeholder="Project title"
                  value={projName}
                  onChange={(e) => setProjName(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-base"
                />
                <textarea
                  rows={2}
                  placeholder="Brief summary of impact / architecture"
                  value={projSummary}
                  onChange={(e) => setProjSummary(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-base"
                />
                <input
                  placeholder="Skills used (comma-separated)"
                  value={projSkills}
                  onChange={(e) => setProjSkills(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-base"
                />
                <button
                  type="submit"
                  className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-blue-700 px-4 py-2 text-base font-semibold text-white hover:bg-blue-800"
                >
                  <Plus className="h-4 w-4" aria-hidden="true" />
                  Add Project
                </button>
              </form>
            </div>
          </section>
        </div>
      )}

      {tab === "notifications" && (
        <div className="rounded-xl border border-slate-200 bg-white">
          <div className="border-b border-slate-100 px-5 py-3.5 text-base font-semibold text-slate-900">
            In-App Notifications
          </div>
          {notifications.length === 0 ? (
            <p className="p-5 text-base text-slate-500">No notifications yet.</p>
          ) : (
            <ul className="divide-y divide-slate-100">
              {notifications.map((n) => (
                <li key={n.id} className={`flex items-start justify-between gap-4 px-5 py-4 ${n.readAt ? "bg-white" : "bg-blue-50/40"}`}>
                  <div>
                    <div className="text-base font-semibold text-slate-900">{n.title}</div>
                    <div className="text-sm text-slate-700">{n.body}</div>
                    <div className="mt-1 text-xs text-slate-500">
                      {new Date(n.createdAt).toLocaleString()}
                    </div>
                  </div>
                  {!n.readAt && (
                    <button
                      type="button"
                      onClick={() => void handleMarkRead(n.id)}
                      className="shrink-0 rounded border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
                    >
                      Mark read
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
