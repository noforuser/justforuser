import type { SVGProps } from "react";

type P = SVGProps<SVGSVGElement>;

const base: P = {
  width: 14,
  height: 14,
  viewBox: "0 0 16 16",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.4,
  strokeLinecap: "round",
  strokeLinejoin: "round",
};

export function BrandMark(p: P) {
  return (
    <svg {...base} width={18} height={18} viewBox="0 0 18 18" {...p}>
      <rect x="2" y="2" width="5.5" height="5.5" rx="1.2" />
      <rect x="10.5" y="2" width="5.5" height="5.5" rx="1.2" />
      <rect x="6.25" y="10.5" width="5.5" height="5.5" rx="1.2" />
      <path d="M5 7.5v1.5c0 .8.6 1.5 1.4 1.5h5.2c.8 0 1.4-.7 1.4-1.5V7.5" />
    </svg>
  );
}

export function IconMap(p: P) {
  return (
    <svg {...base} {...p}>
      <rect x="1.8" y="2.2" width="4" height="3.6" rx="0.8" />
      <rect x="10.2" y="2.2" width="4" height="3.6" rx="0.8" />
      <rect x="6" y="10.2" width="4" height="3.6" rx="0.8" />
      <path d="M5.8 4h4.4M8 5.8v4.4" />
    </svg>
  );
}

export function IconWave(p: P) {
  return (
    <svg {...base} {...p}>
      <circle cx="4" cy="8" r="1.8" />
      <path d="M7.5 5.2a4.2 4.2 0 0 1 0 5.6M10.4 3a7.2 7.2 0 0 1 0 10" />
    </svg>
  );
}

export function IconTwins(p: P) {
  return (
    <svg {...base} {...p}>
      <rect x="2" y="3" width="5" height="10" rx="1" />
      <rect x="9" y="3" width="5" height="10" rx="1" />
      <path d="M7 6.5h2M7 9.5h2" />
    </svg>
  );
}

export function IconAudit(p: P) {
  return (
    <svg {...base} {...p}>
      <path d="M8 1.8 13.5 4v4.2c0 3.1-2.3 5.2-5.5 6.1-3.2-.9-5.5-3-5.5-6.1V4L8 1.8Z" />
      <path d="M5.8 8.1 7.3 9.6 10.4 6.5" />
    </svg>
  );
}

export function IconLock(p: P) {
  return (
    <svg {...base} {...p}>
      <rect x="3" y="7.2" width="10" height="6.8" rx="1.4" />
      <path d="M5.2 7.2V5a2.8 2.8 0 0 1 5.6 0v2.2" />
    </svg>
  );
}

export function IconGlobe(p: P) {
  return (
    <svg {...base} {...p}>
      <circle cx="8" cy="8" r="6" />
      <path d="M2.2 8h11.6M8 2c1.8 1.7 2.7 3.7 2.7 6S9.8 12.3 8 14c-1.8-1.7-2.7-3.7-2.7-6S6.2 3.7 8 2Z" />
    </svg>
  );
}

export function IconSearch(p: P) {
  return (
    <svg {...base} {...p}>
      <circle cx="7" cy="7" r="4.5" />
      <path d="m10.5 10.5 3.2 3.2" />
    </svg>
  );
}

export function IconRefresh(p: P) {
  return (
    <svg {...base} {...p}>
      <path d="M13.5 8a5.5 5.5 0 1 1-1.4-3.7" />
      <path d="M13.5 2.5v2.8h-2.8" />
    </svg>
  );
}

export function IconFolder(p: P) {
  return (
    <svg {...base} {...p}>
      <path d="M2 4.2c0-.7.5-1.2 1.2-1.2h3.1l1.4 1.6h5.1c.7 0 1.2.5 1.2 1.2v6c0 .7-.5 1.2-1.2 1.2H3.2c-.7 0-1.2-.5-1.2-1.2V4.2Z" />
    </svg>
  );
}

export function IconCode(p: P) {
  return (
    <svg {...base} {...p}>
      <path d="M5.5 4.8 2.2 8l3.3 3.2M10.5 4.8 13.8 8l-3.3 3.2" />
    </svg>
  );
}

export function IconPalette(p: P) {
  return (
    <svg {...base} {...p}>
      <path d="M8 1.8a6.2 6.2 0 1 0 0 12.4c.9 0 1.3-.6 1.3-1.2 0-.8-.6-1-.6-1.7 0-.6.5-1.1 1.2-1.1h1.6c1.5 0 2.7-1 2.7-2.7 0-3.2-2.8-5.7-6.2-5.7Z" />
      <path d="M5 8h.01M6.2 5.2h.01M9.2 4.7h.01M11.4 6.6h.01" />
    </svg>
  );
}

export function IconInfo(p: P) {
  return (
    <svg {...base} {...p}>
      <circle cx="8" cy="8" r="6" />
      <path d="M8 7.2v4M8 4.8h.01" />
    </svg>
  );
}

export function IconFit(p: P) {
  return (
    <svg {...base} {...p}>
      <path d="M2.5 5.5V2.5h3M10.5 2.5h3v3M13.5 10.5v3h-3M5.5 13.5h-3v-3" />
    </svg>
  );
}

export function IconImport(p: P) {
  return (
    <svg {...base} {...p}>
      <path d="M8 10.5V2.5M4.8 5.5 8 2.3l3.2 3.2" />
      <path d="M2.3 10.2v2.1c0 .8.6 1.4 1.4 1.4h8.6c.8 0 1.4-.6 1.4-1.4v-2.1" />
    </svg>
  );
}

export function IconClose(p: P) {
  return (
    <svg {...base} width={12} height={12} {...p}>
      <path d="M4 4l8 8M12 4l-8 8" />
    </svg>
  );
}

export function IconEdit(p: P) {
  return (
    <svg {...base} {...p}>
      <path d="M11.2 2.3a1.4 1.4 0 0 1 2 2L5.6 11.9 2.5 12.7l.8-3.1 7.9-7.3Z" />
      <path d="M2.5 14.2h11" />
    </svg>
  );
}

export function IconSave(p: P) {
  return (
    <svg {...base} {...p}>
      <path d="M2.5 3.2c0-.5.4-.9.9-.9h7.8l2.3 2.3v8.2c0 .5-.4.9-.9.9H3.4c-.5 0-.9-.4-.9-.9V3.2Z" />
      <path d="M5.2 2.3v3.3h5V2.3M4.8 13.7V9.4h6.4v4.3" />
    </svg>
  );
}

export function IconChevron({ open, ...p }: P & { open?: boolean }) {
  return (
    <svg {...base} width={12} height={12} style={{ transform: open ? "rotate(90deg)" : "none", transition: "transform 120ms" }} {...p}>
      <path d="m6 4 4 4-4 4" />
    </svg>
  );
}
