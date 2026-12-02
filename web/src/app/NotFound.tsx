import { Link } from "react-router";

export function NotFound() {
  return (
    <section>
      <h1 className="text-xl font-semibold">Page not found</h1>
      <p className="mt-2">
        <Link to="/setup/goal" className="text-blue-800 underline">
          Start a new plan
        </Link>
      </p>
    </section>
  );
}
