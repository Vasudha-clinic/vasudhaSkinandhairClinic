import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Printer } from "lucide-react";
import { Button } from "@/components/ui/button";
import { adminFetch } from "@/pages/admin/auth";
import { PageHeader, StatCard } from "@/pages/admin/shared";

const PERIODS = [
  { value: "day", label: "Daily (last 24 hours)" },
  { value: "week", label: "Weekly (last 7 days)" },
  { value: "month", label: "Monthly (last 30 days)" },
  { value: "all", label: "All time" },
];

export default function ReportsSection() {
  const [report, setReport] = useState(null);
  const [period, setPeriod] = useState("month");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [loading, setLoading] = useState(true);
  const stateRef = useRef({ period, dateFrom, dateTo });
  stateRef.current = { period, dateFrom, dateTo };

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const s = stateRef.current;
      const params = new URLSearchParams({ period: s.period });
      if (s.dateFrom && s.dateTo) { params.set("date_from", s.dateFrom); params.set("date_to", s.dateTo); }
      const data = await adminFetch(`/admin/reports?${params.toString()}`);
      setReport(data);
    } catch (err) {
      if (err.status !== 401 && err.status !== 403) toast.error(err.message || "Could not load reports");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [period]);

  const a = report?.appointments || {};
  const e = report?.enquiries || {};
  const maxBucket = Math.max(1, ...(report?.series || []).map((b) => Number(b.appointments) + Number(b.enquiries)));
  const topConcerns = report?.top_concerns || [];
  const maxConcern = Math.max(1, ...topConcerns.map((c) => Number(c.count)));

  return (
    <div data-testid="admin-reports-section">
      <PageHeader title="Reports & Statistics" description="Appointment and enquiry statistics for the selected period.">
        <Button variant="outline" size="sm" data-testid="admin-print-report" onClick={() => window.print()} className="rounded-full">
          <Printer className="h-4 w-4" aria-hidden="true" /> Print
        </Button>
      </PageHeader>

      <div className="mt-5 flex flex-wrap items-center gap-3 rounded-2xl border border-sand bg-white p-4">
        <label className="text-sm font-semibold text-ink" htmlFor="report-period">Summary period</label>
        <select
          id="report-period"
          data-testid="admin-report-period-select"
          value={period}
          onChange={(ev) => { setPeriod(ev.target.value); setDateFrom(""); setDateTo(""); }}
          className="h-9 rounded-full border border-sand bg-white px-4 text-sm text-ink"
        >
          {PERIODS.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
        </select>
        <div className="flex items-center gap-2 text-sm text-smoke">
          <label htmlFor="report-from" className="sr-only">From date</label>
          <input id="report-from" data-testid="admin-report-date-from" type="date" value={dateFrom} onChange={(ev) => setDateFrom(ev.target.value)} className="h-9 rounded-full border border-sand bg-white px-3 text-sm text-ink" />
          <span>to</span>
          <label htmlFor="report-to" className="sr-only">To date</label>
          <input id="report-to" data-testid="admin-report-date-to" type="date" value={dateTo} onChange={(ev) => setDateTo(ev.target.value)} className="h-9 rounded-full border border-sand bg-white px-3 text-sm text-ink" />
        </div>
        <Button size="sm" data-testid="admin-report-apply-button" onClick={load} disabled={loading} className="rounded-full bg-coral text-white hover:bg-coral-dark">
          {loading ? "Loading..." : "Apply"}
        </Button>
        {report ? <span data-testid="admin-report-window" className="text-xs text-smoke">Showing: {report.window}</span> : null}
      </div>

      <div className="mt-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        <StatCard testid="report-appointments-total" label="Appointments" value={loading ? "…" : a.total ?? "—"} />
        <StatCard testid="report-appointments-pending" label="Pending" value={loading ? "…" : a.pending ?? "—"} />
        <StatCard testid="report-appointments-confirmed" label="Confirmed" value={loading ? "…" : a.confirmed ?? "—"} />
        <StatCard testid="report-appointments-completed" label="Completed" value={loading ? "…" : a.completed ?? "—"} />
        <StatCard testid="report-appointments-cancelled" label="Cancelled" value={loading ? "…" : a.cancelled ?? "—"} />
        <StatCard testid="report-enquiries-total" label="Enquiries" value={loading ? "…" : e.total ?? "—"} sub={`${e.new ?? 0} new · ${e.contacted ?? 0} contacted · ${e.resolved ?? 0} resolved`} />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-sand bg-white p-5" data-testid="report-series-card">
          <h3 className="font-serif text-xl text-ink">Submissions by day</h3>
          <p className="text-xs text-smoke">Appointments and enquiries received each day (IST)</p>
          {!report?.series?.length ? (
            <p className="mt-4 rounded-xl border border-dashed border-sand p-6 text-center text-sm text-smoke">No submissions in this period.</p>
          ) : (
            <div className="mt-4 flex h-40 items-end gap-1.5 overflow-x-auto" data-testid="report-series-bars">
              {report.series.slice(-31).map((b) => {
                const total = Number(b.appointments) + Number(b.enquiries);
                return (
                  <div key={b.bucket} className="flex min-w-[24px] flex-1 flex-col items-center justify-end gap-1" title={`${b.bucket}: ${b.appointments} appointments, ${b.enquiries} enquiries`}>
                    <span className="text-[10px] font-semibold text-smoke">{total}</span>
                    <div className="flex w-full flex-col justify-end" style={{ height: `${Math.round((total / maxBucket) * 100)}%`, minHeight: 4 }}>
                      <div className="w-full rounded-t bg-sage-dark" style={{ height: `${(Number(b.appointments) / total) * 100}%` }} />
                      <div className="w-full rounded-b bg-coral" style={{ height: `${(Number(b.enquiries) / total) * 100}%` }} />
                    </div>
                    <span className="w-full truncate text-center text-[9px] text-smoke">{b.bucket.slice(5)}</span>
                  </div>
                );
              })}
            </div>
          )}
          <div className="mt-3 flex items-center gap-4 text-xs text-smoke">
            <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-sage-dark" /> Appointments</span>
            <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-coral" /> Enquiries</span>
          </div>
        </div>

        <div className="rounded-2xl border border-sand bg-white p-5" data-testid="report-session-card">
          <h3 className="font-serif text-xl text-ink">Preferred consultation sessions</h3>
          <p className="text-xs text-smoke">Morning vs Evening in this period</p>
          <div className="mt-4 space-y-3">
            {[
              { label: "Morning (11:00 AM – 2:00 PM)", value: Number(a.morning || 0) },
              { label: "Evening (5:30 PM – 8:30 PM)", value: Number(a.evening || 0) },
            ].map((s) => (
              <div key={s.label}>
                <div className="flex items-center justify-between text-sm"><span className="text-ink">{s.label}</span><span className="font-semibold text-ink" data-testid={`report-session-${s.label.startsWith("Morning") ? "morning" : "evening"}`}>{s.value}</span></div>
                <div className="mt-1 h-2 rounded-full bg-sand">
                  <div className="h-2 rounded-full bg-sage-dark" style={{ width: `${a.total ? Math.round((s.value / Math.max(1, a.total)) * 100) : 0}%` }} />
                </div>
              </div>
            ))}
          </div>

          <h3 className="mt-6 font-serif text-xl text-ink">Top patient concerns</h3>
          {topConcerns.length === 0 ? (
            <p className="mt-3 rounded-xl border border-dashed border-sand p-4 text-center text-sm text-smoke">No appointments in this period.</p>
          ) : (
            <div className="mt-3 space-y-2" data-testid="report-top-concerns">
              {topConcerns.map((c) => (
                <div key={c.concern}>
                  <div className="flex items-center justify-between gap-3 text-sm"><span className="truncate text-ink">{c.concern}</span><span className="font-semibold text-ink">{c.count}</span></div>
                  <div className="mt-1 h-2 rounded-full bg-sand">
                    <div className="h-2 rounded-full bg-coral" style={{ width: `${Math.round((Number(c.count) / maxConcern) * 100)}%` }} />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
