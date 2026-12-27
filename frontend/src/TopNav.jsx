import { useEffect, useLayoutEffect, useRef, useState } from "react";
import Avatar from "./Avatar.jsx";
import { Wordmark } from "./Logo.jsx";

// The top navigation of every logged-in screen. Transparent at the top of a page; once the page is
// scrolled it turns to blurred glass, so the text passing under it does not mix with the links.
//   links  [{ path, title, active, main?, prefetch? }]; main = the page to use first (the chat), shown
//          with an icon and a stronger colour. Empty for a Learner (the chat is their only page)
//   profile  { active, prefetch } of the profile page, opened with the picture on the right: the theme,
//            the password and "log out" are there
// On a phone the links are on a second row that scrolls sideways.
export default function TopNav({ links, session, profile }) {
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
      <a href="#/profile" className="profile-link" aria-label="Your profile" title={session.name || session.email}
        aria-current={profile.active ? "page" : undefined} onPointerEnter={profile.prefetch} onFocus={profile.prefetch}>
        <Avatar session={session} />
      </a>
    </header>
  );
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
