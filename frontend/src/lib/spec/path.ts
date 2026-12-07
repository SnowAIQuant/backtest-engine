/**
 * Immutable reads and writes into the spec JSON by path. The builder edits the spec only
 * through these, so it never keeps a separate UI model: untouched parts of the document keep
 * their values and key order exactly.
 */

export type Path = readonly (string | number)[];
export type Json = null | boolean | number | string | Json[] | { [key: string]: Json };
export type JsonObject = { [key: string]: Json };

export function isObject(v: unknown): v is JsonObject {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

export function getIn(root: unknown, path: Path): unknown {
  let cur: unknown = root;
  for (const key of path) {
    if (Array.isArray(cur) && typeof key === "number") cur = cur[key];
    else if (isObject(cur) && typeof key === "string") cur = cur[key];
    else return undefined;
  }
  return cur;
}

/**
 * Returns a copy of `root` with the value at `path` replaced; `undefined` deletes an object
 * key (or an array item). Missing objects along the path are created. Existing keys keep
 * their position; a new key is added at the end.
 */
export function setIn<T>(root: T, path: Path, value: unknown): T {
  if (path.length === 0) return value as T;
  const [key, ...rest] = path;
  if (Array.isArray(root) && typeof key === "number") {
    const next = [...root];
    const child = rest.length ? setIn(root[key], rest, value) : value;
    if (child === undefined) next.splice(key, 1);
    else next[key] = child;
    return next as T;
  }
  const obj: JsonObject = isObject(root) ? root : {};
  const child = rest.length ? setIn(obj[key as string], rest, value) : value;
  if (child === undefined) {
    if (!(String(key) in obj)) return root;
    const next = { ...obj };
    delete next[String(key)];
    return next as T;
  }
  return { ...obj, [String(key)]: child as Json } as T;
}

export const removeIn = <T>(root: T, path: Path): T => setIn(root, path, undefined);

/** Moves item `from` of the array at `path` to index `to`. */
export function moveIn<T>(root: T, path: Path, from: number, to: number): T {
  const list = getIn(root, path);
  if (!Array.isArray(list) || to < 0 || to >= list.length) return root;
  const next = [...list];
  const [item] = next.splice(from, 1);
  next.splice(to, 0, item);
  return setIn(root, path, next);
}

/** Inserts `value` into the array at `path` at `index`. */
export function insertIn<T>(root: T, path: Path, index: number, value: unknown): T {
  const list = getIn(root, path);
  const next = Array.isArray(list) ? [...list] : [];
  next.splice(index, 0, value);
  return setIn(root, path, next);
}

export const pathKey = (path: Path) => JSON.stringify(path);

export function startsWith(path: Path, prefix: Path): boolean {
  return prefix.length <= path.length && prefix.every((k, i) => path[i] === k);
}
