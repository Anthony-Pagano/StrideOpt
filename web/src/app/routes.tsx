import { Navigate, Route, Routes } from "react-router";
import { PlanJobRoute } from "../generating/PlanJobRoute";
import { SetupRoute } from "../onboarding/SetupRoute";
import { WorkoutDetail } from "../plan/WorkoutDetail";
import { NotFound } from "./NotFound";

/** Route table; works under any router (browser in App, memory in tests). */
export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/setup/goal" replace />} />
      <Route path="/setup/:step" element={<SetupRoute />} />
      <Route path="/plans/:jobId" element={<PlanJobRoute />}>
        <Route path="days/:date" element={<WorkoutDetail />} />
      </Route>
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}
