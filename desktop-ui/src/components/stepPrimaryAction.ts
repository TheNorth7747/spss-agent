import { useCallback, useEffect, useRef } from "react";
import type React from "react";

export type PrimaryTone = "brand" | "success";

export interface StepPrimaryAction {
  id: string;
  label: string;
  ariaLabel?: string;
  icon: React.ReactNode;
  pendingLabel: string;
  successLabel: string;
  resetAfter: number;
  tone: PrimaryTone;
  disabled: boolean;
  hint?: string;
  onAction: () => Promise<void>;
}

export type PrimaryActionReporter = (action: StepPrimaryAction | null) => void;

export type PrimaryActionSpec = Omit<StepPrimaryAction, "onAction"> & {
  run: () => Promise<void>;
};

export function useStepPrimaryAction(
  report: PrimaryActionReporter | undefined,
  spec: PrimaryActionSpec | null
): void {
  const runRef = useRef<(() => Promise<void>) | undefined>(spec?.run);
  runRef.current = spec?.run;

  const stableRun = useCallback(
    () => (runRef.current ? runRef.current() : Promise.resolve()),
    []
  );

  const active = spec !== null;

  useEffect(() => {
    if (!report) return;
    if (!spec) {
      report(null);
      return;
    }
    const rest = { ...spec } as Omit<PrimaryActionSpec, "run"> & {
      run?: () => Promise<void>;
    };
    delete rest.run;
    report({ ...rest, onAction: stableRun });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    report,
    active,
    spec?.id,
    spec?.label,
    spec?.ariaLabel,
    spec?.pendingLabel,
    spec?.successLabel,
    spec?.resetAfter,
    spec?.tone,
    spec?.disabled,
    spec?.hint,
    stableRun,
  ]);

  useEffect(() => () => report?.(null), [report]);
}
