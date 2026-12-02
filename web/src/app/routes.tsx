import { Navigate, Route, Routes, useParams } from "react-router";
import { PlanJobRoute } from "../generating/PlanJobRoute";
import { SetupRoute } from "../onboarding/SetupRoute";
import { NotFound } from "./NotFound";

// Placeholder screen; a later task replaces it.
function DayScreen() {
  const { date } = useParams();
  return <h2 className="text-lg font-semibold">{`Day ${date ?? ""}`}</h2>;
}

/** Route table; works under any router (browser in App, memory in tests). */
export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/setup/goal" replace />} />
      <Route path="/setup/:step" element={<SetupRoute />} />
      <Route path="/plans/:jobId" element={<PlanJobRoute />}>
        <Route path="days/:date" element={<DayScreen />} />
      </Route>
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}
