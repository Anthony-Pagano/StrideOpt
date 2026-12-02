import { useEffect, useRef, type ReactNode } from "react";
import { STEPS, type StepId } from "./state";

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
  useEffect(() => {
    heading.current?.focus();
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
