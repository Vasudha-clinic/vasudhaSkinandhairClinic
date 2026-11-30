import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { CalendarDays, MessageSquare, LogOut, RefreshCw, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { api } from "@/lib/api";
import { SITE } from "@/lib/siteConfig";
import { ADMIN_AUTH_KEY } from "@/pages/AdminLogin";

const REFRESH_MS = 30000;

const TABS = [
  { key: "appointments", label: "Appointments", icon: CalendarDays },
  { key: "enquiries", label: "Enquiries", icon: MessageSquare },
];

const STATUS_OPTIONS = {
  appointments: ["", "Pending", "Confirmed", "Declined"],
  enquiries: ["", "New", "Done"],
};

const readAuth = () => {
  try {
    const raw = sessionStorage.getItem(ADMIN_AUTH_KEY);
    const parsed = raw ? JSON.parse(raw) : null;
    return parsed && parsed.access_token ? parsed : null;
  } catch {
    return null;
  }
};

const toIST = (value) => {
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

function authedGet(url) {
  const auth = readAuth();
  if (!auth) throw Object.assign(new Error("No session"), { response: { status: 401 } });
  return api.get(url, { headers: { Authorization: `Bearer ${auth.access_token}` } });
}

function CountCard({ label, value, testid }) {
  return (
    <div className="rounded-2xl border border-sand bg-white p-5" data-testid={testid}>
      <p className="text-xs font-semibold uppercase tracking-wide text-smoke">{label}</p>
      <p className="mt-1.5 font-serif text-3xl text-ink">{value}</p>
      <p className="mt-1 text-xs text-smoke">submissions</p>
    </div>
  );
}

function NotificationBadge({ status }) {
  const map = {
    sent: { label: "Alert sent", cls: "bg-sage-soft text-sage-dark" },
    pending: { label: "Alert pending", cls: "bg-amber-100 text-amber-800" },
    retrying: { label: "Alert retrying", cls: "bg-amber-100 text-amber-800" },
    failed: { label: "Alert failed — review", cls: "bg-red-100 text-red-700" },
  };
  const v = map[status] || { label: "No alert", cls: "bg-sand text-smoke" };
  return <span className={`rounded-full px-2.5 py-1 text-[11px] font-semibold ${v.cls}`} data-testid={`notification-status-${status || "none"}`}>{v.label}</span>;
}

function RecordCard({ tab, row, index }) {
  const fields =
    tab === "appointments"
      ? [["Name", row.name], ["Phone", row.phone], ["Email", row.email], ["Concern", row.concern], ["Preferred date", row.preferred_date], ["Session", row.preferred_session], ["Message", row.message]]
      : [["Name", row.name], ["Phone", row.phone], ["Email", row.email], ["Subject", row.subject], ["Message", row.message]];
  return (
    <div className="rounded-2xl border border-sand bg-white p-5" data-testid={`${tab}-record-card-${index}`}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="font-serif text-lg text-ink">{row.name}</p>
        <div className="flex items-center gap-2">
          <Badge variant="outline" className="rounded-full border-sand text-[11px] text-smoke">{row.status}</Badge>
          <NotificationBadge status={row.notification_status} />
        </div>
      </div>
      <dl className="mt-3 grid gap-x-6 gap-y-1.5 sm:grid-cols-2">
        {fields.map(([k, v]) => v ? (
          <div key={k} className="text-sm"><dt className="inline font-semibold text-ink/70">{k}: </dt><dd className="inline text-smoke">{v}</dd></div>
        ) : null)}
      </dl>
      <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-smoke">
        <span data-testid={`${tab}-record-time-${index}`}>Received {toIST(row.submitted_at || row.created_at)}</span>
        <span className="font-mono">Ref {String(row.id).slice(0, 8)}</span>
        {row.consent ? <span>Consent: yes</span> : null}
        {tab === "appointments" && row.preferred_session ? <span>{row.preferred_session}</span> : null}
      </div>
    </div>
  );
}

export default function Admin() {
  const navigate = useNavigate();
  const [auth, setAuth] = useState(() => readAuth());
  const [tab, setTab] = useState("appointments");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [page, setPage] = useState(1);
  const [list, setList] = useState({ items: [], total: 0 });
  const [stats, setStats] = useState(null);
  const [lastUpdated, setLastUpdated] = useState(null);
  const [stale, setStale] = useState(false);
  const [loading, setLoading] = useState(true);
  const stateRef = useRef({ tab, search, status, dateFrom, dateTo, page });
  stateRef.current = { tab, search, status, dateFrom, dateTo, page };

  const clearSession = useCallback(() => {
    sessionStorage.removeItem(ADMIN_AUTH_KEY);
    setAuth(null);
    setList({ items: [], total: 0 });
    setStats(null);
    navigate("/admin/login", { replace: true });
  }, [navigate]);

  const load = useCallback(async () => {
    const s = stateRef.current;
    setLoading(true);
    try {
      const params = new URLSearchParams({ page: String(s.page), per_page: "25" });
      if (s.search.trim()) params.set("q", s.search.trim());
      if (s.status) params.set("status", s.status);
      if (s.dateFrom) params.set("date_from", s.dateFrom);
      if (s.dateTo) params.set("date_to", s.dateTo);
      const [listRes, statsRes] = await Promise.all([
        authedGet(`/admin/submissions?tab=${s.tab}&${params}`),
        authedGet(`/admin/stats?tab=${s.tab}`),
      ]);
      // only apply if the filters/tab haven't changed while in flight
      const cur = stateRef.current;
      if (cur.tab !== s.tab || cur.page !== s.page || cur.search !== s.search || cur.status !== s.status) {
        return;
      }
      setList(listRes.data);
      setStats(statsRes.data);
      setLastUpdated(new Date());
      setStale(false);
    } catch (err) {
      const statusCode = err?.response?.status;
      if (statusCode === 401 || statusCode === 403) {
        toast.error(statusCode === 403 ? "This account is not authorised." : "Session expired. Please sign in again.");
        clearSession();
        return;
      }
      setStale(true);
    } finally {
      setLoading(false);
    }
  }, [clearSession]);

  useEffect(() => {
    if (!auth) return;
    load();
    const interval = setInterval(load, REFRESH_MS);
    return () => clearInterval(interval);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, page, search, status, dateFrom, dateTo, auth]);

  if (!auth) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-ivory px-5">
        <div className="max-w-sm rounded-3xl border border-sand bg-white p-8 text-center">
          <h1 className="font-serif text-2xl text-ink">Sign in required</h1>
          <Button data-testid="admin-go-login-button" onClick={() => navigate("/admin/login", { replace: true })} className="mt-5 rounded-full bg-coral px-6 py-2.5 text-sm font-semibold text-white hover:bg-coral-dark">Go to sign in</Button>
        </div>
      </div>
    );
  }

  const totalPages = Math.max(1, Math.ceil(list.total / 25));

  return (
    <div className="min-h-screen bg-ivory" data-testid="admin-dashboard">
      <header className="border-b border-sand bg-white">
        <div className="container-x flex flex-wrap items-center justify-between gap-4 py-5">
          <div className="flex items-center gap-3">
            <img src="/assets/logo.webp" alt="Clinic logo" className="h-11 w-11 rounded-full" />
            <div>
              <p className="font-serif text-lg leading-tight text-ink">Clinic Dashboard</p>
              <p className="text-xs text-smoke">{SITE.fullName}</p>
            </div>
          </div>
          <div className="flex items-center gap-3">
            <div className="text-right text-xs text-smoke" data-testid="admin-last-updated">
              {stale ? (
                <span className="font-semibold text-amber-700" data-testid="admin-stale-indicator">Data may be stale — refresh failed</span>
              ) : lastUpdated ? (
                <>Updated {toIST(lastUpdated.toISOString())}</>
              ) : null}
            </div>
            <Button variant="outline" size="sm" data-testid="admin-refresh-button" onClick={load} className="rounded-full">
              <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} /> Refresh
            </Button>
            <Button variant="outline" size="sm" data-testid="admin-logout-button" onClick={async () => {
              try { await api.post("/admin/auth/logout", {}, { headers: { Authorization: `Bearer ${auth.access_token}` } }); } catch { /* ignore */ }
              clearSession();
            }} className="rounded-full">
              <LogOut className="h-4 w-4" /> Logout
            </Button>
          </div>
        </div>
      </header>

      <div className="container-x py-8 lg:py-12">
        <div className="flex gap-2">
          {TABS.map(({ key, label, icon: Icon }) => (
            <button key={key} type="button" data-testid={`admin-tab-${key}`} onClick={() => { setTab(key); setPage(1); setList({ items: [], total: 0 }); setStats(null); }}
              className={`flex items-center gap-2 rounded-full px-5 py-2.5 text-sm font-semibold transition-colors duration-300 ${tab === key ? "bg-sage-dark text-white shadow-md" : "border border-sand bg-white text-ink hover:border-sage"}`}>
              <Icon className="h-4 w-4" /> {label}
            </button>
          ))}
        </div>

        <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4" data-testid={`admin-count-cards-${tab}`}>
          <CountCard testid={`admin-count-24h-${tab}`} label="Past 24 Hours" value={stats ? stats.h24 : "—"} />
          <CountCard testid={`admin-count-7d-${tab}`} label="Past 7 Days" value={stats ? stats.d7 : "—"} />
          <CountCard testid={`admin-count-30d-${tab}`} label="Past 30 Days" value={stats ? stats.d30 : "—"} />
          <CountCard testid={`admin-count-all-${tab}`} label="All Time" value={stats ? stats.all_time : "—"} />
        </div>

        <div className="mt-6 flex flex-wrap items-center gap-3 rounded-2xl border border-sand bg-white p-4">
          <div className="relative min-w-56 flex-1">
            <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-smoke" />
            <Input data-testid="admin-search-input" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} placeholder="Search name, phone or email" className="pl-9" />
          </div>
          <select data-testid="admin-status-filter" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }} className="h-9 rounded-full border border-sand bg-white px-4 text-sm text-ink">
            {STATUS_OPTIONS[tab].map((s) => <option key={s || "all"} value={s}>{s || "All statuses"}</option>)}
          </select>
          <div className="flex items-center gap-2 text-sm text-smoke">
            <label htmlFor="from" className="sr-only">From date</label>
            <input id="from" data-testid="admin-date-from" type="date" value={dateFrom} onChange={(e) => { setDateFrom(e.target.value); setPage(1); }} className="h-9 rounded-full border border-sand bg-white px-3 text-sm text-ink" />
            <span>to</span>
            <label htmlFor="to" className="sr-only">To date</label>
            <input id="to" data-testid="admin-date-to" type="date" value={dateTo} onChange={(e) => { setDateTo(e.target.value); setPage(1); }} className="h-9 rounded-full border border-sand bg-white px-3 text-sm text-ink" />
          </div>
        </div>

        <div className="mt-6 space-y-4">
          {loading ? (
            <div className="rounded-2xl border border-dashed border-sand bg-white p-10 text-center text-smoke" data-testid={`admin-loading-${tab}`}>
              Loading records...
            </div>
          ) : list.items.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-sand bg-white p-10 text-center text-smoke" data-testid={`admin-empty-${tab}`}>
              No submissions match these filters yet.
            </div>
          ) : (
            list.items.map((row, i) => <RecordCard key={row.id} tab={tab} row={row} index={i} />)
          )}
        </div>

        <div className="mt-8 flex items-center justify-between text-sm text-smoke">
          <span data-testid="admin-pagination-info">Page {page} of {totalPages} · {list.total} record{list.total === 1 ? "" : "s"}</span>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" data-testid="admin-prev-page" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))} className="rounded-full">Previous</Button>
            <Button variant="outline" size="sm" data-testid="admin-next-page" disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)} className="rounded-full">Next</Button>
          </div>
        </div>
      </div>
    </div>
  );
}
