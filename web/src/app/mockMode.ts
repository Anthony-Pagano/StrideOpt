/** True against the built-in mock API: `VITE_USE_MOCK=true`, as `npm run dev` sets. */
export function isMockMode(): boolean {
  return import.meta.env.VITE_USE_MOCK === "true";
}
