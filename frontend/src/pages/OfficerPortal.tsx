import { useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import { BarChart3, Briefcase, ClipboardList, Download, Megaphone, Upload, UserCheck, Users } from "lucide-react";
import { apiRequest, ApiError, resolveBackendUrl } from "../api/client";
import { EligibilityBadge, ErrorAlert } from "../components/UiBadges";
import { ReviewQueuePanel } from "./ReviewQueuePanel";
import type { ImportJob, Institution, Opportunity, PlacementAnalytics, StudentProfile, User } from "../types";

interface OfficerPortalProps {
  institution: Institution;
}

export function OfficerPortal({ institution }: OfficerPortalProps) {
  const [tab, setTab] = useState<"opportunities" | "review" | "roster" | "analytics">("opportunities");
  const [opportunities, setOpportunities] = useState<Opportunity[]>([]);
  const [recruiters, setRecruiters] = useState<User[]>([]);
  const [assignSelections, setAssignSelections] = useState<Record<string, string>>({});
  const [students, setStudents] = useState<StudentProfile[]>([]);
  const [importResult, setImportResult] = useState<ImportJob | null>(null);
  const [analytics, setAnalytics] = useState<PlacementAnalytics | null>(null);
  const [deptFilter, setDeptFilter] = useState("");
  const [previewResult, setPreviewResult] = useState<{
    opportunityId: string;
    totalEvaluated: number;
    counts: Record<string, number>;
    samples: Array<{ studentId: string; displayName: string; department?: string; eligibility: { status: "eligible" | "ineligible" | "needs_review" } }>;
  } | null>(null);

  const [companyName, setCompanyName] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [minCgpa, setMinCgpa] = useState("7.0");
  const [branches, setBranches] = useState("Computer Science, Information Technology");
  const [gradYears, setGradYears] = useState("2027");
  const [maxBacklogs, setMaxBacklogs] = useState("0");
  const [reqSkills, setReqSkills] = useState("Python, SQL");

  const [annOppId, setAnnOppId] = useState("");
  const [annTitle, setAnnTitle] = useState("");
  const [annBody, setAnnBody] = useState("");
  const [annPreviewCount, setAnnPreviewCount] = useState<number | null>(null);

  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  async function loadData() {
    setError(null);
    try {
      const [oppRes, stuRes, recRes, repRes] = await Promise.all([
        apiRequest<{ items: Opportunity[] }>("/opportunities"),
        apiRequest<{ items: StudentProfile[] }>("/students"),
        apiRequest<{ items: User[] }>("/users?role=recruiter"),
        apiRequest<PlacementAnalytics>(
          `/analytics/placements${deptFilter ? `?department=${encodeURIComponent(deptFilter)}` : ""}`,
        ),
      ]);
      setOpportunities(oppRes.items);
      setStudents(stuRes.items);
      setRecruiters(recRes.items);
      setAnalytics(repRes);
      if (!annOppId && oppRes.items.length > 0) {
        setAnnOppId(oppRes.items[0].id);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Failed to load officer data.");
    }
  }

  useEffect(() => {
    void loadData();
  }, [deptFilter]);

  async function handleCreateOpportunity(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setStatusMsg(null);
    const deadline = new Date(Date.now() + 14 * 86400_000).toISOString();
    try {
      const created = await apiRequest<Opportunity>("/opportunities", {
        method: "POST",
        body: JSON.stringify({
          companyName,
          title,
          description: description || "Campus recruitment opportunity.",
          locations: ["Campus / Hybrid"],
          applicationDeadline: deadline,
          criteria: {
            minimumCgpa: minCgpa ? { value: Number(minCgpa), scale: institution.cgpaScale } : null,
            allowedBranches: branches.split(",").map((b) => b.trim()).filter(Boolean),
            graduationYears: gradYears.split(",").map((y) => Number(y.trim())).filter(Boolean),
            maximumBacklogs: maxBacklogs !== "" ? Number(maxBacklogs) : null,
            requiredSkills: reqSkills.split(",").map((s) => s.trim()).filter(Boolean),
          },
        }),
      });
      setStatusMsg(`Draft opportunity '${created.companyName} — ${created.title}' created.`);
      setCompanyName("");
      setTitle("");
      setDescription("");
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Failed to create opportunity.");
    }
  }

  async function handleAssignRecruiter(oppId: string) {
    const recId = assignSelections[oppId];
    if (!recId) return;
    setError(null);
    setStatusMsg(null);
    try {
      await apiRequest(`/opportunities/${oppId}/recruiters`, {
        method: "POST",
        body: JSON.stringify({ recruiterUserId: recId }),
      });
      const rec = recruiters.find((r) => r.id === recId);
      setStatusMsg(`Assigned ${rec?.displayName ?? recId} to opportunity.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Could not assign recruiter.");
    }
  }

  async function handlePreview(opp: Opportunity) {
    setError(null);
    try {
      const res = await apiRequest<typeof previewResult>(`/opportunities/${opp.id}/eligibility-preview`, {
        method: "POST",
        body: JSON.stringify({ criteria: opp.criteria }),
      });
      setPreviewResult(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Preview failed.");
    }
  }

  async function handlePublish(oppId: string) {
    setError(null);
    try {
      await apiRequest(`/opportunities/${oppId}/publish`, { method: "POST" });
      setStatusMsg("Opportunity published and eligible students notified.");
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Publish failed.");
    }
  }

  async function handleClose(oppId: string) {
    setError(null);
    try {
      await apiRequest(`/opportunities/${oppId}/close`, { method: "POST" });
      setStatusMsg("Opportunity closed.");
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Close failed.");
    }
  }

  function handleDownloadSampleCsv() {
    const sample =
      "roll_number,email,display_name,department,graduation_year,cgpa,cgpa_scale,backlog_count\n" +
      "NB2027CS101,ananya@northbridge.edu,Ananya Verma,Computer Science,2027,8.7,10.0,0\n" +
      "NB2027IT025,vikram@northbridge.edu,Vikram Joshi,Information Technology,2027,7.9,10.0,0\n";
    const blob = new Blob([sample], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "rankwise_sample_roster.csv";
    link.click();
    URL.revokeObjectURL(url);
  }

  async function handleCsvImport(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setError(null);
    setStatusMsg(null);
    try {
      const form = new FormData();
      form.append("file", file);
      const job = await apiRequest<ImportJob>("/students/imports", {
        method: "POST",
        body: form,
      });
      setImportResult(job);
      setStatusMsg(
        `Roster import finished: ${job.createdCount} created, ${job.updatedCount} updated, ${job.failedCount} failed.`,
      );
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "CSV import failed.");
    }
  }

  async function handleAnnouncement(previewOnly: boolean) {
    if (!annOppId) return;
    setError(null);
    try {
      const res = await apiRequest<{ recipientCount: number; previewOnly: boolean }>(
        `/opportunities/${annOppId}/announcements`,
        {
          method: "POST",
          body: JSON.stringify({
            title: annTitle || "Placement Update",
            body: annBody || "Please check the latest schedule update.",
            audience: "all_eligible",
            previewOnly,
          }),
        },
      );
      if (previewOnly) {
        setAnnPreviewCount(res.recipientCount);
      } else {
        setAnnPreviewCount(null);
        setAnnTitle("");
        setAnnBody("");
        setStatusMsg(`Announcement sent to ${res.recipientCount} recipient(s).`);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Announcement failed.");
    }
  }

  async function handleExport(exportType: "applications_roster" | "placements_summary") {
    setError(null);
    try {
      const job = await apiRequest<{ downloadUrl: string }>("/exports", {
        method: "POST",
        body: JSON.stringify({ exportType, department: deptFilter || undefined }),
      });
      window.open(resolveBackendUrl(job.downloadUrl), "_blank", "noopener,noreferrer");
      setStatusMsg("Audited CSV export generated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Export failed.");
    }
  }

  const maxStageCount = analytics ? Math.max(1, ...Object.values(analytics.byStage)) : 1;

  return (
    <div className="space-y-6">
      <nav aria-label="Placement officer sections" className="flex flex-wrap gap-3 border-b border-slate-200 pb-3.5">
        {[
          { id: "opportunities", label: "Opportunities & Criteria", icon: Briefcase },
          { id: "review", label: "Applications & Stages", icon: ClipboardList },
          { id: "roster", label: `Students & CSV Import (${students.length})`, icon: Users },
          { id: "analytics", label: "Analytics & Exports", icon: BarChart3 },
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
        <div className="grid gap-6 lg:grid-cols-12">
          <form onSubmit={handleCreateOpportunity} className="space-y-3.5 rounded-xl border border-slate-200 bg-white p-6 lg:col-span-5">
            <h2 className="text-lg font-semibold text-slate-900">Create Opportunity &amp; Criteria</h2>
            <input
              required
              placeholder="Company name"
              value={companyName}
              onChange={(e) => setCompanyName(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3.5 py-2 text-base"
            />
            <input
              required
              placeholder="Role title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3.5 py-2 text-base"
            />
            <textarea
              rows={2}
              placeholder="Role description"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3.5 py-2 text-base"
            />
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-sm text-slate-600">Min CGPA (/{institution.cgpaScale})</label>
                <input
                  type="number"
                  step="0.1"
                  value={minCgpa}
                  onChange={(e) => setMinCgpa(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-base"
                />
              </div>
              <div>
                <label className="text-sm text-slate-600">Max Backlogs</label>
                <input
                  type="number"
                  value={maxBacklogs}
                  onChange={(e) => setMaxBacklogs(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-base"
                />
              </div>
            </div>
            <div>
              <label className="text-sm text-slate-600">Allowed Branches (comma-separated)</label>
              <input
                value={branches}
                onChange={(e) => setBranches(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-base"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-sm text-slate-600">Graduation Years</label>
                <input
                  value={gradYears}
                  onChange={(e) => setGradYears(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-base"
                />
              </div>
              <div>
                <label className="text-sm text-slate-600">Required Skills</label>
                <input
                  value={reqSkills}
                  onChange={(e) => setReqSkills(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-base"
                />
              </div>
            </div>
            <button
              type="submit"
              className="w-full rounded-lg bg-blue-700 px-4 py-2.5 text-base font-semibold text-white hover:bg-blue-800"
            >
              Save Draft Opportunity
            </button>
          </form>

          <div className="space-y-4 lg:col-span-7">
            <div className="space-y-3">
              {opportunities.map((opp) => (
                <div key={opp.id} className="space-y-3 rounded-xl border border-slate-200 bg-white p-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <span className="text-sm font-semibold uppercase text-blue-700">{opp.companyName}</span>
                      <h3 className="text-lg font-semibold text-slate-900">{opp.title}</h3>
                      <p className="text-sm text-slate-600">
                        Status: <strong className="capitalize">{opp.status}</strong> · Criteria v
                        {opp.currentCriteriaVersion}
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={() => void handlePreview(opp)}
                        className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-semibold text-slate-700 hover:bg-slate-50"
                      >
                        Preview Eligibility
                      </button>
                      {opp.status === "draft" && (
                        <button
                          type="button"
                          onClick={() => void handlePublish(opp.id)}
                          className="rounded-lg bg-emerald-700 px-3 py-1.5 text-sm font-semibold text-white hover:bg-emerald-800"
                        >
                          Publish
                        </button>
                      )}
                      {opp.status === "published" && (
                        <button
                          type="button"
                          onClick={() => void handleClose(opp.id)}
                          className="rounded-lg border border-rose-300 px-3 py-1.5 text-sm font-semibold text-rose-700 hover:bg-rose-50"
                        >
                          Close
                        </button>
                      )}
                    </div>
                  </div>

                  {recruiters.length > 0 && (
                    <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
                      <select
                        aria-label={`Assign recruiter to ${opp.title}`}
                        value={assignSelections[opp.id] ?? ""}
                        onChange={(e) =>
                          setAssignSelections((prev) => ({ ...prev, [opp.id]: e.target.value }))
                        }
                        className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                      >
                        <option value="">Select recruiter to assign...</option>
                        {recruiters.map((r) => (
                          <option key={r.id} value={r.id}>
                            {r.displayName} ({r.email})
                          </option>
                        ))}
                      </select>
                      <button
                        type="button"
                        disabled={!assignSelections[opp.id]}
                        onClick={() => void handleAssignRecruiter(opp.id)}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                      >
                        <UserCheck className="h-4 w-4" aria-hidden="true" />
                        Assign Recruiter
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>

            {previewResult && (
              <div className="rounded-xl border border-blue-200 bg-blue-50/50 p-5">
                <h3 className="text-base font-semibold text-slate-900">
                  Eligibility Preview ({previewResult.totalEvaluated} students evaluated)
                </h3>
                <div className="mt-2 flex flex-wrap gap-4 text-sm font-semibold">
                  <span className="text-emerald-800">Eligible: {previewResult.counts.eligible}</span>
                  <span className="text-amber-800">Needs Review: {previewResult.counts.needs_review}</span>
                  <span className="text-rose-800">Ineligible: {previewResult.counts.ineligible}</span>
                </div>
                <ul className="mt-3 space-y-2">
                  {previewResult.samples.slice(0, 8).map((s) => (
                    <li key={s.studentId} className="flex items-center justify-between rounded bg-white px-3.5 py-2 text-sm">
                      <span>
                        {s.displayName} ({s.department ?? "Missing dept"})
                      </span>
                      <EligibilityBadge status={s.eligibility.status} />
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-5">
              <div className="flex items-center gap-2 text-base font-semibold text-slate-900">
                <Megaphone className="h-4 w-4 text-blue-700" aria-hidden="true" />
                Opportunity Announcement (Eligible Audience)
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <select
                  aria-label="Target opportunity"
                  value={annOppId}
                  onChange={(e) => setAnnOppId(e.target.value)}
                  className="rounded-lg border border-slate-300 px-3 py-2 text-base"
                >
                  {opportunities.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.companyName} — {o.title}
                    </option>
                  ))}
                </select>
                <input
                  placeholder="Announcement subject"
                  value={annTitle}
                  onChange={(e) => setAnnTitle(e.target.value)}
                  className="rounded-lg border border-slate-300 px-3 py-2 text-base"
                />
              </div>
              <input
                placeholder="Message body (avoid sensitive student PII)"
                value={annBody}
                onChange={(e) => setAnnBody(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-base"
              />
              <div className="flex items-center gap-3">
                <button
                  type="button"
                  onClick={() => void handleAnnouncement(true)}
                  className="rounded-lg border border-slate-300 px-3.5 py-2 text-sm font-semibold text-slate-700"
                >
                  Preview Recipients
                </button>
                <button
                  type="button"
                  onClick={() => void handleAnnouncement(false)}
                  className="rounded-lg bg-blue-700 px-3.5 py-2 text-sm font-semibold text-white"
                >
                  Send Announcement
                </button>
                {annPreviewCount !== null && (
                  <span className="text-sm font-medium text-slate-600">
                    Estimated recipients: {annPreviewCount}
                  </span>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {tab === "review" && (
        <ReviewQueuePanel opportunities={opportunities} allowedStages={institution.allowedStages} />
      )}

      {tab === "roster" && (
        <div className="space-y-5">
          <div className="rounded-xl border border-slate-200 bg-white p-6">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h2 className="text-lg font-semibold text-slate-900">Import Student Roster (CSV)</h2>
                <p className="text-sm text-slate-600">
                  Required columns: <code>roll_number, email, display_name</code>. Optional:{" "}
                  <code>department, graduation_year, cgpa, cgpa_scale, backlog_count</code>.
                </p>
              </div>
              <div className="flex flex-wrap gap-3">
                <button
                  type="button"
                  onClick={handleDownloadSampleCsv}
                  className="inline-flex items-center gap-2 rounded-lg border border-slate-300 px-4 py-2.5 text-base font-semibold text-slate-700 hover:bg-slate-50"
                >
                  <Download className="h-4 w-4" aria-hidden="true" />
                  Sample CSV
                </button>
                <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg bg-blue-700 px-4 py-2.5 text-base font-semibold text-white hover:bg-blue-800">
                  <Upload className="h-4 w-4" aria-hidden="true" />
                  Upload CSV
                  <input type="file" accept=".csv" onChange={handleCsvImport} className="sr-only" />
                </label>
              </div>
            </div>

            {importResult && (
              <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm">
                <div className="font-semibold text-slate-900">
                  Import Reconciliation — Total: {importResult.totalRows} | Created: {importResult.createdCount} |
                  Updated: {importResult.updatedCount} | Failed: {importResult.failedCount}
                </div>
                {importResult.errors.length > 0 && (
                  <ul className="mt-2 space-y-1 text-rose-700">
                    {importResult.errors.map((err, i) => (
                      <li key={i}>
                        Row {err.row} ({err.rollNumber || "N/A"}): {err.message}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>

          <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
            <table className="w-full text-left text-base">
              <thead className="border-b border-slate-200 bg-slate-50 text-sm uppercase text-slate-600">
                <tr>
                  <th className="px-4 py-3">Roll No</th>
                  <th className="px-4 py-3">Name</th>
                  <th className="px-4 py-3">Department</th>
                  <th className="px-4 py-3">Year</th>
                  <th className="px-4 py-3">CGPA</th>
                  <th className="px-4 py-3">Backlogs</th>
                  <th className="px-4 py-3">Source</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {students.map((s) => (
                  <tr key={s.id}>
                    <td className="px-4 py-3 font-mono text-sm">{s.rollNumber}</td>
                    <td className="px-4 py-3 font-medium text-slate-900">{s.displayName}</td>
                    <td className="px-4 py-3 text-slate-600">{s.department ?? "Missing"}</td>
                    <td className="px-4 py-3 text-slate-600">{s.graduationYear ?? "Missing"}</td>
                    <td className="px-4 py-3 text-slate-600">{s.cgpa ?? "Missing"}</td>
                    <td className="px-4 py-3 text-slate-600">{s.backlogCount ?? "Missing"}</td>
                    <td className="px-4 py-3 text-sm text-slate-500">{s.academicSource}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "analytics" && analytics && (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-200 bg-white p-5">
            <div className="flex items-center gap-3">
              <label htmlFor="dept-analytics" className="text-sm font-medium text-slate-700">
                Department Filter
              </label>
              <input
                id="dept-analytics"
                placeholder="e.g. Computer Science"
                value={deptFilter}
                onChange={(e) => setDeptFilter(e.target.value)}
                className="rounded-lg border border-slate-300 px-3.5 py-2 text-base"
              />
            </div>
            <div className="flex gap-3">
              <button
                type="button"
                onClick={() => void handleExport("applications_roster")}
                className="inline-flex items-center gap-2 rounded-lg border border-slate-300 px-3.5 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
              >
                <Download className="h-4 w-4" aria-hidden="true" />
                Export Applications CSV
              </button>
              <button
                type="button"
                onClick={() => void handleExport("placements_summary")}
                className="inline-flex items-center gap-2 rounded-lg bg-blue-700 px-3.5 py-2 text-sm font-semibold text-white hover:bg-blue-800"
              >
                <Download className="h-4 w-4" aria-hidden="true" />
                Export Placement Summary
              </button>
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-4">
            {[
              { label: "Total Students (Denominator)", value: analytics.counts.totalStudents },
              { label: "Participating Students", value: analytics.counts.participatingStudents },
              { label: "Offers Issued (Offer Stage)", value: analytics.counts.offersIssued },
              { label: "Confirmed Placements", value: `${analytics.counts.confirmedPlacements} (${analytics.counts.placementRatePercent}%)` },
            ].map((card) => (
              <div key={card.label} className="rounded-xl border border-slate-200 bg-white p-5">
                <div className="text-sm font-medium text-slate-500">{card.label}</div>
                <div className="mt-1.5 text-2xl font-bold text-slate-900">{card.value}</div>
              </div>
            ))}
          </div>

          <div className="grid gap-5 lg:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-white p-5">
              <h3 className="text-base font-semibold text-slate-900">Application Stage Breakdown</h3>
              <div className="mt-4 space-y-3">
                {institution.allowedStages.map((stage) => {
                  const count = analytics.byStage[stage] ?? 0;
                  const widthPct = count === 0 ? 0 : Math.max(8, Math.round((count / maxStageCount) * 100));
                  return (
                    <div key={stage} className="space-y-1">
                      <div className="flex justify-between text-sm">
                        <span className="font-medium capitalize text-slate-700">{stage}</span>
                        <span className="font-semibold text-slate-900">{count}</span>
                      </div>
                      <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
                        <div className="h-full rounded-full bg-blue-600" style={{ width: `${widthPct}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white p-5">
              <h3 className="text-base font-semibold text-slate-900">Department Participation &amp; Outcomes</h3>
              <table className="mt-3 w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="py-2 pr-3">Department</th>
                    <th className="py-2 px-3">Students</th>
                    <th className="py-2 px-3">Participating</th>
                    <th className="py-2 pl-3">Confirmed</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {analytics.byDepartment.map((d) => (
                    <tr key={d.department}>
                      <td className="py-2.5 pr-3 font-medium text-slate-900">{d.department}</td>
                      <td className="py-2.5 px-3 text-slate-600">{d.totalStudents}</td>
                      <td className="py-2.5 px-3 text-slate-600">{d.participatingStudents}</td>
                      <td className="py-2.5 pl-3 font-semibold text-emerald-700">{d.confirmedPlacements}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 text-sm text-slate-700">
            <div className="text-base font-semibold text-slate-900">
              Metric Definitions ({analytics.metricDefinitionVersion}) · As of{" "}
              {new Date(analytics.asOf).toLocaleString()}
            </div>
            <ul className="mt-2.5 space-y-1.5">
              {Object.entries(analytics.definitions).map(([k, v]) => (
                <li key={k}>
                  <strong className="text-slate-900">{k}:</strong> {v}
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </div>
  );
}
