// Short messages in the corner, for something that happens away from where the user is looking:
// an answer that arrives while another page is open, a finished job, a lost connection.
//   toast("Saved.", { kind: "good" })   kind: info | good | error
//   duration 0 = stays until closed; the same id replaces the earlier message
import { useSyncExternalStore } from "react";

let toasts = [];
let nextId = 1;
const listeners = new Set();

function set(next) {
  toasts = next;
  listeners.forEach((notify) => notify());
}

export function dismissToast(id) {
  set(toasts.filter((t) => t.id !== id));
}

export function toast(text, { kind = "info", action = null, duration = 6000, id = nextId++ } = {}) {
  const item = { id, text, kind, action };
  set([...toasts.filter((t) => t.id !== id), item]);
  // Only this message is removed by its timer, not a newer one with the same id.
  if (duration) setTimeout(() => set(toasts.filter((t) => t !== item)), duration);
}

function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useToasts() {
  return useSyncExternalStore(subscribe, () => toasts);
}
