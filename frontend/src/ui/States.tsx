import type { ReactNode } from "react";
import { apiMessage } from "../api/errors";
import { Button } from "./Button";

export function Skeleton({ rows = 4, label = "Loading" }: { rows?: number; label?: string }) {
  return (
    <div className="skeleton" role="status" aria-label={label}>
      {Array.from({ length: rows }, (_, i) => (
        <span key={i} />
      ))}
    </div>
  );
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="state">
      <strong>{title}</strong>
      {children && <p>{children}</p>}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  return (
    <div className="state state-error" role="alert">
      <strong>{apiMessage(error)}</strong>
      {onRetry && <Button onClick={onRetry}>Retry</Button>}
    </div>
  );
}

// The result of a mutation.
export function Notice({ bad, children }: { bad?: boolean; children: ReactNode }) {
  return (
    <div className={bad ? "notice notice-bad" : "notice"} role={bad ? "alert" : "status"}>
      {children}
    </div>
  );
}
