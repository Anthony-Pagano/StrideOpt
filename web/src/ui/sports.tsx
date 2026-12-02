import type { ReactElement } from "react";
import type { Sport } from "../api/types";

type IconProps = { color: string | null };

function Svg({ color, children }: IconProps & { children: ReactElement | ReactElement[] }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 16 16"
      width="16"
      height="16"
      fill="none"
      stroke={color ?? "currentColor"}
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      className="shrink-0"
    >
      {children}
    </svg>
  );
}

export const SPORTS: Record<
  Sport,
  { label: string; color: string | null; icon: (props: IconProps) => ReactElement }
> = {
  swim: {
    label: "Swim",
    color: "#0072B2",
    icon: (p) => (
      <Svg {...p}>
        <path d="M1 6c1.5-1.5 3-1.5 4.5 0s3 1.5 4.5 0 3-1.5 5 0" />
        <path d="M1 11c1.5-1.5 3-1.5 4.5 0s3 1.5 4.5 0 3-1.5 5 0" />
      </Svg>
    ),
  },
  bike: {
    label: "Bike",
    color: "#E69F00",
    icon: (p) => (
      <Svg {...p}>
        <circle cx="3.5" cy="11" r="2.5" />
        <circle cx="12.5" cy="11" r="2.5" />
        <path d="M3.5 11 7 5h4l1.5 6M7 5 8.5 11" />
      </Svg>
    ),
  },
  run: {
    label: "Run",
    color: "#009E73",
    icon: (p) => (
      <Svg {...p}>
        <circle cx="10" cy="3" r="1.3" />
        <path d="M9 5.5 6.5 8 8.5 10 7 14M6.5 8 4 7M9 5.5l2 2.5 2-.5" />
      </Svg>
    ),
  },
  brick: {
    label: "Brick",
    color: "#CC79A7",
    icon: (p) => (
      <Svg {...p}>
        <rect x="2" y="4" width="12" height="8" rx="1" />
        <path d="M2 8h12M8 4v4M5 8v4M11 8v4" />
      </Svg>
    ),
  },
  rest: {
    label: "Rest",
    color: null,
    icon: (p) => (
      <Svg {...p}>
        <path d="M12 9.5A5 5 0 0 1 6.5 4a5 5 0 1 0 5.5 5.5z" />
      </Svg>
    ),
  },
};
