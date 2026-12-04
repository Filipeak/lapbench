// Minimal observable state: set() a patch, on(key, fn) to hear about changes to that key.

export function createState(initial) {
  const value = { ...initial };

  // key -> listeners, in the order they were added
  const listeners = new Map();

  return {
    get: () => value,

    set(patch) {
      const changed = Object.keys(patch).filter(key => value[key] !== patch[key]);
      Object.assign(value, patch);

      // a listener on several of the changed keys still runs only once
      const fired = new Set();
      for (const key of changed) {
        for (const fn of listeners.get(key) || []) {
          if (fired.has(fn)) continue;

          fired.add(fn);
          fn(value);
        }
      }
    },

    on(keys, fn) {
      for (const key of [].concat(keys)) {
        if (!listeners.has(key)) listeners.set(key, []);
        listeners.get(key).push(fn);
      }
    },
  };
}
