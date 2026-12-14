import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

export const toIST = (value) => {
  if (!value) return "-";
  try {
    return new Date(value).toLocaleString("en-IN", {
      timeZone: "Asia/Kolkata",
      day: "2-digit", month: "short", year: "numeric",
      hour: "2-digit", minute: "2-digit", hour12: true,
    });
  } catch {
    return "-";
  }
};

export const STATUS_STYLES = {
  Pending: "bg-amber-100 text-amber-800 border-amber-200",
  Confirmed: "bg-emerald-100 text-emerald-800 border-emerald-200",
  Completed: "bg-indigo-100 text-indigo-800 border-indigo-200",
  Cancelled: "bg-red-100 text-red-700 border-red-200",
  New: "bg-yellow-100 text-yellow-800 border-yellow-200",
  Contacted: "bg-sky-100 text-sky-800 border-sky-200",
  Resolved: "bg-stone-100 text-stone-700 border-stone-200",
};

export function StatusBadge({ status }) {
  const cls = STATUS_STYLES[status] || "bg-sand text-smoke border-sand";
  return (
    <span data-testid={`status-badge-${String(status || "none").toLowerCase()}`} className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${cls}`}>
      {status}
    </span>
  );
}

export function StatCard({ label, value, sub, icon: Icon, tone = "bg-white", testid }) {
  return (
    <div data-testid={testid} className={`rounded-2xl border border-sand ${tone} p-5`}>
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs font-semibold uppercase tracking-wide text-smoke">{label}</p>
        {Icon ? <Icon className="h-4 w-4 text-smoke" aria-hidden="true" /> : null}
      </div>
      <p className="mt-1.5 font-serif text-3xl text-ink" data-testid={`${testid}-value`}>{value}</p>
      {sub ? <p className="mt-1 text-xs text-smoke">{sub}</p> : null}
    </div>
  );
}

export function PageHeader({ title, description, children }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div>
        <h2 className="font-serif text-2xl text-ink sm:text-3xl">{title}</h2>
        {description ? <p className="mt-1 text-sm text-smoke">{description}</p> : null}
      </div>
      {children}
    </div>
  );
}

export function DetailDialog({ open, onOpenChange, title, subtitle, rows, testid }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg rounded-3xl border-sand bg-white" data-testid={testid}>
        <DialogHeader>
          <DialogTitle className="font-serif text-2xl text-ink">{title}</DialogTitle>
          {subtitle ? <DialogDescription>{subtitle}</DialogDescription> : null}
        </DialogHeader>
        <dl className="space-y-2">
          {(rows || []).map(([k, v]) => (
            v ? (
              <div key={k} className="grid grid-cols-[120px_1fr] gap-3 text-sm">
                <dt className="font-semibold text-ink/70">{k}</dt>
                <dd className="whitespace-pre-wrap break-words text-smoke">{v}</dd>
              </div>
            ) : null
          ))}
        </dl>
      </DialogContent>
    </Dialog>
  );
}

export function DeleteConfirmDialog({ open, onOpenChange, onConfirm, label, busy, testidPrefix }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md rounded-3xl border-sand bg-white" data-testid={`${testidPrefix}-delete-dialog`}>
        <DialogHeader>
          <DialogTitle className="font-serif text-xl text-ink">Delete this record?</DialogTitle>
          <DialogDescription>
            This will permanently remove {label || "this record"} from the clinic database. This cannot be undone.
          </DialogDescription>
        </DialogHeader>
        <DialogFooter className="flex-row gap-2 sm:justify-end">
          <Button type="button" variant="outline" data-testid={`${testidPrefix}-delete-cancel-button`} onClick={() => onOpenChange(false)} className="rounded-full">
            Cancel
          </Button>
          <Button type="button" data-testid={`${testidPrefix}-delete-confirm-button`} disabled={busy} onClick={onConfirm} className="rounded-full bg-red-600 text-white hover:bg-red-700">
            {busy ? "Deleting..." : "Delete permanently"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
