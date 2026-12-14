import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { CalendarClock, CalendarDays, CheckCircle2, Clock, Inbox, Sparkles, Stethoscope } from "lucide-react";
import { Button } from "@/components/ui/button";
import { adminFetch } from "@/pages/admin/auth";
import { PageHeader, StatCard, StatusBadge, toIST } from "@/pages/admin/shared";

export default function OverviewSection({ onNavigate }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [latest, setLatest] = useState({ appointments: [], enquiries: [] });

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [overview, appts, enqs] = await Promise.all([
        adminFetch("/admin/overview"),
        adminFetch("/admin/appointments?per_page=5"),
        adminFetch("/admin/enquiries?per_page=5"),
      ]);
      setData(overview);
      setLatest({ appointments: appts.items || [], enquiries: enqs.items || [] });
    } catch (err) {
      if (err.status !== 401 && err.status !== 403) toast.error(err.message || "Could not load dashboard");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    const interval = setInterval(load, 30000);
    return () => clearInterval(interval);
  }, [load]);

  const a = data?.appointments || {};
  const e = data?.enquiries || {};

  return (
    <div data-testid="admin-overview-section">
      <PageHeader title="Dashboard Overview" description="Live totals from the clinic website submissions.">
        <Button variant="outline" size="sm" data-testid="admin-refresh-overview" onClick={load} className="rounded-full">
          {loading ? "Loading..." : "Refresh"}
        </Button>
      </PageHeader>

      <div className="mt-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-3" data-testid="admin-overview-cards">
        <StatCard testid="stat-card-total-appointments" label="Total Appointments" value={loading ? "…" : a.total ?? "—"} icon={CalendarDays} />
        <StatCard testid="stat-card-new-appointments" label="New Appointments" value={loading ? "…" : a.new_7d ?? "—"} sub="Pending requests in the last 7 days" icon={Sparkles} />
        <StatCard testid="stat-card-pending-appointments" label="Pending Appointments" value={loading ? "…" : a.pending ?? "—"} sub="Waiting to be confirmed" icon={Clock} />
        <StatCard testid="stat-card-confirmed-appointments" label="Confirmed Appointments" value={loading ? "…" : a.confirmed ?? "—"} icon={CheckCircle2} />
        <StatCard testid="stat-card-completed-appointments" label="Completed Appointments" value={loading ? "…" : a.completed ?? "—"} icon={Stethoscope} />
        <StatCard testid="stat-card-total-enquiries" label="Total Enquiries" value={loading ? "…" : e.total ?? "—"} sub={`${e.new ?? 0} still New`} icon={Inbox} />
      </div>

      <div className="mt-8 grid gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-sand bg-white p-5" data-testid="overview-upcoming-widget">
          <div className="flex items-center justify-between gap-3">
            <div>
              <h3 className="font-serif text-xl text-ink">Upcoming Patient Schedule</h3>
              <p className="text-xs text-smoke">Latest appointment requests by preferred session</p>
            </div>
            <Button variant="outline" size="sm" data-testid="overview-open-appointments" onClick={() => onNavigate("appointments")} className="rounded-full">Open</Button>
          </div>
          <div className="mt-4 space-y-3">
            {latest.appointments.length === 0 ? (
              <p className="rounded-xl border border-dashed border-sand p-6 text-center text-sm text-smoke">No appointment requests yet.</p>
            ) : (
              latest.appointments.map((row) => (
                <div key={row.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-sand px-4 py-3">
                  <div>
                    <p className="text-sm font-semibold text-ink">{row.name}</p>
                    <p className="text-xs text-smoke">{row.preferred_date} · {row.preferred_session}</p>
                  </div>
                  <StatusBadge status={row.status} />
                </div>
              ))
            )}
          </div>
        </div>

        <div className="rounded-2xl border border-sand bg-white p-5" data-testid="overview-recent-enquiries-widget">
          <div className="flex items-center justify-between gap-3">
            <div>
              <h3 className="font-serif text-xl text-ink">Recent Enquiries</h3>
              <p className="text-xs text-smoke">Latest contact requests needing a reply</p>
            </div>
            <Button variant="outline" size="sm" data-testid="overview-open-enquiries" onClick={() => onNavigate("enquiries")} className="rounded-full">Open</Button>
          </div>
          <div className="mt-4 space-y-3">
            {latest.enquiries.length === 0 ? (
              <p className="rounded-xl border border-dashed border-sand p-6 text-center text-sm text-smoke">No enquiries yet.</p>
            ) : (
              latest.enquiries.map((row) => (
                <div key={row.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-sand px-4 py-3">
                  <div className="min-w-0">
                    <p className="text-sm font-semibold text-ink">{row.name}</p>
                    <p className="truncate text-xs text-smoke">{(row.subject || row.message || "—").slice(0, 80)} · {toIST(row.submitted_at || row.created_at)}</p>
                  </div>
                  <StatusBadge status={row.status} />
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      <div className="mt-6 flex items-center gap-2 rounded-2xl border border-sage/30 bg-sage-soft/50 p-4 text-sm text-ink" data-testid="overview-consultation-hours">
        <CalendarClock className="h-4 w-4 text-sage-dark" aria-hidden="true" />
        <span>Consultation hours: Morning 11:00 AM – 2:00 PM · Evening 5:30 PM – 8:30 PM</span>
      </div>
    </div>
  );
}
