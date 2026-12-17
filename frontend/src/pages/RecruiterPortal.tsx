import { useEffect, useState } from "react";
import { BarChart3, ClipboardList } from "lucide-react";
import { apiRequest, ApiError } from "../api/client";
import { ErrorAlert } from "../components/UiBadges";
import { ReviewQueuePanel } from "./ReviewQueuePanel";
import type { Institution, Opportunity } from "../types";

interface RecruiterPortalProps {
  institution: Institution;
}

export function RecruiterPortal({ institution }: RecruiterPortalProps) {
  const [tab, setTab] = useState<"review" | "funnel">("review");
  const [opportunities, setOpportunities] = useState<Opportunity[]>([]);
  const [selectedFunnelOppId, setSelectedFunnelOppId] = useState<string>("");
  const [funnel, setFunnel] = useState<{
    companyName: string;
    title: string;
    counts: Record<string, number>;
    byStage: Record<string, number>;
  } | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    async function load() {
      try {
        const res = await apiRequest<{ items: Opportunity[] }>("/opportunities");
        setOpportunities(res.items);
        if (res.items.length > 0) {
          setSelectedFunnelOppId(res.items[0].id);
        }
      } catch (err) {
        setError(err instanceof ApiError ? err.problem.detail : "Failed to load recruiter opportunities.");
      }
    }
    void load();
  }, []);

  useEffect(() => {
    async function loadFunnel() {
      if (!selectedFunnelOppId) return;
      try {
        const f = await apiRequest<typeof funnel>(`/analytics/opportunities/${selectedFunnelOppId}`);
        setFunnel(f);
      } catch (err) {
        setError(err instanceof ApiError ? err.problem.detail : "Failed to load funnel metrics.");
      }
    }
    void loadFunnel();
  }, [selectedFunnelOppId]);

  const maxStage = funnel ? Math.max(1, ...Object.values(funnel.byStage)) : 1;

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-blue-200 bg-blue-50/70 px-5 py-3.5 text-base text-blue-900">
        Access boundary: You can review only opportunities assigned to your organization ({opportunities.length} assigned).
      </div>

      <nav aria-label="Recruiter sections" className="flex gap-3 border-b border-slate-200 pb-3.5">
        <button
          type="button"
          onClick={() => setTab("review")}
          className={`inline-flex items-center gap-2 rounded-lg px-4 py-2.5 text-base font-medium ${
            tab === "review" ? "bg-blue-700 text-white" : "bg-white text-slate-700 ring-1 ring-slate-200"
          }`}
        >
          <ClipboardList className="h-4 w-4" aria-hidden="true" />
          Candidate Review
        </button>
        <button
          type="button"
          onClick={() => setTab("funnel")}
          className={`inline-flex items-center gap-2 rounded-lg px-4 py-2.5 text-base font-medium ${
            tab === "funnel" ? "bg-blue-700 text-white" : "bg-white text-slate-700 ring-1 ring-slate-200"
          }`}
        >
          <BarChart3 className="h-4 w-4" aria-hidden="true" />
          Opportunity Funnel
        </button>
      </nav>

      <ErrorAlert message={error} onDismiss={() => setError(null)} />

      {tab === "review" && (
        <ReviewQueuePanel opportunities={opportunities} allowedStages={institution.allowedStages} />
      )}

      {tab === "funnel" && funnel && (
        <div className="space-y-5 rounded-xl border border-slate-200 bg-white p-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-xl font-semibold text-slate-900">
              {funnel.companyName} — {funnel.title}
            </h2>
            {opportunities.length > 1 && (
              <select
                aria-label="Select opportunity funnel"
                value={selectedFunnelOppId}
                onChange={(e) => setSelectedFunnelOppId(e.target.value)}
                className="rounded-lg border border-slate-300 px-3 py-2 text-base"
              >
                {opportunities.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.companyName} — {o.title}
                  </option>
                ))}
              </select>
            )}
          </div>

          <div className="grid gap-4 sm:grid-cols-4">
            <div className="rounded-lg bg-slate-50 p-4">
              <div className="text-sm text-slate-600">Total Applications</div>
              <div className="mt-1 text-2xl font-bold text-slate-900">{funnel.counts.totalApplications}</div>
            </div>
            <div className="rounded-lg bg-slate-50 p-4">
              <div className="text-sm text-slate-600">Active Applications</div>
              <div className="mt-1 text-2xl font-bold text-slate-900">{funnel.counts.activeApplications}</div>
            </div>
            <div className="rounded-lg bg-slate-50 p-4">
              <div className="text-sm text-slate-600">Offer Stage</div>
              <div className="mt-1 text-2xl font-bold text-slate-900">{funnel.counts.offersStage}</div>
            </div>
            <div className="rounded-lg bg-slate-50 p-4">
              <div className="text-sm text-slate-600">Confirmed Placements</div>
              <div className="mt-1 text-2xl font-bold text-slate-900">{funnel.counts.confirmedPlacements}</div>
            </div>
          </div>

          <div className="border-t border-slate-100 pt-4">
            <h3 className="text-base font-semibold text-slate-900">Stage Conversion Breakdown</h3>
            <div className="mt-3 space-y-2.5">
              {institution.allowedStages.map((stage) => {
                const count = funnel.byStage[stage] ?? 0;
                const widthPct = count === 0 ? 0 : Math.max(8, Math.round((count / maxStage) * 100));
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
        </div>
      )}
    </div>
  );
}
