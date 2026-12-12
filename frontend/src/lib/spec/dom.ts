import type { Path } from "@/lib/spec/path";

/** The control for `path` inside `root` (`data-field`), or its closest rendered ancestor. */
export function findAt(
  root: ParentNode | null,
  path: readonly (string | number)[],
): HTMLElement | null {
  if (!root) return null;
  for (let n = path.length; n >= 0; n--) {
    const key = CSS.escape(JSON.stringify(path.slice(0, n)));
    const el =
      root.querySelector<HTMLElement>(`[data-field="${key}"]`) ??
      root.querySelector<HTMLElement>(`[data-path="${key}"]`);
    if (el) return el;
  }
  return null;
}

/** Scroll to and focus the control for `path`. */
export function jumpTo(root: ParentNode | null, path: Path) {
  const el = findAt(root, path);
  if (!el) return;
  el.scrollIntoView({ behavior: "smooth", block: "center" });
  if (el instanceof HTMLInputElement || el instanceof HTMLSelectElement) {
    el.focus({ preventScroll: true });
  }
}
