import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { BarChart3, CalendarClock, Globe, KeyRound, LayoutDashboard, LogOut, Menu, MessageSquare, ShieldCheck, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { adminFetch, clearAuth, readAuth } from "@/pages/admin/auth";
import { SITE } from "@/lib/siteConfig";
import OverviewSection from "@/pages/admin/OverviewSection";
import AppointmentsView from "@/pages/admin/AppointmentsView";
import EnquiriesView from "@/pages/admin/EnquiriesView";
import ReportsSection from "@/pages/admin/ReportsSection";

const NAV = [
  { key: "overview", label: "Overview", icon: LayoutDashboard, testid: "nav-item-overview" },
  { key: "appointments", label: "Appointments", icon: CalendarClock, testid: "nav-item-appointments" },
  { key: "enquiries", label: "Enquiries", icon: MessageSquare, testid: "nav-item-enquiries" },
  { key: "reports", label: "Reports", icon: BarChart3, testid: "nav-item-reports" },
];

const SECTION_META = {
  overview: { title: "Dashboard Overview" },
  appointments: { title: "Appointments" },
  enquiries: { title: "Enquiries" },
  reports: { title: "Reports" },
};

function ChangePasswordDialog({ open, onOpenChange }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const close = (v) => {
    if (!v) { setCurrent(""); setNext(""); setConfirm(""); setError(""); }
    onOpenChange(v);
  };

  const submit = async (e) => {
    e.preventDefault();
    if (next.length < 8) { setError("New password must be at least 8 characters"); return; }
    if (next !== confirm) { setError("New passwords do not match"); return; }
    setBusy(true);
    try {
      await adminFetch("/admin/auth/change-password", { method: "POST", body: JSON.stringify({ current_password: current, new_password: next }) });
      toast.success("Password updated. Use it the next time you sign in.");
      close(false);
    } catch (err) {
      setError(err.message || "Could not update password");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent className="max-w-md rounded-3xl border-sand bg-white" data-testid="admin-change-password-dialog">
        <DialogHeader>
          <DialogTitle className="font-serif text-2xl text-ink">Change password</DialogTitle>
          <DialogDescription>Choose a strong password of at least 8 characters.</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-4" data-testid="admin-change-password-form">
          <div className="space-y-2">
            <Label htmlFor="cp-current">Current password</Label>
            <Input id="cp-current" data-testid="admin-current-password-input" type="password" required value={current} onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" />
          </div>
          <div className="space-y-2">
            <Label htmlFor="cp-next">New password</Label>
            <Input id="cp-next" data-testid="admin-new-password-input" type="password" required minLength={8} value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" />
          </div>
          <div className="space-y-2">
            <Label htmlFor="cp-confirm">Confirm new password</Label>
            <Input id="cp-confirm" data-testid="admin-confirm-password-input" type="password" required value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="new-password" />
          </div>
          {error ? <p data-testid="admin-change-password-error" className="text-xs font-medium text-red-600">{error}</p> : null}
          <DialogFooter className="flex-row gap-2 sm:justify-end">
            <Button type="button" variant="outline" data-testid="admin-change-password-cancel" onClick={() => close(false)} className="rounded-full">Cancel</Button>
            <Button type="submit" data-testid="admin-change-password-submit" disabled={busy} className="rounded-full bg-coral text-white hover:bg-coral-dark">{busy ? "Saving..." : "Update password"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export default function Admin() {
  const navigate = useNavigate();
  const [section, setSection] = useState("overview");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [pwOpen, setPwOpen] = useState(false);
  const [showPw, setShowPw] = useState(false);
  const [auth, setAuth] = useState(() => readAuth());

  useEffect(() => {
    if (!auth) { navigate("/admin/login", { replace: true }); return; }
    // validate the token on entry; adminFetch silently refreshes once on 401
    adminFetch("/admin/auth/me").catch(() => {
      clearAuth();
      navigate("/admin/login", { replace: true });
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const logout = async () => {
    try { await adminFetch("/admin/auth/logout", { method: "POST" }); } catch { /* session cleared regardless */ }
    clearAuth();
    toast.success("Signed out");
    navigate("/admin/login", { replace: true });
  };

  if (!auth) return null;

  const sidebar = (
    <div className="flex h-full flex-col bg-[#1D2823] text-ivory" data-testid="admin-sidebar">
      <div className="flex items-center gap-3 px-6 py-6">
        <img src="/assets/logo.webp" alt="Clinic logo" className="h-10 w-10 rounded-full bg-white p-0.5" />
        <div>
          <p className="font-serif text-lg leading-tight">Clinic Dashboard</p>
          <p className="text-[11px] text-ivory/60">Vasudha Skin &amp; Hair Clinic</p>
        </div>
      </div>
      <nav className="mt-2 flex-1 space-y-1 px-3" aria-label="Admin sections">
        {NAV.map(({ key, label, icon: Icon, testid }) => (
          <button
            key={key}
            type="button"
            data-testid={testid}
            onClick={() => { setSection(key); setDrawerOpen(false); }}
            className={`flex w-full items-center gap-3 rounded-xl px-4 py-2.5 text-sm font-semibold transition-colors duration-150 ${section === key ? "bg-[#2A3B34] text-white" : "text-ivory/75 hover:bg-[#2A3B34]/60 hover:text-white"}`}
          >
            <Icon className="h-4 w-4" aria-hidden="true" /> {label}
          </button>
        ))}
      </nav>
      <div className="space-y-1 border-t border-white/10 px-3 py-4">
        <button type="button" data-testid="admin-change-password-nav" onClick={() => { setPwOpen(true); setDrawerOpen(false); }} className="flex w-full items-center gap-3 rounded-xl px-4 py-2.5 text-sm font-semibold text-ivory/75 hover:bg-[#2A3B34]/60 hover:text-white">
          <KeyRound className="h-4 w-4" aria-hidden="true" /> Change password
        </button>
        <a href="/" data-testid="admin-view-site-link" className="flex w-full items-center gap-3 rounded-xl px-4 py-2.5 text-sm font-semibold text-ivory/75 hover:bg-[#2A3B34]/60 hover:text-white">
          <Globe className="h-4 w-4" aria-hidden="true" /> View website
        </a>
        <button type="button" data-testid="admin-logout-button" onClick={logout} className="flex w-full items-center gap-3 rounded-xl px-4 py-2.5 text-sm font-semibold text-red-200 hover:bg-red-500/20">
          <LogOut className="h-4 w-4" aria-hidden="true" /> Logout
        </button>
        <p className="flex items-center gap-2 px-4 pt-2 text-[11px] text-ivory/50"><ShieldCheck className="h-3 w-3" aria-hidden="true" /> Signed in as {auth.username || "admin"}</p>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-[#FAF9F6]" data-testid="admin-dashboard">
      <div className="flex min-h-screen">
        <aside className="hidden w-64 shrink-0 lg:block">{sidebar}</aside>

        {drawerOpen ? (
          <div className="fixed inset-0 z-[90] lg:hidden">
            <div className="absolute inset-0 bg-ink/50" onClick={() => setDrawerOpen(false)} aria-hidden="true" data-testid="admin-sidebar-backdrop" />
            <div className="absolute inset-y-0 left-0 w-72 shadow-2xl">
              {sidebar}
              <button type="button" data-testid="admin-sidebar-close" onClick={() => setDrawerOpen(false)} aria-label="Close menu" className="absolute right-3 top-4 rounded-full bg-white/10 p-2 text-white">
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>
        ) : null}

        <div className="flex min-w-0 flex-1 flex-col">
          <header className="flex h-16 items-center justify-between gap-3 border-b border-[#E8E2D9] bg-white/90 px-4 backdrop-blur-md lg:px-8">
            <div className="flex items-center gap-3">
              <button type="button" data-testid="admin-sidebar-toggle" onClick={() => setDrawerOpen(true)} aria-label="Open menu" className="rounded-full border border-sand p-2 text-ink lg:hidden">
                <Menu className="h-4 w-4" />
              </button>
              <div>
                <h1 className="font-serif text-xl text-ink" data-testid="admin-page-title">{SECTION_META[section].title}</h1>
                <p className="hidden text-xs text-smoke sm:block">{SITE.fullName} · Admin</p>
              </div>
            </div>
            <div className="flex items-center gap-3">
              <span className="hidden rounded-full border border-sand bg-white px-3 py-1 text-[11px] font-semibold text-smoke md:block">Morning 11–2 · Evening 5:30–8:30</span>
              <span className="flex h-9 w-9 items-center justify-center rounded-full bg-sage-soft font-serif text-sm font-semibold text-sage-dark" data-testid="admin-avatar-initial">{(auth.username || "A").slice(0, 1).toUpperCase()}</span>
            </div>
          </header>

          <main className="mx-auto w-full max-w-7xl flex-1 space-y-6 p-4 sm:p-6 lg:p-8">
            {section === "overview" ? <OverviewSection onNavigate={setSection} /> : null}
            {section === "appointments" ? <AppointmentsView /> : null}
            {section === "enquiries" ? <EnquiriesView /> : null}
            {section === "reports" ? <ReportsSection /> : null}
          </main>
        </div>
      </div>

      <ChangePasswordDialog open={pwOpen} onOpenChange={setPwOpen} />
    </div>
  );
}
