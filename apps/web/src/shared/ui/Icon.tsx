import type { SVGProps } from "react";
export type IconName = "calendar" | "archive" | "chart" | "help" | "settings" | "menu" | "close" | "arrow-up" | "chevron-right" | "chevron-left" | "bulb" | "check" | "history" | "sun" | "moon" | "monitor" | "external" | "retry" | "copy" | "globe" | "lock" | "chevron-up" | "chevron-down";
const paths: Record<IconName, React.ReactNode> = {
  lock: <><rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 4v3"/></>,
  calendar: <><rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M3 10h18"/><path d="M12 14h.01"/></>,
  archive: <><rect x="3" y="4" width="18" height="4" rx="1"/><path d="M5 8v11a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8m-9 5h4"/></>,
  chart: <><path d="M4 20V4m0 16h16M8 16v-4m5 4V7m5 9v-6"/></>,
  help: <><circle cx="12" cy="12" r="9"/><path d="M9.1 9a3 3 0 0 1 5.8 1c0 2-3 2.5-3 4m.1 3h.01"/></>,
  settings: <><path d="M4 7h16M4 17h16"/><circle cx="9" cy="7" r="2.5" fill="var(--surface)"/><circle cx="15" cy="17" r="2.5" fill="var(--surface)"/></>,
  menu: <><path d="M4 6h16M4 12h16M4 18h16"/></>,
  close: <path d="m6 6 12 12M18 6 6 18"/>,
  "arrow-up": <path d="M12 19V5m-6 6 6-6 6 6"/>,
  "chevron-up": <path d="m6 15 6-6 6 6"/>,
  "chevron-down": <path d="m6 9 6 6 6-6"/>,
  "chevron-right": <path d="m9 6 6 6-6 6"/>,
  "chevron-left": <path d="m15 6-6 6 6 6"/>,
  bulb: <><path d="M9 18h6m-5 3h4M8 15c0-2-3-3-3-7a7 7 0 1 1 14 0c0 4-3 5-3 7l-.5 1h-7z"/></>,
  check: <path d="m5 12 4 4L19 6"/>,
  history: <><path d="M3 12a9 9 0 1 0 3-6.7L3 8m0-5v5h5m4-1v5l3 2"/></>,
  sun: <><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M4.9 4.9l1.4 1.4m11.4 11.4 1.4 1.4m0-14.2-1.4 1.4M6.3 17.7l-1.4 1.4"/></>,
  moon: <path d="M20.9 13A9 9 0 0 1 11 3a9 9 0 1 0 9.9 10Z"/>,
  monitor: <><rect x="3" y="4" width="18" height="13" rx="2"/><path d="M12 17v4m-4 0h8"/></>,
  external: <><path d="M13 5h6v6m0-6-9 9"/><path d="M19 13v5a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h5"/></>,
  retry: <><path d="M20 11a8 8 0 1 0-2 6m2-13v7h-7"/></>,
  copy: <><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/></>,
  globe: <><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a15 15 0 0 1 0 18m0-18a15 15 0 0 0 0 18"/></>,
};
export function Icon({ name, ...props }: SVGProps<SVGSVGElement> & { name: IconName }) {
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" width="20" height="20" aria-hidden="true" {...props}>{paths[name]}</svg>;
}
