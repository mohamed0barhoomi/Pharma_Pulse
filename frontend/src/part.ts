/** Fetches a part of the site that lives in its own file (charts, Rafik, the 3D molecule, the system page).
 *  A part that cannot be fetched means the site was updated while this tab stayed open: the new version is loaded, once. */
export function part<T>(get: () => Promise<T>): Promise<T> {
  return get().then(
    (m) => { sessionStorage.removeItem("pp_reloaded"); return m; },
    (e) => {
      if (sessionStorage.getItem("pp_reloaded")) throw e; // already tried: do not reload in a loop
      sessionStorage.setItem("pp_reloaded", "1");
      location.reload();
      return new Promise<T>(() => undefined);
    },
  );
}
