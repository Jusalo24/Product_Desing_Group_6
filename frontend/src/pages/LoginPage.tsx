import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth/AuthContext";
import "../styles/AuthPage.css";

export default function LoginPage() {
  const navigate = useNavigate();
  const { session, loading: authLoading, updateSession } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      updateSession(await api.login({ email, password }));
      navigate("/my-recipes");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="auth-page" aria-labelledby="login-heading">
      <h1 id="login-heading">Log in</h1>
      <p>Sign in to keep your recipes with your account.</p>
      {session?.google_enabled && (
        <>
          <a className="button secondary auth-google" href="/api/auth/google/login">
            Continue with Google
          </a>
          <div className="auth-divider" aria-hidden="true">or use email</div>
        </>
      )}
      {!authLoading && session && !session.google_enabled && (
        <p className="auth-provider-note" role="status">
          Google sign-in is not configured.
        </p>
      )}
      <form className="form auth-form" onSubmit={handleSubmit}>
        <label>
          Email
          <input
            type="email"
            autoComplete="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
          />
        </label>
        <label>
          Password
          <input
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />
        </label>
        {error && <p className="error" role="alert">{error}</p>}
        <button className="button" type="submit" disabled={submitting}>
          {submitting ? "Signing in..." : "Log in"}
        </button>
      </form>
      <p className="auth-switch">
        New here? <Link to="/signup">Create an account</Link>
      </p>
    </section>
  );
}
