import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { FormEvent } from "react";
import { api, ApiError } from "../api/client";
import { queryClient } from "../api/queries";
import { money, perMile, words } from "../lib/format";
import { plain } from "../lib/plain";
import { useSelectedTruck } from "../lib/selection";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { PageHead, Panel } from "../ui/Layout";
import { EmptyState, ErrorState, Skeleton } from "../ui/States";
import { Table } from "../ui/Table";
import { TruckSelect } from "../ui/TruckSelect";

const EXAMPLES = [
  "dry van loads to Texas that pay at least $500",
  "best round trip from here",
  "plan the whole fleet",
];

type Answer = Awaited<ReturnType<typeof api.copilot>>;

export default function CopilotPage() {
  const { trucks, truck, setTruckId } = useSelectedTruck();
  const [message, setMessage] = useState(EXAMPLES[0]);
  // The last answer lives in the query cache, so it is still here after a page change.
  const answer = useQuery<Answer>({ queryKey: ["copilot"], enabled: false, gcTime: Infinity }).data;
  const ask = useMutation({
    mutationFn: (v: { truckId: number; message: string }) => api.copilot(v.truckId, v.message),
    onSuccess: (data) => queryClient.setQueryData(["copilot"], data),
    onMutate: () => queryClient.removeQueries({ queryKey: ["copilot"] }),
  });
  const noModel = ask.error instanceof ApiError && ask.error.status === 503;
  const busy = noModel && ask.error!.message.includes("busy");

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (truck && message.trim()) ask.mutate({ truckId: truck.id, message });
  }

  const filters = Object.entries(answer?.filters ?? {});

  return (
    <>
      <PageHead title="Copilot" lead="Ask for loads in plain words. The same scoring engine does the ranking." />
      {trucks.isPending && <Skeleton label="Loading trucks" />}
      {trucks.isError && <ErrorState error={trucks.error} onRetry={() => trucks.refetch()} />}
      {trucks.data?.length === 0 && <EmptyState title="No trucks yet">The copilot needs a truck to rank for.</EmptyState>}
      {truck && (
        <Panel>
          <form className="toolbar" onSubmit={onSubmit}>
            <TruckSelect trucks={trucks.data!} value={truck.id} onChange={setTruckId} />
            <Field label="Your question" className="grow wide">
              <input value={message} onChange={(e) => setMessage(e.target.value)} placeholder={EXAMPLES[1]} />
            </Field>
            <Button type="submit" variant="primary" disabled={ask.isPending || !message.trim()}>
              {ask.isPending ? "Asking…" : "Ask"}
            </Button>
          </form>
          <div className="examples">
            <span>Try:</span>
            {EXAMPLES.map((e) => (
              <Button key={e} variant="text" onClick={() => setMessage(e)}>
                {e}
              </Button>
            ))}
          </div>
        </Panel>
      )}
      {ask.isPending && <Skeleton label="Asking the copilot" />}
      {noModel && (
        <div className="state" role="alert">
          <strong>{busy ? "The copilot is busy" : "The copilot is not available right now"}</strong>
          <p>
            {busy
              ? "It uses a free language model with a limit per minute. Try again in a minute."
              : "It needs a language model to read your question, and this server has none set up or cannot reach it."}{" "}
            Ranking on the Loads page works without it.
          </p>
          <Button onClick={() => ask.mutate(ask.variables!)}>Retry</Button>
        </div>
      )}
      {ask.isError && !noModel && <ErrorState error={ask.error} onRetry={() => ask.mutate(ask.variables!)} />}
      {answer && (
        <Panel title="Answer" className="dense">
          <p className="prose">{plain(answer.narration)}</p>
          <p className="muted">
            {filters.length
              ? `Filters used: ${filters.map(([k, v]) => `${k === "min_net" ? "minimum pay" : words(k)} ${words(String(v))}`).join(", ")}. `
              : "No filters used. "}
            {answer.results.length} {answer.results.length === 1 ? "load" : "loads"} found.
          </p>
          {answer.results.length > 0 && (
            <Table
              label="Loads found"
              rows={answer.results.slice(0, 10)}
              rowKey={(r) => r.load_id}
              columns={[
                { header: "Load", main: true, cell: (r) => <strong>Load #{r.load_id}</strong> },
                { header: "Pays", numeric: true, cell: (r) => (r.pays_usd == null ? "Not given" : money(r.pays_usd)) },
                {
                  header: "Left after fuel",
                  numeric: true,
                  cell: (r) => (r.left_after_fuel_usd == null ? "Not given" : money(r.left_after_fuel_usd)),
                },
                { header: "Score", numeric: true, cell: (r) => (r.overall * 100).toFixed(1) },
                { header: "Pay per mile", numeric: true, cell: (r) => (r.rate_per_mile ? perMile(r.rate_per_mile) : "Not given") },
              ]}
            />
          )}
        </Panel>
      )}
    </>
  );
}
