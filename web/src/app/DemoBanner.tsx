const README_RUN_IT = "https://github.com/Anthony-Pagano/StrideOpt#run-it";

/** Says, on every page, that the mock API serves fixed sample plans, not the optimiser's. */
export function DemoBanner() {
  return (
    <aside
      aria-label="Demo notice"
      className="border-b border-amber-300 bg-amber-50 px-4 py-2 text-sm text-amber-950"
    >
      <p>
        <strong>Demo:</strong> plans here are fixed samples from a mock API, not the optimiser's
        output. To run the real optimiser, see{" "}
        <a
          href={README_RUN_IT}
          target="_blank"
          rel="noreferrer"
          className="font-medium text-amber-950 underline"
        >
          “Run it” in the README on GitHub
        </a>
        .
      </p>
    </aside>
  );
}
