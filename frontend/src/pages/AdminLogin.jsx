import { useState } from "react";
import { useNavigate, Link } from "react-router-dom";
import { toast } from "sonner";
import { ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, formatApiError } from "@/lib/api";
import { SITE } from "@/lib/siteConfig";

export const ADMIN_AUTH_KEY = "vasudha_admin_auth";

export default function AdminLogin() {
  const navigate = useNavigate();
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const { data } = await api.post("/admin/auth/login", { identifier, password });
      if (!data.access_token) throw new Error("No session returned");
      sessionStorage.setItem(
        ADMIN_AUTH_KEY,
        JSON.stringify({ access_token: data.access_token, expires_in: data.expires_in, email: data.user?.email || "", at: Date.now() })
      );
      navigate("/admin", { replace: true });
    } catch (err) {
      const status = err?.response?.status;
      toast.error(status === 401 ? "Incorrect sign-in details" : formatApiError(err, "Could not sign in"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-ivory px-5">
      <form onSubmit={submit} data-testid="admin-login-form" className="w-full max-w-sm rounded-3xl border border-sand bg-white p-8">
        <span className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-sage-soft">
          <ShieldCheck className="h-6 w-6 text-sage-dark" />
        </span>
        <h1 data-testid="admin-login-title" className="mt-4 text-center font-serif text-3xl text-ink">Clinic Dashboard</h1>
        <p className="mt-1 text-center text-sm text-smoke">{SITE.fullName}</p>
        <div className="mt-7 space-y-4">
          <div className="space-y-2">
            <Label htmlFor="admin-identifier">Username or email</Label>
            <Input id="admin-identifier" data-testid="admin-identifier-input" required value={identifier} onChange={(e) => setIdentifier(e.target.value)} placeholder="clinic username" autoComplete="username" />
          </div>
          <div className="space-y-2">
            <Label htmlFor="admin-password">Password</Label>
            <Input id="admin-password" data-testid="admin-password-input" type="password" required value={password} onChange={(e) => setPassword(e.target.value)} placeholder="password" autoComplete="current-password" />
          </div>
        </div>
        <Button type="submit" data-testid="admin-login-button" disabled={busy} className="mt-6 w-full rounded-full bg-coral py-3 text-sm font-semibold text-white hover:bg-coral-dark">
          {busy ? "Signing in..." : "Sign In"}
        </Button>
        <p className="mt-4 text-center text-xs text-smoke">Only authorised clinic staff can access this dashboard.</p>
      </form>
      <Link to="/" className="sr-only" aria-label="Back to website">Back to website</Link>
    </div>
  );
}
