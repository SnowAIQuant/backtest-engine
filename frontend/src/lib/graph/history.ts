/** Undo / redo stack for the visual editor (pure). */
export type History<T> = { past: T[]; present: T; future: T[]; tag: string | null; at: number };

const LIMIT = 100;
const MERGE_MS = 800;

export const initHistory = <T>(present: T): History<T> => ({
  past: [],
  present,
  future: [],
  tag: null,
  at: 0,
});

/**
 * Records `next`. Edits with the same `tag` within a moment of each other (typing into one
 * field) merge into one undo step. `now` is injectable for tests.
 */
export function push<T>(
  h: History<T>,
  next: T,
  tag: string | null = null,
  now = Date.now(),
): History<T> {
  if (next === h.present) return h;
  if (tag && tag === h.tag && now - h.at < MERGE_MS) {
    return { ...h, present: next, future: [], at: now };
  }
  return { past: [...h.past, h.present].slice(-LIMIT), present: next, future: [], tag, at: now };
}

/** Replaces the present without an undo step (e.g. React Flow measuring nodes, selection). */
export const replace = <T>(h: History<T>, present: T): History<T> => ({ ...h, present });

export function undo<T>(h: History<T>): History<T> {
  if (!h.past.length) return h;
  return {
    past: h.past.slice(0, -1),
    present: h.past[h.past.length - 1],
    future: [h.present, ...h.future],
    tag: null,
    at: 0,
  };
}

export function redo<T>(h: History<T>): History<T> {
  if (!h.future.length) return h;
  return {
    past: [...h.past, h.present],
    present: h.future[0],
    future: h.future.slice(1),
    tag: null,
    at: 0,
  };
}
