import { useEffect, useRef, useState } from "react";
import { useTheme } from "../theme.js";

const LABELS = ["Lift", "Weight", "Thrust", "Drag"];

// The 3D aircraft in the airflow. The 3D code is a separate download that starts after the page is
// shown. `fallback` (the line drawing) is used without WebGL, when the download fails, or with the
// browser's data saver on. It stops when it is off the screen, and "reduce motion" gives a still picture.
export default function FlightScene({ fallback }) {
  const theme = useTheme();
  const host = useRef(null);
  const labels = useRef({});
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
    import("./flight/scene.js")
      .then(({ createScene }) => {
        if (gone) return;
        scene.current = createScene({ host: host.current, labels: labels.current, theme: latestTheme.current, still });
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

  if (failed) return fallback;
  return (
    <div className="flight" data-state={state}>
      <div
        ref={host} className="flight-view" role="img"
        aria-label="A light aircraft in moving air. Lift points up, weight down, thrust forward and drag backward; the air curls into a vortex behind each wingtip."
      />
      <div className="flight-labels" aria-hidden="true">
        {LABELS.map((text) => {
          const name = text.toLowerCase();
          return <span key={name} ref={(el) => { labels.current[name] = el; }} className={`flight-label flight-${name}`}>{text}</span>;
        })}
      </div>
      {!still && state === "ready" && (
        <button type="button" className="flight-pause" onClick={() => setPaused(!paused)} aria-label={paused ? "Play the animation" : "Pause the animation"}>
          <svg viewBox="0 0 16 16" width="14" height="14" fill="currentColor" aria-hidden="true">
            {paused ? <path d="M4 2.5v11l9-5.5z" /> : <path d="M3.5 2.5h3v11h-3zM9.5 2.5h3v11h-3z" />}
          </svg>
        </button>
      )}
    </div>
  );
}
