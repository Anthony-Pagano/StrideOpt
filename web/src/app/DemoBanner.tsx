const README_RUN_IT = "https://github.com/Anthony-Pagano/StrideOpt#run-it";

/**
 * Says, on every page, that the plans are the optimiser's real output for sample athletes,
 * computed in advance, and that the optimiser does not run here.
 */
export function DemoBanner() {
  return (
    <aside
      aria-label="Demo notice"
      className="border-b border-amber-300 bg-amber-50 px-4 py-2 text-sm text-amber-950"
    >
      <p>
        <strong>Demo:</strong> plans here are real optimiser output for sample athletes,
        precomputed; the optimiser does not run on your answers. To run it yourself, see{" "}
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
