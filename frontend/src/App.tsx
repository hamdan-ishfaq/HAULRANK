import { QueryClientProvider } from "@tanstack/react-query";
import { lazy, Suspense } from "react";
import type { ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { queryClient } from "./api/queries";
import LoginPage from "./pages/LoginPage";
import AppShell from "./ui/AppShell";
import { Wallpaper } from "./ui/Wallpaper";

const LoadsPage = lazy(() => import("./pages/LoadsPage"));
const AssignmentsPage = lazy(() => import("./pages/AssignmentsPage"));
const MapPage = lazy(() => import("./pages/MapPage"));
const FleetPage = lazy(() => import("./pages/FleetPage"));
const CopilotPage = lazy(() => import("./pages/CopilotPage"));

function Private({ children }: { children: ReactNode }) {
  const location = useLocation();
  if (!localStorage.getItem("access")) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  return <>{children}</>;
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <Wallpaper />
      <BrowserRouter>
        <Suspense fallback={null}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              element={
                <Private>
                  <AppShell />
                </Private>
              }
            >
              <Route path="/" element={<LoadsPage />} />
              <Route path="/assignments" element={<AssignmentsPage />} />
              <Route path="/map" element={<MapPage />} />
              <Route path="/fleet" element={<FleetPage />} />
              <Route path="/copilot" element={<CopilotPage />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Route>
          </Routes>
        </Suspense>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
