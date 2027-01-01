import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { ApiError, login } from "../api/client";
import { apiMessage } from "../api/errors";
import { queryClient } from "../api/queries";
import { Example } from "../start/Example";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { Notice } from "../ui/States";
import { ThemeToggle } from "../ui/ThemeToggle";

const DEMO = { username: "demo", password: "demo-pass-123" };

export default function LoginPage() {
  const navigate = useNavigate();
  const from = (useLocation().state as { from?: string } | null)?.from ?? "/";
  const [username, setUsername] = useState(DEMO.username);
  const [password, setPassword] = useState(DEMO.password);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState(() =>
    new URLSearchParams(window.location.search).has("expired")
      ? "Your session expired. Please sign in again."
      : "",
  );

  useEffect(() => {
    document.title = "HaulRank: which load should this truck take?";
  }, []);

  async function signIn(user: string, pass: string) {
    setError("");
    setPending(true);
    try {
      await login(user, pass);
      queryClient.clear();
      navigate(from);
    } catch (err) {
      console.error("[HaulRank] login failed", err);
      setError(
        err instanceof ApiError && err.status === 401 ? "Wrong username or password." : apiMessage(err),
      );
      setPending(false);
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void signIn(username, password);
  }

  return (
    <main className="start">
      <header className="start-head">
        <span className="brand">HaulRank</span>
        <ThemeToggle />
      </header>
      {error && <Notice bad>{error}</Notice>}
      <div className="start-grid">
        <div className="start-intro">
          <h1>Which load should this truck take?</h1>
          <p>
            A small trucking company has to pick the load that leaves the most money after fuel, the empty miles to collect
            it and the driver's limited hours. The biggest pay cheque is often the wrong pick.
          </p>
          <p>HaulRank ranks the loads, shows why, and follows the chosen one until it is delivered.</p>
          <Button variant="primary" disabled={pending} onClick={() => signIn(DEMO.username, DEMO.password)}>
            {pending ? "Signing in…" : "Open the demo"}
          </Button>
          <p className="muted">
            {pending ? "The first visit can take up to a minute while the server wakes." : "No sign-up and nothing to type."}
          </p>
          <details>
            <summary>Sign in with an account</summary>
            <form onSubmit={onSubmit}>
              <Field label="Username">
                <input autoComplete="username" required value={username} onChange={(e) => setUsername(e.target.value)} />
              </Field>
              <Field label="Password">
                <input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
              </Field>
              <Button type="submit" disabled={pending}>
                Sign in
              </Button>
            </form>
          </details>
        </div>
        <Example />
      </div>
    </main>
  );
}
