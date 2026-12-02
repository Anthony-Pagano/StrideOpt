import { Navigate, Outlet, Route, Routes, useParams } from "react-router";
import { NotFound } from "./NotFound";

// Placeholder screens; later tasks replace them.
function SetupStep() {
  const { step } = useParams();
  return <h1 className="text-xl font-semibold">{`Setup: ${step ?? ""}`}</h1>;
}

function PlanScreen() {
  const { jobId } = useParams();
  return (
    <>
      <h1 className="text-xl font-semibold">{`Plan ${jobId ?? ""}`}</h1>
      <Outlet />
    </>
  );
}

function DayScreen() {
  const { date } = useParams();
  return <h2 className="text-lg font-semibold">{`Day ${date ?? ""}`}</h2>;
}

/** Route table; works under any router (browser in App, memory in tests). */
export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/setup/goal" replace />} />
      <Route path="/setup/:step" element={<SetupStep />} />
      <Route path="/plans/:jobId" element={<PlanScreen />}>
        <Route path="days/:date" element={<DayScreen />} />
      </Route>
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}
