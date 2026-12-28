import { useEffect, useRef } from "react";

const SIZE = 640;  // .glow
const HALO = 72;   // .halo
const TRAIL_MS = 90; // how far the big light trails behind the pointer

// The light around the FlightWise pointer (cursor.css): a halo that sticks to the pointer and a larger, softer light that follows it.
// Only for a real mouse, and off when the device asks for less motion. The position is written
// straight to the elements (no React render per mouse move), and the loop stops when the light has
// caught up with the pointer, so an idle page costs nothing.
export default function CursorGlow() {
  const glow = useRef(null);
  const chart = useRef(null);
  const halo = useRef(null);

  useEffect(() => {
    const allowed = window.matchMedia("(hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)");
    let target = null;
    let x = 0;
    let y = 0;
    let frame = 0;
    let last = 0;

    function show(on) {
      glow.current?.classList.toggle("glow-on", on);
      halo.current?.classList.toggle("glow-on", on);
    }

    function tick(now) {
      const k = 1 - Math.exp(-Math.min(now - last, 50) / TRAIL_MS);
      last = now;
      x += (target.x - x) * k;
      y += (target.y - y) * k;
      const done = Math.abs(target.x - x) + Math.abs(target.y - y) < 0.5;
      const left = x - SIZE / 2;
      const top = y - SIZE / 2;
      glow.current.style.transform = `translate3d(${left}px, ${top}px, 0)`;
      chart.current.style.transform = `translate3d(${-left}px, ${-top}px, 0)`; // the chart stays still
      frame = done ? 0 : requestAnimationFrame(tick);
    }

    function onMove(event) {
      if (event.pointerType !== "mouse" || !allowed.matches) return;
      if (!target) {
        x = event.clientX; // first move: appear at the pointer, do not fly in from the corner
        y = event.clientY;
      }
      target = { x: event.clientX, y: event.clientY };
      halo.current.style.transform = `translate3d(${target.x - HALO / 2}px, ${target.y - HALO / 2}px, 0)`;
      halo.current.classList.toggle("halo-over", Boolean(event.target.closest?.("a, button, summary, select")));
      halo.current.classList.toggle("halo-off", event.target.tagName === "IMG");
      show(true);
      if (!frame) {
        last = performance.now();
        frame = requestAnimationFrame(tick);
      }
    }
    const hide = () => show(false);

    window.addEventListener("pointermove", onMove, { passive: true });
    document.documentElement.addEventListener("mouseleave", hide);
    allowed.addEventListener("change", hide);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", onMove);
      document.documentElement.removeEventListener("mouseleave", hide);
      allowed.removeEventListener("change", hide);
    };
  }, []);

  return (
    <div aria-hidden="true">
      <div ref={glow} className="glow"><div ref={chart} className="glow-chart" /></div>
      <div ref={halo} className="halo">
        <svg className="heading-ring" viewBox="0 0 72 72" fill="none" stroke="currentColor">
          <circle cx="36" cy="36" r="27" strokeWidth="5" strokeDasharray="1.2 12.94" />
          <circle cx="36" cy="36" r="28.5" strokeWidth="2" strokeDasharray="1 3.71" />
        </svg>
      </div>
    </div>
  );
}
