import { useMutation } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { Assignment } from "../api/client";
import { apiMessage } from "../api/errors";
import { refreshBookings, useAssignments, useLoads } from "../api/queries";
import { completeStep, useGuide } from "../guide/steps";
import { money } from "../lib/format";
import { route } from "../lib/places";
import { Button } from "../ui/Button";
import { PageHead } from "../ui/Layout";
import { EmptyState, ErrorState, Notice, Skeleton } from "../ui/States";

const COLUMNS = [
  ["offered", "Offered", "Mark accepted"],
  ["accepted", "Accepted", "Mark dispatched"],
  ["dispatched", "Dispatched", "Mark delivered"],
  ["delivered", "Delivered", ""],
] as const;

const EMPTY = {
  offered: "Nothing waiting. Offer a load on the Loads page.",
  accepted: "Nothing here. Mark an offered load accepted.",
  dispatched: "No truck on the road. Dispatch an accepted load.",
  delivered: "Nothing delivered yet.",
};

export default function AssignmentsPage() {
  const assignments = useAssignments();
  const loads = useLoads(assignments.data?.map((a) => a.load) ?? []);
  const advance = useMutation({
    mutationFn: (v: { a: Assignment; next: string }) => api.patchAssignment(v.a.id, v.next),
    onSuccess: (a) => {
      if (a.status === "dispatched") completeStep("dispatch", a.id);
      if (a.status === "delivered") completeStep("deliver", a.id);
    },
    // Also after an error: someone else may have moved or removed it.
    onSettled: () => refreshBookings(),
  });

  // The tour points at the load offered in it, or else the first one to move.
  const guide = useGuide();
  const open = assignments.data?.filter((a) => a.status === "offered" || a.status === "accepted") ?? [];
  const guided = open.find((a) => a.id === guide.assignmentId) ?? open[0];

  return (
    <>
      <PageHead title="Assignments" lead="Every offered load, from offer to delivery." />
      {advance.isError && <Notice bad>{apiMessage(advance.error)}</Notice>}
      {advance.isSuccess && (
        <Notice>
          Load #{advance.data.load} is now {advance.data.status}.
        </Notice>
      )}
      {assignments.isPending && <Skeleton label="Loading assignments" />}
      {assignments.isError && <ErrorState error={assignments.error} onRetry={() => assignments.refetch()} />}
      {assignments.data?.length === 0 && (
        <EmptyState title="Nothing offered yet">
          <Link to="/">Rank loads for a truck</Link> and offer one. It will appear here.
        </EmptyState>
      )}
      {!!assignments.data?.length && (
        <div className="board">
          {COLUMNS.map(([status, title, action], step) => {
            const items = assignments.data.filter((a) => a.status === status);
            return (
              <section key={status} className="panel dense" aria-label={title}>
                <h2>
                  {title} <span className="count">{items.length}</span>
                </h2>
                {items.length === 0 && <p className="muted">{EMPTY[status]}</p>}
                <ul>
                  {items.map((a) => {
                    const load = loads.get(a.load);
                    const since = a.status_history.at(-1)?.at;
                    return (
                      <li key={a.id}>
                        <strong>
                          Load #{a.load} · truck #{a.truck}
                        </strong>
                        {load && (
                          <p>
                            {route(load)} · {money(load.rate_usd)}
                          </p>
                        )}
                        {a.tracking_code && (
                          <p>
                            <small>
                              Customer tracking code: <code>{a.tracking_code}</code>
                            </small>
                          </p>
                        )}
                        <span className="steps" role="img" aria-label={`Step ${step + 1} of 4`}>
                          {COLUMNS.map(([key], i) => (
                            <i key={key} className={i <= step ? "done" : undefined} />
                          ))}
                        </span>
                        {since && <small>Since {new Date(since).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}</small>}
                        {action && (
                          <span data-guide={a.id === guided?.id ? "dispatch" : undefined}>
                          <Button
                            className="btn-small"
                            disabled={advance.isPending}
                            onClick={() => advance.mutate({ a, next: COLUMNS[step + 1][0] })}
                          >
                            {advance.isPending && advance.variables.a.id === a.id ? "Saving…" : action}
                          </Button>
                          </span>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </section>
            );
          })}
        </div>
      )}
    </>
  );
}
