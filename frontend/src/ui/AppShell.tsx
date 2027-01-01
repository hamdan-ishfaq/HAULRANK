import { Suspense, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { logout } from "../api/client";
import { queryClient } from "../api/queries";
import { Guide } from "../guide/Guide";
import { restartGuide } from "../guide/steps";
import type { Selection } from "../lib/selection";
import { Skeleton } from "./States";
import { ThemeToggle } from "./ThemeToggle";

const NAV = [
  ["/", "Loads"],
  ["/assignments", "Assignments"],
  ["/map", "Map"],
  ["/fleet", "Fleet plan"],
  ["/copilot", "Copilot"],
];

export default function AppShell() {
  const navigate = useNavigate();
  const [truckId, setTruckId] = useState<number>();
  const [ranked, setRanked] = useState<number[]>([]);
  const selection: Selection = {
    truckId,
    setTruckId,
    ranked,
    markRanked: (id) => setRanked((ids) => (ids.includes(id) ? ids : [...ids, id])),
  };

  function signOut() {
    void logout();
    queryClient.clear();
    navigate("/login");
  }

  return (
    <div className="shell">
      <a className="skip" href="#main">
        Skip to content
      </a>
      <header className="top-bar">
        <span className="brand">HaulRank</span>
        <nav aria-label="Main">
          {NAV.map(([to, label]) => (
            <NavLink key={to} to={to} end>
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="user">
          <button type="button" className="btn btn-text" onClick={restartGuide}>
            Tour
          </button>
          <ThemeToggle />
          <button type="button" className="btn btn-text" onClick={signOut}>
            Sign out
          </button>
        </div>
      </header>
      <main id="main">
        <Suspense fallback={<Skeleton rows={6} />}>
          <Outlet context={selection} />
        </Suspense>
      </main>
      <Guide />
    </div>
  );
}
