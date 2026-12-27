import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import Avatar from "../Avatar.jsx";
import { NewPasswordFields } from "../public/PasswordPages.jsx";
import { toggleTheme, useTheme } from "../theme.js";
import { toast } from "../toast.js";
import TwoStep from "./TwoStep.jsx";
import "./profile.css";

const date = (iso) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" });

// Everything about the user's own account: picture and name, theme, password, two-step login, sessions.
//   session   GET /me/profile; onChange() reads it again after a change
export default function ProfilePage({ session, onChange, onLogout, onLoggedOutEverywhere, onSessionExpired }) {
  // Another device may have changed the account since this page was loaded.
  useEffect(() => { onChange(); }, [onChange]);
  const call = (path, options) => api(path, { ...options, onSessionExpired });
  const shared = { session, call, onChange };
  return (
    <div className="profile page-enter">
      <h1>Your profile</h1>
      <Identity {...shared} />
      <Appearance />
      <Password {...shared} />
      <TwoStep {...shared} />
      <Sessions call={call} onLogout={onLogout} onLoggedOutEverywhere={onLoggedOutEverywhere} />
    </div>
  );
}

function Identity({ session, call, onChange }) {
  const file = useRef(null);
  const [name, setName] = useState(session.name || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function run(action, done) {
    setBusy(true);
    setError("");
    try {
      await action();
      await onChange();
      toast(done, { kind: "good", id: "profile" });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  function onFile(event) {
    const picture = event.target.files[0];
    event.target.value = ""; // the same file can be chosen again
    if (!picture) return;
    const form = new FormData();
    form.append("file", picture);
    run(() => call("/me/avatar", { method: "PUT", form }), "Picture saved.");
  }

  return (
    <section className="card" aria-labelledby="p-identity">
      <h2 id="p-identity" className="visually-hidden">Picture and name</h2>
      <div className="identity">
        <Avatar session={session} size={88} />
        <div className="identity-text">
          <p className="identity-name">{session.name || session.email}</p>
          <p className="muted">{session.name && <>{session.email} · </>}{session.role === "admin" ? "Admin" : "Learner"} · since {date(session.created_at)}</p>
          <div className="row">
            <input ref={file} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={onFile} />
            <button type="button" className="btn btn-quiet btn-small" disabled={busy} onClick={() => file.current.click()}>
              {session.avatar_version ? "Change picture" : "Add a picture"}
            </button>
            {session.avatar_version && (
              <button type="button" className="btn-text" disabled={busy}
                onClick={() => run(() => call("/me/avatar", { method: "DELETE" }), "Picture removed.")}>Remove</button>
            )}
          </div>
        </div>
      </div>
      <form className="inline-form" onSubmit={(e) => {
        e.preventDefault();
        run(() => call("/me/profile", { method: "PATCH", json: { name } }), "Name saved.");
      }}>
        <label className="field">
          Name
          <input value={name} maxLength={60} autoComplete="name" onChange={(e) => setName(e.target.value)} />
        </label>
        <button type="submit" className="btn" disabled={busy || name.trim() === (session.name || "")}>Save</button>
      </form>
      {error && <p className="notice notice-error" role="alert">{error}</p>}
    </section>
  );
}

function Appearance() {
  const theme = useTheme();
  return (
    <section className="card card-row" aria-labelledby="p-theme">
      <div>
        <h2 id="p-theme">Appearance</h2>
        <p className="muted">Remembered in this browser.</p>
      </div>
      <div className="segmented">
        {["light", "dark"].map((t) => (
          <button key={t} type="button" aria-pressed={theme === t} onClick={() => theme !== t && toggleTheme()}>
            {t === "light" ? "Light" : "Dark"}
          </button>
        ))}
      </div>
    </section>
  );
}

function Password({ session, call, onChange }) {
  const [open, setOpen] = useState(false);
  const [current, setCurrent] = useState("");
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  function close() {
    setOpen(false);
    setCurrent(""); setPassword(""); setAgain(""); setError("");
  }

  async function onSubmit(event) {
    event.preventDefault();
    if (password !== again) return setError("The two new passwords are different.");
    setBusy(true);
    setError("");
    try {
      await call("/me/password", { method: "POST", json: { current_password: current, new_password: password } });
      close();
      await onChange();
      toast("Password changed. Your other devices were logged out.", { kind: "good", id: "profile" });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-labelledby="p-password">
      <div className="card-row">
        <div>
          <h2 id="p-password">Password</h2>
          <p className="muted">{session.password_changed_at ? `Last changed on ${date(session.password_changed_at)}.` : "Never changed since the account was created."}</p>
        </div>
        {!open && <button type="button" className="btn btn-quiet" onClick={() => setOpen(true)}>Change password</button>}
      </div>
      {open && (
        <form className="stack" onSubmit={onSubmit}>
          <input type="email" autoComplete="username" value={session.email} readOnly hidden />
          <label className="field">
            Current password
            <input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} autoFocus required />
            <a className="field-hint" href="#/forgot">I forgot it: email me a link</a>
          </label>
          <NewPasswordFields password={password} setPassword={setPassword} again={again} setAgain={setAgain} />
          {error && <p className="notice notice-error" role="alert">{error}</p>}
          <div className="row">
            <button type="submit" className="btn" disabled={busy}>{busy ? "Saving…" : "Save the new password"}</button>
            <button type="button" className="btn btn-quiet" onClick={close}>Cancel</button>
          </div>
        </form>
      )}
    </section>
  );
}

function Sessions({ call, onLogout, onLoggedOutEverywhere }) {
  const [error, setError] = useState("");
  async function everywhere() {
    try {
      await call("/me/logout-everywhere", { method: "POST" });
      onLoggedOutEverywhere();
    } catch (err) {
      setError(err.message);
    }
  }
  return (
    <section className="card" aria-labelledby="p-sessions">
      <h2 id="p-sessions">Log out</h2>
      <p className="muted">Used a shared computer? Log out everywhere ends the session on every device, this one included.</p>
      <div className="row">
        <button type="button" className="btn" onClick={onLogout}>Log out</button>
        <button type="button" className="btn btn-quiet" onClick={everywhere}>Log out everywhere</button>
      </div>
      {error && <p className="notice notice-error" role="alert">{error}</p>}
    </section>
  );
}
