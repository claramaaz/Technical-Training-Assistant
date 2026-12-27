import { useState } from "react";
import { api } from "../api.js";
import AuthCard, { SubmitButton } from "./AuthCard.jsx";

// "Forgot password": the answer is the same whether the account exists or not (UC-05 A1).
export function ForgotPassword() {
  const [email, setEmail] = useState("");
  const [state, setState] = useState("idle"); // idle | busy | sent
  const [error, setError] = useState("");

  async function onSubmit(event) {
    event.preventDefault();
    setError("");
    setState("busy");
    try {
      await api("/password/forgot", { method: "POST", json: { email: email.trim() } });
      setState("sent");
    } catch (err) {
      setError(err.message);
      setState("idle");
    }
  }

  if (state === "sent") {
    return (
      <AuthCard title="Check your email" sub="The link works once, for 30 minutes.">
        <p role="status">
          If <strong>{email.trim()}</strong> has a FlightWise account, a link to choose a new password is on its way.
          Look in the spam folder too.
        </p>
        <p className="login-foot"><a href="#/login">Back to login</a></p>
      </AuthCard>
    );
  }
  return (
    <AuthCard title="Forgot your password?" sub="We will email you a link to choose a new one.">
      <form onSubmit={onSubmit} className="login-form">
        <label className="field">
          Email
          <input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required />
        </label>
        {error && <p className="notice notice-error" role="alert">{error}</p>}
        <SubmitButton busy={state === "busy"} busyText="Sending…">Send the link</SubmitButton>
      </form>
      <p className="login-foot"><a href="#/login">Back to login</a></p>
    </AuthCard>
  );
}

// Opened from the email: #/reset/<token>.
export function ResetPassword({ token, onDone }) {
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function onSubmit(event) {
    event.preventDefault();
    if (password !== again) return setError("The two passwords are different.");
    setError("");
    setBusy(true);
    try {
      await api("/password/reset", { method: "POST", json: { token, new_password: password } });
      onDone();
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <AuthCard title="Choose a new password" sub="Every device that is logged in will be logged out.">
      <form onSubmit={onSubmit} className="login-form">
        <NewPasswordFields password={password} setPassword={setPassword} again={again} setAgain={setAgain} />
        {error && <p className="notice notice-error" role="alert">{error}</p>}
        <SubmitButton busy={busy} busyText="Saving…">Save the new password</SubmitButton>
      </form>
      <p className="login-foot"><a href="#/forgot">Ask for a new link</a></p>
    </AuthCard>
  );
}

export function NewPasswordFields({ password, setPassword, again, setAgain }) {
  return (
    <>
      <label className="field">
        New password
        <input type="password" autoComplete="new-password" minLength={8} maxLength={72} value={password}
          onChange={(e) => setPassword(e.target.value)} required />
        <span className="field-hint">8 characters or more. A few unrelated words are easy to remember and hard to guess.</span>
      </label>
      <label className="field">
        New password again
        <input type="password" autoComplete="new-password" maxLength={72} value={again} onChange={(e) => setAgain(e.target.value)} required />
      </label>
    </>
  );
}
