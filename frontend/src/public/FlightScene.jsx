import { useEffect, useRef, useState } from "react";
import { useTheme } from "../theme.js";

// The 3D airliner that fills the top of the landing page. The 3D code is a separate download that
// starts after the page is shown. Without WebGL, when the download fails or with the browser's data
// saver on, the sky behind the words (.hero-stage) stays on its own. The animation stops when it is
// off the screen, and "reduce motion" gives a still picture.
export default function FlightScene() {
  const theme = useTheme();
  const host = useRef(null);
  const scene = useRef(null);
  const latestTheme = useRef(theme);
  latestTheme.current = theme;
  const [state, setState] = useState(() => (navigator.connection?.saveData ? "failed" : "loading"));
  const [paused, setPaused] = useState(false);
  const [onScreen, setOnScreen] = useState(false);
  const [still] = useState(() => window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  const failed = state === "failed";

  useEffect(() => {
    if (failed) return undefined;
    let gone = false;
    const observer = new IntersectionObserver(([entry]) => setOnScreen(entry.isIntersecting));
    observer.observe(host.current);
    // The name on the fuselage is drawn with the font of the page, so the font has to be there first.
    Promise.all([import("./flight/scene.js"), document.fonts.load('700 20px "Inter Variable"').catch(() => {})])
      .then(([{ createScene }]) => {
        if (gone) return;
        scene.current = createScene({ host: host.current, theme: latestTheme.current, still });
        setState("ready");
      })
      .catch(() => { if (!gone) setState("failed"); });
    return () => {
      gone = true;
      observer.disconnect();
      scene.current?.dispose();
      scene.current = null;
    };
  }, [failed, still]);

  useEffect(() => { scene.current?.setTheme(theme); }, [theme]);
  useEffect(() => { scene.current?.setRunning(state === "ready" && onScreen && !paused); }, [state, onScreen, paused]);

  if (failed) return null;
  return (
    <div className="flight" data-state={state}>
      <div ref={host} className="flight-view" role="img" aria-label="An airliner in flight. The air streams over its wings and curls into a vortex behind each wingtip." />
      {state === "ready" && (
        <div className="flight-controls">
          <span aria-hidden="true">Drag to look around</span>
          {!still && (
            <button type="button" className="flight-pause" onClick={() => setPaused(!paused)} aria-label={paused ? "Play the animation" : "Pause the animation"}>
              <svg viewBox="0 0 16 16" width="14" height="14" fill="currentColor" aria-hidden="true">
                {paused ? <path d="M4 2.5v11l9-5.5z" /> : <path d="M3.5 2.5h3v11h-3zM9.5 2.5h3v11h-3z" />}
              </svg>
            </button>
          )}
        </div>
      )}
    </div>
  );
}
