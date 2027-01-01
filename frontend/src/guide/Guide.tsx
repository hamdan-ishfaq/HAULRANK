import { Link, useLocation } from "react-router-dom";
import { Button } from "../ui/Button";
import { STEPS, useGuide, writeGuide } from "./steps";

export function Guide() {
  const state = useGuide();
  const { pathname } = useLocation();
  if (state.closed) return null;
  const step = STEPS[state.step];
  const close = () => writeGuide({ ...state, closed: true });

  function showMe() {
    const target = document.querySelector<HTMLElement>(`[data-guide="${step.id}"]`);
    if (!target) return;
    target.scrollIntoView({ block: "center" });
    const control = target.matches("button, select") ? target : target.querySelector<HTMLElement>("button, select");
    control?.focus();
  }

  return (
    <aside className="guide" aria-label="Guided tour">
      {step ? (
        <>
          {/* Outline the real control this step is about. */}
          <style>{`[data-guide="${step.id}"] { outline: 3px solid var(--ink); outline-offset: 3px; box-shadow: 0 0 0 9px var(--marker); }`}</style>
          <p aria-live="polite">
            <small>
              Step {state.step + 1} of {STEPS.length}
            </small>
            <strong>{step.title}.</strong> {step.text}
          </p>
          <div className="actions">
            {pathname === step.path ? (
              <Button onClick={showMe}>Show me</Button>
            ) : (
              <Link className="btn btn-secondary" to={step.path}>
                Go to {step.page}
              </Link>
            )}
            <Button variant="text" onClick={() => writeGuide({ ...state, step: state.step + 1 })}>
              Skip step
            </Button>
            <Button variant="text" onClick={close}>
              End tour
            </Button>
          </div>
        </>
      ) : (
        <>
          <p aria-live="polite">
            <strong>That is the whole job.</strong> You picked the best load, sent the truck and delivered it.
          </p>
          <div className="actions">
            <Button onClick={close}>Done</Button>
          </div>
        </>
      )}
    </aside>
  );
}
