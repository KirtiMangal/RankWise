import { AlertCircle, CheckCircle2, Clock, HelpCircle, XCircle } from "lucide-react";

export function EligibilityBadge({ status }: { status: "eligible" | "ineligible" | "needs_review" }) {
  if (status === "eligible") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1 text-sm font-semibold text-emerald-800 ring-1 ring-emerald-200">
        <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
        Eligible
      </span>
    );
  }
  if (status === "needs_review") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-50 px-3 py-1 text-sm font-semibold text-amber-800 ring-1 ring-amber-200">
        <HelpCircle className="h-4 w-4" aria-hidden="true" />
        Needs Review
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-rose-50 px-3 py-1 text-sm font-semibold text-rose-800 ring-1 ring-rose-200">
      <XCircle className="h-4 w-4" aria-hidden="true" />
      Ineligible
    </span>
  );
}

export function CheckStatusBadge({ status }: { status: "pass" | "fail" | "unknown" }) {
  if (status === "pass") {
    return (
      <span className="inline-flex items-center gap-1 text-sm font-medium text-emerald-700">
        <CheckCircle2 className="h-4 w-4" aria-hidden="true" /> Pass
      </span>
    );
  }
  if (status === "unknown") {
    return (
      <span className="inline-flex items-center gap-1 text-sm font-medium text-amber-700">
        <AlertCircle className="h-4 w-4" aria-hidden="true" /> Unknown
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 text-sm font-medium text-rose-700">
      <XCircle className="h-4 w-4" aria-hidden="true" /> Fail
    </span>
  );
}

export function StageBadge({ status }: { status: string }) {
  const styles: Record<string, string> = {
    applied: "bg-slate-100 text-slate-800 ring-slate-200",
    screening: "bg-blue-50 text-blue-800 ring-blue-200",
    assessment: "bg-indigo-50 text-indigo-800 ring-indigo-200",
    interview: "bg-violet-50 text-violet-800 ring-violet-200",
    offer: "bg-teal-50 text-teal-800 ring-teal-200",
    hired: "bg-emerald-50 text-emerald-800 ring-emerald-200",
    rejected: "bg-rose-50 text-rose-800 ring-rose-200",
    withdrawn: "bg-zinc-100 text-zinc-600 ring-zinc-200",
  };
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-sm font-semibold capitalize ring-1 ${styles[status] ?? "bg-slate-100 text-slate-800 ring-slate-200"}`}
    >
      <Clock className="h-3.5 w-3.5" aria-hidden="true" />
      {status.replace("_", " ")}
    </span>
  );
}

export function ErrorAlert({ message, onDismiss }: { message: string | null; onDismiss?: () => void }) {
  if (!message) return null;
  return (
    <div
      role="alert"
      className="flex items-start justify-between gap-3 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-base text-rose-900"
    >
      <div className="flex items-start gap-2.5">
        <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-700" aria-hidden="true" />
        <span>{message}</span>
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          className="text-sm font-semibold text-rose-700 underline hover:text-rose-900"
        >
          Dismiss
        </button>
      )}
    </div>
  );
}
