/** Says, on every page, that the mock API serves fixed sample plans, not the optimiser's. */
export function DemoBanner() {
  return (
    <aside
      aria-label="Demo notice"
      className="border-b border-amber-300 bg-amber-50 px-4 py-2 text-sm text-amber-950"
    >
      <p>
        <strong>Demo:</strong> plans here are fixed samples from a mock API, not the optimiser's
        output. To run the real optimiser, see “Run it” in the project README.
      </p>
    </aside>
  );
}
