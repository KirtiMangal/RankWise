import { useEffect, useState } from "react";
import { MessageSquarePlus, Sparkles } from "lucide-react";
import { apiRequest, ApiError } from "../api/client";
import { EligibilityBadge, ErrorAlert, StageBadge } from "../components/UiBadges";
import type { ApplicationItem, Opportunity } from "../types";

interface ReviewQueuePanelProps {
  opportunities: Opportunity[];
  allowedStages: string[];
}

export function ReviewQueuePanel({ opportunities, allowedStages }: ReviewQueuePanelProps) {
  const [selectedOppId, setSelectedOppId] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [sortBy, setSortBy] = useState<string>("submittedAt");
  const [applications, setApplications] = useState<ApplicationItem[]>([]);
  const [selectedApp, setSelectedApp] = useState<ApplicationItem | null>(null);
  const [toStatus, setToStatus] = useState<string>("screening");
  const [reason, setReason] = useState<string>("");
  const [noteBody, setNoteBody] = useState<string>("");
  const [matchSummary, setMatchSummary] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function loadApplications() {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({ sortBy });
      if (selectedOppId) params.set("opportunityId", selectedOppId);
      if (statusFilter) params.set("status", statusFilter);
      const data = await apiRequest<{ items: ApplicationItem[] }>(`/applications?${params.toString()}`);
      setApplications(data.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Failed to load applications.");
    } finally {
      setLoading(false);
    }
  }

  async function openDetail(appId: string) {
    setError(null);
    setMatchSummary(null);
    try {
      const detail = await apiRequest<ApplicationItem>(`/applications/${appId}`);
      setSelectedApp(detail);
      const nextStage = allowedStages.find((s) => s !== detail.status && s !== "withdrawn") ?? "screening";
      setToStatus(nextStage);
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Failed to load application details.");
    }
  }

  useEffect(() => {
    void loadApplications();
  }, [selectedOppId, statusFilter, sortBy]);

  async function handleTransition() {
    if (!selectedApp) return;
    setError(null);
    try {
      const updated = await apiRequest<ApplicationItem>(`/applications/${selectedApp.id}/transitions`, {
        method: "POST",
        body: JSON.stringify({
          toStatus,
          reason: reason.trim() || undefined,
          expectedVersion: selectedApp.version,
        }),
      });
      setSelectedApp(updated);
      setReason("");
      await loadApplications();
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Transition failed.");
    }
  }

  async function handleAddNote() {
    if (!selectedApp || !noteBody.trim()) return;
    setError(null);
    try {
      await apiRequest(`/applications/${selectedApp.id}/notes`, {
        method: "POST",
        body: JSON.stringify({ body: noteBody.trim(), visibility: "review_team" }),
      });
      setNoteBody("");
      await openDetail(selectedApp.id);
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Could not save note.");
    }
  }

  async function handleMatchSummary() {
    if (!selectedApp) return;
    setError(null);
    try {
      const res = await apiRequest<Record<string, unknown>>(
        `/opportunities/${selectedApp.opportunityId}/match-summary`,
        {
          method: "POST",
          body: JSON.stringify({ applicationId: selectedApp.id }),
        },
      );
      setMatchSummary(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.detail : "Match summary unavailable.");
    }
  }

  return (
    <div className="space-y-5">
      <ErrorAlert message={error} onDismiss={() => setError(null)} />

      <div className="flex flex-wrap items-end gap-4 rounded-xl border border-slate-200 bg-white p-5">
        <div>
          <label htmlFor="opp-filter" className="block text-sm font-medium text-slate-700">
            Opportunity
          </label>
          <select
            id="opp-filter"
            value={selectedOppId}
            onChange={(e) => setSelectedOppId(e.target.value)}
            className="mt-1.5 rounded-lg border border-slate-300 px-3.5 py-2 text-base"
          >
            <option value="">All accessible opportunities</option>
            {opportunities.map((o) => (
              <option key={o.id} value={o.id}>
                {o.companyName} — {o.title}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="stage-filter" className="block text-sm font-medium text-slate-700">
            Stage
          </label>
          <select
            id="stage-filter"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="mt-1.5 rounded-lg border border-slate-300 px-3.5 py-2 text-base"
          >
            <option value="">All stages</option>
            {allowedStages.map((st) => (
              <option key={st} value={st}>
                {st}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="sort-by" className="block text-sm font-medium text-slate-700">
            Sort (Advisory Signals Disclosed)
          </label>
          <select
            id="sort-by"
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value)}
            className="mt-1.5 rounded-lg border border-slate-300 px-3.5 py-2 text-base"
          >
            <option value="submittedAt">Newest Submitted</option>
            <option value="cgpa">CGPA (Descending)</option>
            <option value="skillMatchCount">Required Skill Overlap</option>
          </select>
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-12">
        <div className="rounded-xl border border-slate-200 bg-white lg:col-span-6">
          <div className="border-b border-slate-100 px-5 py-3.5 text-base font-semibold text-slate-900">
            Applicants ({applications.length})
          </div>
          {loading ? (
            <p className="p-5 text-base text-slate-500">Loading applicants...</p>
          ) : applications.length === 0 ? (
            <p className="p-5 text-base text-slate-500">No applications match the selected filters.</p>
          ) : (
            <ul className="divide-y divide-slate-100">
              {applications.map((app) => (
                <li key={app.id}>
                  <button
                    type="button"
                    onClick={() => void openDetail(app.id)}
                    className={`flex w-full items-center justify-between px-5 py-4 text-left hover:bg-slate-50 ${
                      selectedApp?.id === app.id ? "bg-blue-50/60" : ""
                    }`}
                  >
                    <div>
                      <div className="text-base font-semibold text-slate-900">
                        {app.studentDisplayName || app.studentId}
                      </div>
                      <div className="mt-0.5 text-sm text-slate-700">
                        {app.companyName} — {app.opportunityTitle}
                      </div>
                      {app.rankingSignals && (
                        <div className="mt-1 text-sm text-slate-500">
                          Signals (advisory): CGPA {app.rankingSignals.cgpa ?? "N/A"} · Skill matches{" "}
                          {app.rankingSignals.skillMatchCount} · Projects {app.rankingSignals.projectsCount}
                        </div>
                      )}
                    </div>
                    <StageBadge status={app.status} />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 lg:col-span-6">
          {!selectedApp ? (
            <p className="text-base text-slate-500">
              Select an application to inspect profile snapshot, transition stage, or add private notes.
            </p>
          ) : (
            <div className="space-y-5">
              <div className="flex items-start justify-between gap-3 border-b border-slate-100 pb-4">
                <div>
                  <h3 className="text-lg font-semibold text-slate-900">
                    {selectedApp.studentDisplayName}
                  </h3>
                  <p className="text-sm text-slate-600">
                    {selectedApp.companyName} — {selectedApp.opportunityTitle} (Criteria v{selectedApp.criteriaVersion})
                  </p>
                </div>
                <div className="flex flex-col items-end gap-1.5">
                  <StageBadge status={selectedApp.status} />
                  <EligibilityBadge status={selectedApp.eligibilitySnapshot.status} />
                </div>
              </div>

              {selectedApp.profileSnapshot && (
                <div className="rounded-lg bg-slate-50 p-4 text-sm text-slate-700">
                  <div className="font-semibold text-slate-900">Submitted Snapshot</div>
                  <div className="mt-2 grid grid-cols-2 gap-2">
                    <span>Department: {selectedApp.profileSnapshot.department ?? "N/A"}</span>
                    <span>Grad Year: {selectedApp.profileSnapshot.graduationYear ?? "N/A"}</span>
                    <span>CGPA: {selectedApp.profileSnapshot.cgpa ?? "Missing"}</span>
                    <span>Backlogs: {selectedApp.profileSnapshot.backlogCount ?? "Missing"}</span>
                  </div>
                  <div className="mt-2">
                    Skills: {(selectedApp.profileSnapshot.skills || []).join(", ") || "None listed"}
                  </div>
                </div>
              )}

              <div className="space-y-3 rounded-lg border border-slate-200 p-4">
                <div className="text-sm font-semibold uppercase tracking-wide text-slate-700">
                  Human-Confirmed Stage Transition (v{selectedApp.version})
                </div>
                <div className="flex flex-wrap gap-2.5">
                  <select
                    aria-label="Next application stage"
                    value={toStatus}
                    onChange={(e) => setToStatus(e.target.value)}
                    className="rounded-lg border border-slate-300 px-3 py-2 text-base"
                  >
                    {allowedStages
                      .filter((s) => s !== "withdrawn")
                      .map((st) => (
                        <option key={st} value={st}>
                          {st}
                        </option>
                      ))}
                  </select>
                  <input
                    type="text"
                    placeholder="Reason for transition..."
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-base"
                  />
                  <button
                    type="button"
                    onClick={() => void handleTransition()}
                    className="rounded-lg bg-blue-700 px-4 py-2 text-base font-semibold text-white hover:bg-blue-800"
                  >
                    Update Stage
                  </button>
                </div>
              </div>

              <div className="space-y-2">
                <button
                  type="button"
                  onClick={() => void handleMatchSummary()}
                  className="inline-flex items-center gap-2 rounded-lg border border-slate-300 px-3.5 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
                >
                  <Sparkles className="h-4 w-4 text-blue-700" aria-hidden="true" />
                  Request Advisory AI Match Summary
                </button>
                {matchSummary && (
                  <div className="rounded-lg border border-blue-200 bg-blue-50/70 p-4 text-sm text-slate-800">
                    <div className="font-semibold text-blue-900">
                      AI-Generated Advisory Summary ({String(matchSummary.modelProvider)})
                    </div>
                    <p className="mt-1">{String(matchSummary.advisorySummary)}</p>
                    <p className="mt-1 text-sm text-slate-600">{String(matchSummary.notice)}</p>
                  </div>
                )}
              </div>

              <div className="space-y-3 border-t border-slate-100 pt-4">
                <div className="text-sm font-semibold text-slate-700">
                  Private Review Notes (Visible to review_team only — hidden from student)
                </div>
                <ul className="space-y-2">
                  {(selectedApp.notes || []).map((n) => (
                    <li key={n.id} className="rounded-md bg-amber-50/70 px-3.5 py-2.5 text-sm text-slate-800 ring-1 ring-amber-200">
                      <div>{n.body}</div>
                      <div className="mt-1 text-xs text-slate-500">
                        {n.visibility} · {new Date(n.createdAt).toLocaleString()}
                      </div>
                    </li>
                  ))}
                </ul>
                <div className="flex gap-2.5">
                  <input
                    type="text"
                    placeholder="Add review team note..."
                    value={noteBody}
                    onChange={(e) => setNoteBody(e.target.value)}
                    className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-base"
                  />
                  <button
                    type="button"
                    onClick={() => void handleAddNote()}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3.5 py-2 text-sm font-semibold text-slate-800 hover:bg-slate-50"
                  >
                    <MessageSquarePlus className="h-4 w-4" aria-hidden="true" />
                    Add Note
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
