// Minimal observable state: set() a patch, on(key, fn) to hear about changes to that key.

export function createState(initial) {
  const value = { ...initial };
  const listeners = new Map();
  return {
    get: () => value,
    set(patch) {
      const changed = Object.keys(patch).filter(k => value[k] !== patch[k]);
      Object.assign(value, patch);
      const fired = new Set();
      for (const k of changed)
        for (const fn of listeners.get(k) || []) {
          if (!fired.has(fn)) {
            fired.add(fn);
            fn(value);
          }
        }
    },
    on(keys, fn) {
      for (const k of [].concat(keys)) {
        if (!listeners.has(k)) listeners.set(k, []);
        listeners.get(k).push(fn);
      }
    },
  };
}
