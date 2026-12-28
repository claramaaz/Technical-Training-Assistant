import { LogoMark } from "../Logo.jsx";
import ThemeToggle from "../ThemeToggle.jsx";
import "./public.css";

// The frame of the pages of a visitor who is not logged in: login, forgotten password, new password.
export default function AuthCard({ title, sub, children }) {
  return (
    <div className="login-wrap">
      <div className="login-theme">
        <ThemeToggle />
      </div>
      <main className="login-card">
        <a href="#/" className="login-logo" aria-label="FlightWise home">
          <LogoMark size={40} />
        </a>
        <h1>{title}</h1>
        <p className="login-sub">{sub}</p>
        {children}
      </main>
    </div>
  );
}

export function SubmitButton({ busy, busyText, children }) {
  return (
    <button type="submit" className="btn login-submit" disabled={busy}>
      {busy && <span className="spinner" aria-hidden="true" />}
      {busy ? busyText : children}
    </button>
  );
}
