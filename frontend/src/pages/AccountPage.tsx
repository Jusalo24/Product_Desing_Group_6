import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth/AuthContext";
import type { AuthSession } from "../types";
import "../styles/AuthPage.css";

export default function AccountPage({ session }: { session: AuthSession }) {
  const navigate = useNavigate();
  const { updateSession } = useAuth();
  const [error, setError] = useState<string | null>(null);
  const [signingOut, setSigningOut] = useState(false);

  async function handleSignOut() {
    setSigningOut(true);
    setError(null);
    try {
      updateSession(await api.logout());
      navigate("/signup", { replace: true });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSigningOut(false);
    }
  }

  return (
    <section className="auth-page account-page" aria-labelledby="account-heading">
      <h1 id="account-heading">Your account</h1>
      <p>Signed in as</p>
      <p><strong>{session.email ?? "Email unavailable"}</strong></p>
      {error && <p className="error" role="alert">Could not sign out: {error}</p>}
      <button
        className="button secondary"
        type="button"
        onClick={() => void handleSignOut()}
        disabled={signingOut}
      >
        {signingOut ? "Signing out..." : "Sign out"}
      </button>
    </section>
  );
}
