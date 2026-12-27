import { useState } from "react";
import { toast } from "../toast.js";

// Two-step login (backend/account.py, /me/mfa/*).
//   view: null (status) | "password" -> "scan" -> "codes" to turn it on
//         "off" and "renew" ask for the password and a code
export default function TwoStep({ session, call, onChange }) {
  const [view, setView] = useState(null);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [setup, setSetup] = useState(null); // { secret, qr }
  const [codes, setCodes] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const on = Boolean(session.mfa_enabled_at);

  function show(next) {
    setView(next);
    setPassword(""); setCode(""); setError("");
  }

  // Sends the form of the current view; then() gets the answer.
  const submit = (path, json, then) => async (event) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await then(await call(path, { method: "POST", json }));
    } catch (err) {
      setError(err.message);
      setCode("");
    } finally {
      setBusy(false);
    }
  };
  const showCodes = async (body) => {
    setCodes(body.recovery_codes);
    show("codes");
    await onChange();
  };

  const passwordField = (
    <label className="field">
      Current password
      <input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} autoFocus required />
    </label>
  );
  const codeField = (hint) => (
    <label className="field">
      Code
      <input className="code-input" autoComplete="one-time-code" autoCapitalize="off" spellCheck={false} minLength={6} maxLength={20}
        value={code} onChange={(e) => setCode(e.target.value)} required />
      <span className="field-hint">{hint}</span>
    </label>
  );
  const footer = (label) => (
    <>
      {error && <p className="notice notice-error" role="alert">{error}</p>}
      <div className="row">
        <button type="submit" className="btn" disabled={busy}>{label}</button>
        <button type="button" className="btn btn-quiet" onClick={() => show(null)}>Cancel</button>
      </div>
    </>
  );

  return (
    <section className="card" aria-labelledby="p-mfa">
      <div className="card-row">
        <div>
          <h2 id="p-mfa">Two-step login <span className={`state ${on ? "state-on" : ""}`}>{on ? "On" : "Off"}</span></h2>
          <p className="muted">
            {on ? `A code from your phone is asked at each login. ${session.recovery_codes_left} recovery codes left.`
              : "Ask for a code from your phone as well as your password (also called MFA)."}
          </p>
        </div>
        {!view && !on && <button type="button" className="btn btn-quiet" onClick={() => show("password")}>Turn on</button>}
      </div>
      {!view && on && (
        <div className="row">
          <button type="button" className="btn btn-quiet btn-small" onClick={() => show("renew")}>New recovery codes</button>
          <button type="button" className="btn btn-quiet btn-small" onClick={() => show("off")}>Turn off</button>
        </div>
      )}

      {view === "password" && (
        <form className="stack" onSubmit={submit("/me/mfa/setup", { password }, (body) => { setSetup(body); show("scan"); })}>
          {passwordField}
          {footer("Continue")}
        </form>
      )}
      {view === "scan" && (
        <form className="stack" onSubmit={submit("/me/mfa/enable", { code }, showCodes)}>
          <p>Scan this with an authenticator app (Google Authenticator, Microsoft Authenticator, 1Password…).</p>
          <img className="qr" src={setup.qr} alt="QR code for your authenticator app" />
          <p className="muted">Cannot scan it? Type this key in the app: <code className="secret">{setup.secret.match(/.{1,4}/g).join(" ")}</code></p>
          {codeField("The 6 digits the app shows now.")}
          {footer("Turn on")}
        </form>
      )}
      {view === "codes" && (
        <div className="stack">
          <p className="notice notice-warning"><strong>Save these recovery codes now.</strong> They are shown only once. Each one replaces the phone code one time, if you lose your phone.</p>
          <ul className="codes">{codes.map((c) => <li key={c}>{c}</li>)}</ul>
          <div className="row">
            <button type="button" className="btn btn-quiet" onClick={() => navigator.clipboard.writeText(codes.join("\n"))
              .then(() => toast("Codes copied.", { kind: "good", id: "profile" }), () => toast("Could not copy. Write them down.", { kind: "error", id: "profile" }))}>Copy</button>
            <button type="button" className="btn" onClick={() => { setCodes([]); setSetup(null); show(null); }}>I saved them</button>
          </div>
        </div>
      )}
      {view === "renew" && (
        <form className="stack" onSubmit={submit("/me/mfa/recovery-codes", { password, code }, showCodes)}>
          <p>Your old recovery codes will stop working.</p>
          {passwordField}
          {codeField("From your app, or a recovery code.")}
          {footer("Make new codes")}
        </form>
      )}
      {view === "off" && (
        <form className="stack" onSubmit={submit("/me/mfa/disable", { password, code }, async () => {
          show(null);
          await onChange();
          toast("Two-step login is off.", { id: "profile" });
        })}>
          <p>Your account will be protected by the password alone.</p>
          {passwordField}
          {codeField("From your app, or a recovery code.")}
          {footer("Turn off")}
        </form>
      )}
    </section>
  );
}
