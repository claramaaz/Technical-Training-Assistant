import { useEffect, useLayoutEffect, useRef, useState } from "react";
import Avatar from "./Avatar.jsx";
import { Wordmark } from "./Logo.jsx";

// The top navigation of every logged-in screen. Transparent at the top of a page; once the page is
// scrolled it turns to blurred glass, so the text passing under it does not mix with the links.
//   links  [{ path, title, active, main?, prefetch? }]; main = the page to use first (the chat), shown
//          with an icon and a stronger colour. Empty for a Learner (the chat is their only page)
//   profile  { active, prefetch } of the profile page, opened with the picture on the right: the theme,
//            the password and "log out" are there
//   menu     the same kind of list, for the menu of a small screen (also for a Learner)
//   actionsRef  receives the element where the open page puts its own buttons (the chat: ChatHistory.jsx)
// Below 1000px the links are in a menu opened by the button on the left: every page is seen at once,
// and the header stays one row high.
export default function TopNav({ links, menu, session, profile, actionsRef }) {
  const [scrolled, setScrolled] = useState(false);
  const list = useRef(null);
  const current = links.find((l) => l.active)?.path;

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  // The highlight slides to the current page's link: its place is measured, also when the font
  // arrives or the window changes size.
  useLayoutEffect(() => {
    const ul = list.current;
    if (!ul) return undefined;
    const link = ul.querySelector('[aria-current="page"]');
    const place = () => {
      ul.style.setProperty("--pill-x", `${link?.offsetLeft ?? 0}px`);
      ul.style.setProperty("--pill-w", `${link?.offsetWidth ?? 0}px`);
    };
    place();
    link?.scrollIntoView({ block: "nearest", inline: "nearest" });
    const observer = new ResizeObserver(place);
    observer.observe(ul);
    if (link) observer.observe(link);
    return () => observer.disconnect();
  }, [current]);

  return (
    <header className={`top-nav ${scrolled ? "top-nav-scrolled" : ""}`}>
      <NavMenu links={menu} session={session} profile={profile} />
      <a href="#/" className="app-home" aria-label="FlightWise, open the chat">
        <Wordmark size={26} subtitle={links.length === 0} />
      </a>
      {links.length > 0 && (
        <nav aria-label="Main menu">
          <ul ref={list}>
            {links.map((l) => (
              <li key={l.path}>
                <a
                  href={`#${l.path}`}
                  className={l.main ? "nav-main" : undefined}
                  aria-current={l.active ? "page" : undefined}
                  onPointerEnter={l.prefetch}
                  onFocus={l.prefetch}
                >
                  {l.main && <ChatIcon />}
                  <span className="nav-text">{l.title}</span>
                </a>
              </li>
            ))}
          </ul>
        </nav>
      )}
      <div className="top-end">
      <div className="top-actions" ref={actionsRef} />
      <a href="#/profile" className="profile-link" aria-label="Your profile" title={session.name || session.email}
        aria-current={profile.active ? "page" : undefined} onPointerEnter={profile.prefetch} onFocus={profile.prefetch}>
        <Avatar session={session} />
      </a>
      </div>
    </header>
  );
}

// The menu of a small screen: a dialog (Escape, the back gesture of Android and focus work).
function NavMenu({ links, session, profile }) {
  const dialog = useRef(null);
  const close = () => dialog.current?.close();

  useEffect(() => {
    window.addEventListener("hashchange", close); // also the back button of the browser
    return () => window.removeEventListener("hashchange", close);
  }, []);

  const item = (l) => (
    <li key={l.path}>
      <a href={`#${l.path}`} aria-current={l.active ? "page" : undefined} onClick={close}>
        <PageIcon path={l.path} />
        <span className="menu-text">{l.title}</span>
      </a>
    </li>
  );
  const adminLinks = links.filter((l) => l.admin);
  return (
    <>
      <button type="button" className="icon-btn menu-btn" aria-label="Menu" aria-haspopup="dialog" onClick={() => dialog.current.showModal()}>
        <Icon><path d="M4 7h16M4 12h16M4 17h16" /></Icon>
      </button>
      <dialog ref={dialog} className="drawer drawer-left" aria-label="Menu" onClick={(e) => e.target === dialog.current && close()}>
        <div className="drawer-inner">
          <div className="drawer-head">
            <Wordmark size={26} subtitle={false} />
            <button type="button" className="icon-btn" onClick={close} aria-label="Close the menu"><CloseIcon /></button>
          </div>
          <nav aria-label="Pages" className="menu-links">
            <ul>{links.filter((l) => !l.admin).map(item)}</ul>
            {adminLinks.length > 0 && (
              <>
                <h2>Admin</h2>
                <ul>{adminLinks.map(item)}</ul>
              </>
            )}
            <ul className="menu-profile">
              <li>
                <a href="#/profile" aria-current={profile.active ? "page" : undefined} onClick={close}>
                  <Avatar session={session} size={32} />
                  <span className="menu-text">{session.name || session.email}<small>Profile, theme, log out</small></span>
                </a>
              </li>
            </ul>
          </nav>
        </div>
      </dialog>
    </>
  );
}

export function Icon({ children, size = 22 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{children}</svg>
  );
}
export const CloseIcon = () => <Icon><path d="M6 6l12 12M18 6L6 18" /></Icon>;

const PAGE_ICONS = {
  "/documents": "M14 3H6v18h12V7zM14 3v4h4M9 12h6M9 16h6",
  "/admin/sources": "M12 6C10 4.500 7 4 3 4v14c4 0 7 .5 9 2 2-1.500 5-2 9-2V4c-4 0-7 .5-9 2zM12 6v14",
  "/admin/qa": "M9 4h6v3H9zM9 5H5v16h14V5h-4M9 14l2 2 4-4",
  "/admin/coverage": "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
  "/admin/analytics": "M4 20h16M7 16v-5M12 16V5M17 16V9",
};
function PageIcon({ path }) {
  return PAGE_ICONS[path] ? <Icon><path d={PAGE_ICONS[path]} /></Icon> : <ChatIcon />;
}

// A speech bubble with a spark: ask, and get an answer.
function ChatIcon() {
  return (
    <svg className="nav-icon" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M21 11.5a8.5 8.5 0 0 1-12.4 7.5L3 21l2-5.6A8.5 8.5 0 1 1 21 11.5Z" />
      <path d="M12.5 7.2l1.1 3.2 3.2 1.1-3.2 1.1-1.1 3.2-1.1-3.2-3.2-1.1 3.2-1.1Z" fill="currentColor" stroke="none" />
    </svg>
  );
}
