import { useSyncExternalStore } from "react";

/** Tracks a CSS media query via matchMedia change events. */
export function useMediaQuery(query: string): boolean {
  return useSyncExternalStore(
    (notify) => {
      const mql = window.matchMedia(query);
      mql.addEventListener("change", notify);
      return () => {
        mql.removeEventListener("change", notify);
      };
    },
    () => window.matchMedia(query).matches,
  );
}
