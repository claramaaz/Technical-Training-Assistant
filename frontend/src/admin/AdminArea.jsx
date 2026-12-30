import { lazy, Suspense, useEffect, useState } from "react";
import Skeleton from "../Skeleton.jsx";
import { ADMIN_PAGES, pageOf } from "./adminPages.js";
import PageHead from "./PageHead.jsx";
import "./admin.css";

const PAGES = Object.fromEntries(ADMIN_PAGES.filter((p) => p.load).map((p) => [p.path, lazy(p.load)]));

// The admin screens (P7-36). Their links are shown by AuthGate only to Admin accounts, but that is a
// convenience: before showing anything, this component asks the SERVER (GET /admin/ping, P7-35).
// A 403 shows "Admin role required" and a 401 sends back to the login page, whatever the browser
// believes the role is (BR-003).
export default function AdminArea({ route, onSessionExpired }) {
  const [access, setAccess] = useState("checking"); // checking | allowed | forbidden | error

  useEffect(() => {
    let cancelled = false;
    fetch("/admin/ping")
      .then((r) => {
        if (cancelled) return;
        if (r.status === 401) onSessionExpired?.();
        else setAccess(r.ok ? "allowed" : r.status === 403 ? "forbidden" : "error");
      })
      .catch(() => !cancelled && setAccess("error"));
    return () => {
      cancelled = true;
    };
  }, [onSessionExpired]);

  if (access === "checking") return <Waiting label="Checking access…" />;
  if (access === "forbidden")
    return <p className="admin-status notice notice-error" role="alert">Admin role required. This account can only use the chat.</p>;
  if (access === "error")
    return (
      <p className="admin-status notice notice-error" role="alert">
        Could not reach the server. Check your connection and try again.
      </p>
    );

  const page = pageOf(route);
  if (!page) return <p className="admin-status">This page does not exist. Choose a page in the menu.</p>;
  const Page = PAGES[page.path];
  if (!Page) return <AdminPage page={page} />;
  return (
    <Suspense fallback={<Waiting label={`Opening ${page.title}…`} />}>
      <div className="page-enter" key={page.path}>
        <Page page={page} arg={route.slice(page.path.length + 1)} onSessionExpired={onSessionExpired} />
      </div>
    </Suspense>
  );
}

function Waiting({ label }) {
  return <div className="admin-page"><Skeleton label={label} /></div>;
}

function AdminPage({ page }) {
  return (
    <section className="admin-page">
      <PageHead page={page} />
      <div className="admin-empty" role="status">
        <strong>Not built yet.</strong> {page.empty}
      </div>
      <h2 className="admin-subtitle">What you will be able to do here</h2>
      <ul className="admin-list">
        {page.willDo.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
      <p className="admin-req">Requirements: {page.requirement}</p>
    </section>
  );
}
