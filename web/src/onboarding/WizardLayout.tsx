import { useEffect, useRef, type ReactNode } from "react";
import { useLocation } from "react-router";
import { ApiError } from "../api/client";
import { ErrorAlert } from "../ui/ErrorAlert";
import { STEPS, type StepId } from "./state";

/**
 * Navigation state that opens a step with the API's refusal of one of its answers (a
 * deployment's cap), shown as the review step shows a 422.
 */
export interface StepErrorState {
  apiError: string;
}

function stepError(state: unknown): string | null {
  if (typeof state !== "object" || state === null || !("apiError" in state)) return null;
  return typeof state.apiError === "string" ? state.apiError : null;
}

const buttonBase =
  "rounded px-4 py-2 font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 focus-visible:ring-offset-2";

export function WizardLayout({
  step,
  title,
  children,
  onBack,
  nextLabel = "Next",
  formId,
  nextDisabled = false,
}: {
  step: StepId;
  title: string;
  children: ReactNode;
  onBack?: () => void;
  nextLabel?: string;
  formId: string;
  nextDisabled?: boolean;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  const alertBox = useRef<HTMLDivElement>(null);
  const apiError = stepError(useLocation().state);
  useEffect(() => {
    (alertBox.current ?? heading.current)?.focus();
  }, [step]);

  return (
    <div className="mx-auto w-full max-w-xl space-y-6 p-4">
      <header className="space-y-1">
        <p className="text-sm text-slate-600">{`Step ${String(STEPS.indexOf(step) + 1)} of ${String(STEPS.length)}`}</p>
        <h1
          ref={heading}
          tabIndex={-1}
          className="text-2xl font-semibold focus:outline-none"
        >
          {title}
        </h1>
      </header>
      {children}
      {apiError !== null ? (
        <div ref={alertBox} tabIndex={-1} className="focus:outline-none">
          <ErrorAlert error={new ApiError(apiError, 422)} />
        </div>
      ) : null}
      <div className="flex items-center justify-between gap-3">
        {onBack ? (
          <button
            type="button"
            onClick={onBack}
            className={`${buttonBase} border border-slate-400 bg-white text-slate-900 hover:bg-slate-50`}
          >
            Back
          </button>
        ) : (
          <span />
        )}
        <button
          type="submit"
          form={formId}
          disabled={nextDisabled}
          className={`${buttonBase} bg-blue-700 text-white hover:bg-blue-800 disabled:opacity-50`}
        >
          {nextLabel}
        </button>
      </div>
    </div>
  );
}
