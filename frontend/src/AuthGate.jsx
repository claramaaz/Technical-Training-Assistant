import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { ADMIN_PAGES } from "./admin/adminPages.js";
import ErrorBoundary from "./ErrorBoundary.jsx";
import { LogoMark } from "./Logo.jsx";
import Landing from "./public/Landing.jsx";
import Login from "./public/Login.jsx";
import Skeleton from "./Skeleton.jsx";
import TopNav from "./TopNav.jsx";
import useHashRoute, { navigate } from "./useHashRoute.js";

// Downloaded only when needed: a visitor of the landing page does not load the chat, and a Learner
// never loads the admin pages. The login page starts loading the chat while the user is typing.
const loadChat = () => import("./chat/ChatPage.jsx");
const ChatPage = lazy(loadChat);
const AdminArea = lazy(() => import("./admin/AdminArea.jsx"));
const prefetchChat = () => { loadChat().catch(() => {}); }; // a failure is shown when the page is opened

// Which screens a visitor sees (P7-35, P7-36; FR-004, UC-05, BR-003).
//   logged out   landing page (#/) and the ONE login page (#/login)
//   Learner      the chat only (P7-56)
//   Admin        the chat, and the admin pages in the top navigation
// Everyone arrives on the chat after logging in.
// The login token lives in an httpOnly cookie set by the server: this code never sees it. Whether the
// user is logged in is asked to the server (GET /me). Hiding screens here is only for convenience:
// the server refuses every protected request on its own (401 / 403), whatever this page shows.
export default function AuthGate() {
  const route = useHashRoute();
  // session: undefined = still asking the server, null = logged out, {email, role} = logged in
  const [session, setSession] = useState(undefined);
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let cancelled = false;
    fetch("/me")
      .then((r) => (r.ok ? r.json() : null))
      .catch(() => null)
      .then((user) => !cancelled && setSession(user));
    return () => {
      cancelled = true;
    };
  }, []);

  const onLoginPage = session === null && route === "/login";
  useEffect(() => {
    if (onLoginPage) prefetchChat();
  }, [onLoginPage]);

  async function logout() {
    await fetch("/logout", { method: "POST" }).catch(() => {});
    setNotice("");
    setSession(null);
    navigate("/");
  }

  // useCallback: the same function on every render, so the pages do not re-check access each time.
  const sessionExpired = useCallback(() => {
    setNotice("Your session has ended. Please log in again.");
    setSession(null);
    navigate("/login");
  }, []);

  if (session === undefined) {
    return (
      <p className="app-loading" role="status">
        <LogoMark size={28} /> Loading…
      </p>
    );
  }

  if (session === null) {
    if (route !== "/login") return <Landing />;
    return (
      <Login
        notice={notice}
        onLoggedIn={(user) => {
          setNotice("");
          setSession(user);
          navigate("/");
        }}
      />
    );
  }

  return <Shell route={route} session={session} onLogout={logout} onSessionExpired={sessionExpired} />;
}

function Shell({ route, session, onLogout, onSessionExpired }) {
  const admin = session.role === "admin";
  const adminRoute = route.startsWith("/admin");
  const inChat = !admin || !adminRoute;

  // Once opened, the chat stays mounted (hidden) behind the admin pages: the conversation is not
  // lost, and an answer can arrive while the Admin looks at another page.
  const chatOpened = useRef(false);
  if (inChat) chatOpened.current = true;

  useEffect(() => {
    if (admin && route === "/admin") navigate("/admin/sources");
    if (!inChat) window.scrollTo(0, 0); // a new page starts at its top; the chat keeps its own place
  }, [admin, inChat, route]);

  const links = admin
    ? [
        { path: "/chat", title: "Chat", main: true, active: inChat, prefetch: prefetchChat },
        ...ADMIN_PAGES.map((p) => ({
          path: p.path, title: p.title, active: route === p.path, prefetch: () => { p.load?.().catch(() => {}); },
        })),
      ]
    : [];

  return (
    <div className={`shell ${admin ? "shell-admin" : ""}`}>
      <TopNav links={links} session={session} onLogout={onLogout} />
      {!admin && adminRoute && (
        <p className="notice notice-error learner-note" role="alert">
          The admin pages are only for Admin accounts.
        </p>
      )}
      <main>
        {chatOpened.current && (
          <div hidden={!inChat}>
            <ErrorBoundary>
              <Suspense fallback={<div className="page-wait"><Skeleton rows={2} label="Opening the chat…" /></div>}>
                <ChatPage visible={inChat} onSessionExpired={onSessionExpired} />
              </Suspense>
            </ErrorBoundary>
          </div>
        )}
        {!inChat && (
          <ErrorBoundary key={route}>
            <Suspense fallback={<div className="page-wait"><Skeleton label="Opening the page…" /></div>}>
              <AdminArea route={route} onSessionExpired={onSessionExpired} />
            </Suspense>
          </ErrorBoundary>
        )}
      </main>
    </div>
  );
}
