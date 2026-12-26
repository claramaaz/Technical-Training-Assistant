// Light / dark theme. Dark first: dark is the default whatever the device setting is, and light is a
// choice that is remembered in this browser. index.html applies it once before the page is drawn (no flash).
import { useSyncExternalStore } from "react";

const KEY = "flightwise-theme";
const THEME_COLOR = { light: "#102a4c", dark: "#0a1019" }; // the phone's browser bar
const listeners = new Set();

function stored() {
  try {
    const value = localStorage.getItem(KEY);
    return value === "light" || value === "dark" ? value : null;
  } catch {
    return null; // storage blocked: use the default
  }
}

let theme = stored() ?? "dark";

function apply(next) {
  theme = next;
  document.documentElement.dataset.theme = next;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", THEME_COLOR[next]);
  listeners.forEach((notify) => notify());
}

apply(theme);

export function toggleTheme() {
  const next = theme === "dark" ? "light" : "dark";
  try {
    localStorage.setItem(KEY, next);
  } catch {
    // not remembered, but still switched for this visit
  }
  apply(next);
}

function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useTheme() {
  return useSyncExternalStore(subscribe, () => theme);
}
