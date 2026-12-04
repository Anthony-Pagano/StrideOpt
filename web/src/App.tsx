import { BrowserRouter } from "react-router";
import { AppProviders } from "./app/providers";
import { DemoBanner } from "./app/DemoBanner";
import { AppRoutes } from "./app/routes";

export default function App() {
  return (
    <AppProviders>
      <BrowserRouter>
        <div className="min-h-screen bg-white text-slate-900">
          {import.meta.env.VITE_USE_MOCK === "true" ? <DemoBanner /> : null}
          <header className="border-b border-slate-200 px-4 py-3">
            <p className="text-lg font-semibold">StrideOpt</p>
            <p className="text-sm text-slate-700">Endurance training optimiser</p>
          </header>
          <main className="px-4 py-6">
            <AppRoutes />
          </main>
        </div>
      </BrowserRouter>
    </AppProviders>
  );
}
