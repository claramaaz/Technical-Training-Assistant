import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { ADMIN_PAGES, pageOf } from "./admin/adminPages.js";
import ErrorBoundary from "./ErrorBoundary.jsx";
import Launch from "./Launch.jsx";
import Landing from "./public/Landing.jsx";
import Login from "./public/Login.jsx";
import { ForgotPassword, ResetPassword } from "./public/PasswordPages.jsx";
import Skeleton from "./Skeleton.jsx";
import TopNav from "./TopNav.jsx";
import useHashRoute, { navigate } from "./useHashRoute.js";

// Downloaded only when needed: a visitor of the landing page does not load the chat, and a Learner
// never loads the admin pages. The login page starts loading the chat while the user is typing.
const loadChat = () => import("./chat/ChatPage.jsx");
const ChatPage = lazy(loadChat);
const AdminArea = lazy(() => import("./admin/AdminArea.jsx"));
const loadProfile = () => import("./profile/ProfilePage.jsx");
const ProfilePage = lazy(loadProfile);
const DocumentsPage = lazy(() => import("./documents/DocumentsPage.jsx"));
const prefetchChat = () => { loadChat().catch(() => {}); }; // a failure is shown when the page is opened

// Which screens a visitor sees (P7-35, P7-36; FR-004, UC-05, BR-003).
//   anyone       forgotten password (#/forgot) and the link of the email (#/reset/<token>)
//   logged out   landing page (#/) and the ONE login page (#/login)
//   Learner      the chat only (P7-56), and the documents page opened from it (#/documents)
//   Admin        the chat, and the admin pages in the top navigation
// Everyone logged in has the profile page (#/profile): picture, theme, password, two-step login, log out.
// Everyone arrives on the chat after logging in.
// The login token lives in an httpOnly cookie set by the server: this code never sees it. Whether the
// user is logged in is asked to the server (GET /me/profile). Hiding screens here is only for convenience:
// the server refuses every protected request on its own (401 / 403), whatever this page shows.
export default function AuthGate() {
  const route = useHashRoute();
  // session: undefined = still asking the server, null = logged out, GET /me/profile = logged in
  const [session, setSession] = useState(undefined);
  const [notice, setNotice] = useState("");

  // Asked at the start, after a login, and after a change on the profile page.
  const loadSession = useCallback(async () => {
    try {
      const response = await fetch("/me/profile");
      if (response.ok) {
        const profile = await response.json();
        // The launch screen stays until the chat can be drawn, instead of an empty page in between.
        if (["/", "/chat"].includes(window.location.hash.slice(1) || "/")) await loadChat().catch(() => {});
        setSession(profile);
      }
      else if (response.status === 401) setSession(null);
      else setSession((s) => s ?? null); // a server error does not log out somebody who is in
    } catch {
      setSession((s) => s ?? null);
    }
  }, []);
  useEffect(() => { loadSession(); }, [loadSession]);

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

  function backToLogin(message) {
    setNotice(message);
    setSession(null);
    navigate("/login");
  }

  // useCallback: the same function on every render, so the pages do not re-check access each time.
  const sessionExpired = useCallback(() => {
    setNotice("Your session has ended. Please log in again.");
    setSession(null);
    navigate("/login");
  }, []);

  if (route.startsWith("/reset/")) {
    return (
      <ResetPassword token={route.slice("/reset/".length)}
        onDone={() => backToLogin("Your password was changed. Log in with the new one.")} />
    );
  }
  if (route === "/forgot") return <ForgotPassword />;

  if (session === undefined) {
    return <Launch />;
  }

  if (session === null) {
    if (route !== "/login") return <Landing />;
    return (
      <Login
        notice={notice}
        onLoggedIn={async () => {
          setNotice("");
          await loadSession();
          navigate("/");
        }}
      />
    );
  }

  return (
    <Shell route={route} session={session} onChange={loadSession} onLogout={logout} onSessionExpired={sessionExpired}
      onLoggedOutEverywhere={() => backToLogin("You were logged out on every device.")} />
  );
}

function Shell({ route, session, onChange, onLogout, onLoggedOutEverywhere, onSessionExpired }) {
  const admin = session.role === "admin";
  const adminRoute = route.startsWith("/admin");
  const inProfile = route === "/profile";
  const inDocuments = route === "/documents";
  const inChat = !inProfile && !inDocuments && (!admin || !adminRoute);

  // Once opened, the chat stays mounted (hidden) behind the admin pages: the conversation is not
  // lost, and an answer can arrive while the Admin looks at another page.
  const chatOpened = useRef(false);
  if (inChat) chatOpened.current = true;

  useEffect(() => {
    if (admin && route === "/admin") navigate("/admin/sources");
    if (!inChat) window.scrollTo(0, 0); // a new page starts at its top; the chat keeps its own place
  }, [admin, inChat, route]);

  // Where the chat puts its buttons in the header of a small screen (an element, once it is there).
  const [actions, setActions] = useState(null);

  const learnerLinks = [
    { path: "/chat", title: "Chat", main: true, active: inChat, prefetch: prefetchChat },
    { path: "/documents", title: "Documents", active: inDocuments },
  ];
  const links = admin
    ? [
        ...learnerLinks,
        ...ADMIN_PAGES.map((p) => ({
          path: p.path, title: p.title, admin: true, active: pageOf(route) === p, prefetch: () => { p.load?.().catch(() => {}); },
        })),
      ]
    : [];

  return (
    <div className={`shell ${admin ? "shell-admin" : ""}`}>
      <TopNav links={links} menu={admin ? links : learnerLinks} actionsRef={setActions} session={session} profile={{ active: inProfile, prefetch: () => { loadProfile().catch(() => {}); } }} />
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
                <ChatPage visible={inChat} actions={actions} onSessionExpired={onSessionExpired} />
              </Suspense>
            </ErrorBoundary>
          </div>
        )}
        {inProfile && (
          <ErrorBoundary>
            <Suspense fallback={<div className="page-wait"><Skeleton label="Opening your profile…" /></div>}>
              <ProfilePage session={session} onChange={onChange} onLogout={onLogout}
                onLoggedOutEverywhere={onLoggedOutEverywhere} onSessionExpired={onSessionExpired} />
            </Suspense>
          </ErrorBoundary>
        )}
        {inDocuments && (
          <ErrorBoundary>
            <Suspense fallback={<div className="page-wait"><Skeleton label="Opening the documents…" /></div>}>
              <DocumentsPage admin={admin} onSessionExpired={onSessionExpired} />
            </Suspense>
          </ErrorBoundary>
        )}
        {!inChat && !inProfile && !inDocuments && (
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
