import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth/AuthContext";
import "../styles/AuthPage.css";

export default function RegisterPage() {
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
      updateSession(await api.register({ email, password }));
      navigate("/my-recipes");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="auth-page" aria-labelledby="signup-heading">
      <h1 id="signup-heading">Create an account</h1>
      <p>Your guest recipes will move into your account when you sign up.</p>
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
            autoComplete="new-password"
            minLength={12}
            maxLength={128}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />
          <small>Use at least 12 characters.</small>
        </label>
        {error && <p className="error" role="alert">{error}</p>}
        <button className="button" type="submit" disabled={submitting}>
          {submitting ? "Creating account..." : "Sign up"}
        </button>
      </form>
      <p className="auth-switch">
        Already have an account? <Link to="/login">Log in</Link>
      </p>
    </section>
  );
}
