import { useState } from "react";
import { useNavigate, Link } from "react-router-dom";
import { toast } from "sonner";
import { Eye, EyeOff, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { saveAuth } from "@/pages/admin/auth";
import { SITE } from "@/lib/siteConfig";

const API = `${process.env.REACT_APP_BACKEND_URL}/api`;

export default function AdminLogin() {
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);

  const validate = () => {
    const next = {};
    if (username.trim().length < 3) next.username = "Enter your admin username";
    if (!password) next.password = "Enter your password";
    else if (password.length < 6) next.password = "Password must be at least 6 characters";
    setErrors(next);
    return Object.keys(next).length === 0;
  };

  const submit = async (e) => {
    e.preventDefault();
    if (!validate()) return;
    setBusy(true);
    try {
      const res = await fetch(`${API}/admin/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: username.trim(), password }),
      });
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        const detail = data?.detail;
        const msg = typeof detail === "string" ? detail : "Could not sign you in. Please try again.";
        if (res.status === 401) setErrors({ password: "Incorrect username or password" });
        else toast.error(res.status === 429 ? "Too many attempts. Try again in 15 minutes." : msg);
        return;
      }
      if (!data?.access_token) throw new Error("No session returned");
      saveAuth({
        access_token: data.access_token,
        refresh_token: data.refresh_token,
        username: data.user?.username || "",
        at: Date.now(),
      });
      toast.success("Signed in");
      navigate("/admin", { replace: true });
    } catch {
      toast.error("Could not sign you in right now. Please try again.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-ivory px-5">
      <div className="w-full max-w-md">
        <form onSubmit={submit} noValidate data-testid="admin-login-form" className="rounded-3xl border border-sand bg-white p-8">
          <span className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-sage-soft">
            <ShieldCheck className="h-6 w-6 text-sage-dark" aria-hidden="true" />
          </span>
          <h1 data-testid="admin-login-title" className="mt-4 text-center font-serif text-3xl text-ink">Clinic Dashboard</h1>
          <p className="mt-1 text-center text-sm text-smoke">{SITE.fullName}</p>
          <div className="mt-7 space-y-4">
            <div className="space-y-2">
              <Label htmlFor="admin-username">Username</Label>
              <Input
                id="admin-username"
                data-testid="admin-username-input"
                required
                value={username}
                onChange={(e) => { setUsername(e.target.value); setErrors((p) => ({ ...p, username: "" })); }}
                placeholder="Enter your username"
                autoComplete="username"
              />
              {errors.username ? <p data-testid="admin-username-error" className="text-xs font-medium text-red-600">{errors.username}</p> : null}
            </div>
            <div className="space-y-2">
              <Label htmlFor="admin-password">Password</Label>
              <div className="relative">
                <Input
                  id="admin-password"
                  data-testid="admin-password-input"
                  type={showPassword ? "text" : "password"}
                  required
                  value={password}
                  onChange={(e) => { setPassword(e.target.value); setErrors((p) => ({ ...p, password: "" })); }}
                  placeholder="Enter your password"
                  autoComplete="current-password"
                  className="pr-11"
                />
                <button
                  type="button"
                  data-testid="admin-password-toggle-button"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  onClick={() => setShowPassword((v) => !v)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-smoke hover:text-ink"
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
              {errors.password ? <p data-testid="admin-password-error" className="text-xs font-medium text-red-600">{errors.password}</p> : null}
            </div>
          </div>
          <Button type="submit" data-testid="admin-login-button" disabled={busy} className="mt-6 w-full rounded-full bg-coral py-3 text-sm font-semibold text-white hover:bg-coral-dark">
            {busy ? "Signing in..." : "Sign In"}
          </Button>
          <p className="mt-4 text-center text-xs text-smoke">Only authorised clinic staff can access this dashboard.</p>
        </form>
        <Link to="/" data-testid="admin-back-to-site-link" className="mt-5 block text-center text-xs text-smoke underline hover:text-ink">
          Back to the clinic website
        </Link>
      </div>
    </div>
  );
}
