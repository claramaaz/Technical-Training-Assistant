import { useState } from "react";
import AuthCard, { SubmitButton } from "./AuthCard.jsx";

// The ONE login page (P7-35; FR-004, UC-05). The role comes from the account, never from the page:
// there is no "log in as admin" choice and no sign-up (an open sign-up would let anyone become Admin).
// With two-step login on, the server answers the password with a short token, and this page asks for
// the code of the authenticator app (or a recovery code).
export default function Login({ notice, onLoggedIn }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mfaToken, setMfaToken] = useState(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function send(path, json, refused) {
    setError("");
    setBusy(true);
    try {
      const response = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(json),
      });
      const body = await response.json().catch(() => ({}));
      if (response.ok) return body;
      setError(refused(response.status, body.detail));
    } catch {
      setError("Could not reach the server. Check your connection and try again.");
    } finally {
      setBusy(false);
    }
    return null;
  }

  const failure = (status, detail) =>
    typeof detail === "string" ? detail : `The server answered with an error (${status}).`;

  async function onPassword(event) {
    event.preventDefault();
    const body = await send("/login", { email: email.trim(), password }, (status, detail) =>
      status === 401 || status === 422 ? "Wrong email or password." : failure(status, detail)); // UC-05 A1: generic
    if (!body) return;
    setPassword("");
    if (body.mfa_required) setMfaToken(body.mfa_token);
    else onLoggedIn();
  }

  async function onCode(event) {
    event.preventDefault();
    const body = await send("/login/mfa", { mfa_token: mfaToken, code: code.trim() }, (status, detail) => {
      if (status === 401) setMfaToken(null); // too slow: the password is asked again
      return status === 422 ? "Enter the 6 digits, or a recovery code." : failure(status, detail);
    });
    setCode("");
    if (body) onLoggedIn();
  }

  if (mfaToken) {
    return (
      <AuthCard title="Enter your code" sub="Two-step login is on for this account.">
        <form onSubmit={onCode} className="login-form">
          <label className="field">
            Code
            <input key="code" className="code-input" autoComplete="one-time-code" autoCapitalize="off" spellCheck={false}
              maxLength={20} value={code} onChange={(e) => setCode(e.target.value)} autoFocus required />
            <span className="field-hint">The 6 digits in your authenticator app, or one of your recovery codes.</span>
          </label>
          {error && <p className="notice notice-error" role="alert">{error}</p>}
          <SubmitButton busy={busy} busyText="Checking…">Continue</SubmitButton>
        </form>
        <p className="login-foot">
          <button type="button" className="btn-text" onClick={() => { setMfaToken(null); setError(""); }}>Use another account</button>
        </p>
      </AuthCard>
    );
  }

  return (
    <AuthCard title="Log in to FlightWise" sub="Technical Training Assistant">
      {notice && <p className="notice notice-info" role="status">{notice}</p>}
      <form onSubmit={onPassword} className="login-form">
        <label className="field">
          Email
          <input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required />
        </label>
        <label className="field">
          Password
          <input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </label>
        {error && <p className="notice notice-error" role="alert">{error}</p>}
        <SubmitButton busy={busy} busyText="Logging in…">Log in</SubmitButton>
      </form>
      <p className="login-foot"><a href="#/forgot">Forgot your password?</a></p>
      <p className="login-foot">No account? Ask your instructor to create one.</p>
    </AuthCard>
  );
}
