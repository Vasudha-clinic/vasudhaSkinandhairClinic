import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Eye, Search, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { adminFetch } from "@/pages/admin/auth";
import { DeleteConfirmDialog, DetailDialog, PageHeader, StatusBadge, toIST } from "@/pages/admin/shared";

const PER_PAGE = 25;

export default function RecordsSection({
  endpoint,        // "appointments" | "enquiries"
  title,
  description,
  statusOptions,
  searchPlaceholder,
  columns,         // [{key, label, render(row)}] desktop table
  detailRows,      // (row) => [[label, value]]
  rowTitle,        // (row) => string
}) {
  const [rows, setRows] = useState({ items: [], total: 0 });
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [loading, setLoading] = useState(true);
  const [detail, setDetail] = useState(null);
  const [toDelete, setToDelete] = useState(null);
  const [deleting, setDeleting] = useState(false);
  const stateRef = useRef({ page, search, status, dateFrom, dateTo });
  stateRef.current = { page, search, status, dateFrom, dateTo };

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const s = stateRef.current;
      const params = new URLSearchParams({ page: String(s.page), per_page: String(PER_PAGE) });
      if (s.search.trim()) params.set("q", s.search.trim());
      if (s.status) params.set("status", s.status);
      if (s.dateFrom) params.set("date_from", s.dateFrom);
      if (s.dateTo) params.set("date_to", s.dateTo);
      const data = await adminFetch(`/admin/${endpoint}?${params.toString()}`);
      setRows({ items: data.items || [], total: data.total || 0 });
    } catch (err) {
      if (err.status !== 401 && err.status !== 403) toast.error(err.message || "Could not load records");
    } finally {
      setLoading(false);
    }
  }, [endpoint]);

  useEffect(() => {
    load();
    const interval = setInterval(load, 30000);
    return () => clearInterval(interval);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [endpoint, page, search, status, dateFrom, dateTo]);

  const updateStatus = async (row, next) => {
    if (next === row.status) return;
    const prev = rows.items;
    setRows((r) => ({ ...r, items: r.items.map((x) => (x.id === row.id ? { ...x, status: next } : x)) }));
    try {
      await adminFetch(`/admin/${endpoint}/${row.id}`, { method: "PATCH", body: JSON.stringify({ status: next }) });
      toast.success(`Status updated to ${next}`);
    } catch (err) {
      setRows((r) => ({ ...r, items: prev }));
      if (err.status !== 401 && err.status !== 403) toast.error(err.message || "Could not update status");
    }
  };

  const confirmDelete = async () => {
    if (!toDelete) return;
    setDeleting(true);
    try {
      await adminFetch(`/admin/${endpoint}/${toDelete.id}`, { method: "DELETE" });
      toast.success("Record deleted");
      setToDelete(null);
      load();
    } catch (err) {
      if (err.status !== 401 && err.status !== 403) toast.error(err.message || "Could not delete record");
    } finally {
      setDeleting(false);
    }
  };

  const totalPages = Math.max(1, Math.ceil(rows.total / PER_PAGE));
  const prefix = `admin-${endpoint}`;

  return (
    <div data-testid={`admin-${endpoint}-section`}>
      <PageHeader title={title} description={description} />

      <div className="mt-5 flex flex-wrap items-center gap-3 rounded-2xl border border-sand bg-white p-4">
        <div className="relative min-w-56 flex-1">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-smoke" aria-hidden="true" />
          <Input data-testid={`admin-search-input-${endpoint}`} value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} placeholder={searchPlaceholder} className="pl-9" />
        </div>
        <select
          data-testid={`admin-status-filter-${endpoint}`}
          value={status}
          onChange={(e) => { setStatus(e.target.value); setPage(1); }}
          className="h-9 rounded-full border border-sand bg-white px-4 text-sm text-ink"
          aria-label="Filter by status"
        >
          <option value="">All statuses</option>
          {statusOptions.map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        <div className="flex items-center gap-2 text-sm text-smoke">
          <label htmlFor={`${prefix}-from`} className="sr-only">From date</label>
          <input id={`${prefix}-from`} data-testid={`admin-date-from-${endpoint}`} type="date" value={dateFrom} onChange={(e) => { setDateFrom(e.target.value); setPage(1); }} className="h-9 rounded-full border border-sand bg-white px-3 text-sm text-ink" />
          <span>to</span>
          <label htmlFor={`${prefix}-to`} className="sr-only">To date</label>
          <input id={`${prefix}-to`} data-testid={`admin-date-to-${endpoint}`} type="date" value={dateTo} onChange={(e) => { setDateTo(e.target.value); setPage(1); }} className="h-9 rounded-full border border-sand bg-white px-3 text-sm text-ink" />
        </div>
        <Button variant="outline" size="sm" data-testid={`admin-refresh-${endpoint}`} onClick={load} className="rounded-full">
          {loading ? "Loading..." : "Refresh"}
        </Button>
      </div>

      {/* Desktop table */}
      <div className="mt-5 hidden overflow-x-auto rounded-2xl border border-sand bg-white lg:block">
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-sand bg-[#F3EFEA] text-xs uppercase tracking-wide text-smoke">
              {columns.map((c) => (
                <th key={c.key} className="whitespace-nowrap px-4 py-3 font-semibold">{c.label}</th>
              ))}
              <th className="whitespace-nowrap px-4 py-3 font-semibold">Status</th>
              <th className="px-4 py-3 text-right font-semibold">Actions</th>
            </tr>
          </thead>
          <tbody data-testid={`admin-table-${endpoint}`}>
            {loading ? (
              <tr><td colSpan={columns.length + 2} className="px-4 py-10 text-center text-smoke" data-testid={`admin-loading-${endpoint}`}>Loading records...</td></tr>
            ) : rows.items.length === 0 ? (
              <tr><td colSpan={columns.length + 2} className="px-4 py-10 text-center text-smoke" data-testid={`admin-empty-${endpoint}`}>No records match these filters yet.</td></tr>
            ) : (
              rows.items.map((row) => (
                <tr key={row.id} className="border-b border-sand/60 last:border-0 align-top" data-testid={`admin-row-${endpoint}`}>
                  {columns.map((c) => (
                    <td key={c.key} className="px-4 py-3">{c.render(row)}</td>
                  ))}
                  <td className="px-4 py-3">
                    <select
                      data-testid={`admin-status-select-${endpoint}-${row.id}`}
                      value={row.status || ""}
                      onChange={(e) => updateStatus(row, e.target.value)}
                      disabled={loading}
                      aria-label={`Change status for ${rowTitle(row)}`}
                      className="h-8 rounded-full border border-sand bg-white px-3 text-xs text-ink"
                    >
                      {(statusOptions.includes(row.status) || !row.status ? statusOptions : [row.status, ...statusOptions]).map((s) => (
                        <option key={s} value={s}>{s || "—"}</option>
                      ))}
                    </select>
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex items-center justify-end gap-2">
                      <Button type="button" variant="outline" size="sm" data-testid={`admin-view-${endpoint}-${row.id}`} onClick={() => setDetail(row)} className="h-8 rounded-full px-3">
                        <Eye className="h-3.5 w-3.5" aria-hidden="true" /><span className="sr-only">View details</span>
                      </Button>
                      <Button type="button" variant="outline" size="sm" data-testid={`admin-delete-${endpoint}-${row.id}`} onClick={() => setToDelete(row)} className="h-8 rounded-full border-red-200 px-3 text-red-600 hover:bg-red-50">
                        <Trash2 className="h-3.5 w-3.5" aria-hidden="true" /><span className="sr-only">Delete record</span>
                      </Button>
                    </div>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {/* Mobile cards */}
      <div className="mt-5 space-y-4 lg:hidden">
        {loading ? (
          <div className="rounded-2xl border border-dashed border-sand bg-white p-10 text-center text-smoke" data-testid={`admin-loading-mobile-${endpoint}`}>Loading records...</div>
        ) : rows.items.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-sand bg-white p-10 text-center text-smoke" data-testid={`admin-empty-mobile-${endpoint}`}>No records match these filters yet.</div>
        ) : (
          rows.items.map((row) => (
            <div key={row.id} className="rounded-2xl border border-sand bg-white p-5" data-testid={`admin-card-${endpoint}`}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-serif text-lg text-ink">{rowTitle(row)}</p>
                <StatusBadge status={row.status} />
              </div>
              <dl className="mt-3 space-y-1 text-sm">
                {detailRows(row).filter(([, v]) => v).map(([k, v]) => (
                  <div key={k}><dt className="inline font-semibold text-ink/70">{k}: </dt><dd className="inline break-words text-smoke">{v}</dd></div>
                ))}
              </dl>
              <div className="mt-3 flex items-center gap-2">
                <label className="text-xs font-semibold text-smoke" htmlFor={`status-sel-m-${row.id}`}>Status</label>
                <select
                  id={`status-sel-m-${row.id}`}
                  data-testid={`admin-status-select-mobile-${endpoint}-${row.id}`}
                  value={row.status || ""}
                  onChange={(e) => updateStatus(row, e.target.value)}
                  aria-label={`Change status for ${rowTitle(row)}`}
                  className="h-8 rounded-full border border-sand bg-white px-3 text-xs text-ink"
                >
                  {(statusOptions.includes(row.status) || !row.status ? statusOptions : [row.status, ...statusOptions]).map((s) => (
                    <option key={s} value={s}>{s || "—"}</option>
                  ))}
                </select>
              </div>
              <div className="mt-4 flex flex-wrap items-center gap-2">
                <Button type="button" variant="outline" size="sm" data-testid={`admin-view-mobile-${endpoint}-${row.id}`} onClick={() => setDetail(row)} className="rounded-full">View</Button>
                <Button type="button" variant="outline" size="sm" data-testid={`admin-delete-mobile-${endpoint}-${row.id}`} onClick={() => setToDelete(row)} className="rounded-full border-red-200 text-red-600">Delete</Button>
              </div>
            </div>
          ))
        )}
      </div>

      <div className="mt-6 flex items-center justify-between text-sm text-smoke">
        <span data-testid={`admin-pagination-info-${endpoint}`}>Page {page} of {totalPages} · {rows.total} record{rows.total === 1 ? "" : "s"}</span>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" data-testid={`admin-prev-page-${endpoint}`} disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))} className="rounded-full">Previous</Button>
          <Button variant="outline" size="sm" data-testid={`admin-next-page-${endpoint}`} disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)} className="rounded-full">Next</Button>
        </div>
      </div>

      <DetailDialog
        open={!!detail}
        onOpenChange={(v) => !v && setDetail(null)}
        title={detail ? rowTitle(detail) : ""}
        subtitle={detail ? `Received ${toIST(detail.submitted_at || detail.created_at)}` : ""}
        rows={detail ? detailRows(detail) : []}
        testid={`admin-detail-dialog-${endpoint}`}
      />
      <DeleteConfirmDialog
        open={!!toDelete}
        onOpenChange={(v) => !v && setToDelete(null)}
        onConfirm={confirmDelete}
        busy={deleting}
        testidPrefix={`admin-${endpoint}`}
        label={toDelete ? `${rowTitle(toDelete)} (${toIST(toDelete.submitted_at || toDelete.created_at)})` : ""}
      />
    </div>
  );
}

export { PER_PAGE };
