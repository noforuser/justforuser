import { useEffect, useRef } from "react";
import {
  CATEGORY_COLOR_KEYS,
  DEFAULT_CATEGORY_COLORS,
  t,
  type CategoryColorKey,
  type CategoryColors,
} from "./i18n";
import type { Locale } from "./types";

const QUICK_PICKS: readonly string[] = [
  "#5299e5",
  "#2fb39f",
  "#53b365",
  "#d4a74a",
  "#d4845a",
  "#e5534b",
  "#d66ba8",
  "#9b7ede",
  "#4cc3d9",
  "#a3b84f",
];

export function ColorPanel({
  locale,
  colors,
  focusKey,
  onChange,
  onClose,
}: {
  locale: Locale;
  colors: CategoryColors;
  focusKey: CategoryColorKey | null;
  onChange: (next: CategoryColors) => void;
  onClose: () => void;
}) {
  const s = t(locale);
  const ref = useRef<HTMLDivElement>(null);
  const focusRef = useRef<HTMLDivElement>(null);
  const names: Record<CategoryColorKey, string> = {
    frontend: s.catFrontend,
    route: s.catRoute,
    backend: s.catBackend,
    database: s.catDatabase,
    config: s.catConfig,
    twin: s.catTwin,
  };

  useEffect(() => {
    const onPointer = (e: PointerEvent) => {
      // Ignore clicks inside the popover anchor or on external [data-color-trigger] swatches.
      const targetEl = e.target instanceof Element ? e.target : null;
      if (targetEl?.closest("[data-color-trigger]")) return;
      const anchor = ref.current?.parentElement;
      if (anchor && !anchor.contains(e.target as Node)) onClose();
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [onClose]);

  useEffect(() => {
    focusRef.current?.scrollIntoView({ block: "nearest" });
  }, [focusKey]);

  const set = (key: CategoryColorKey, value: string) => onChange({ ...colors, [key]: value.toLowerCase() });
  const modified = CATEGORY_COLOR_KEYS.some((k) => colors[k] !== DEFAULT_CATEGORY_COLORS[k]);

  return (
    <div className="color-popover" ref={ref} role="dialog" aria-label={s.colorsTitle}>
      <div className="pop-title">{s.colorsTitle}</div>
      <p className="color-hint muted">{s.colorsHint}</p>

      {CATEGORY_COLOR_KEYS.map((key) => (
        <div
          key={key}
          ref={focusKey === key ? focusRef : undefined}
          className={focusKey === key ? "color-row focused" : "color-row"}
        >
          <div className="color-row-head">
            <input
              type="color"
              className="color-input"
              value={colors[key]}
              onChange={(e) => set(key, e.target.value)}
              aria-label={names[key]}
            />
            <span className="color-name">{names[key]}</span>
            {colors[key] !== DEFAULT_CATEGORY_COLORS[key] && (
              <button className="inline-btn" onClick={() => set(key, DEFAULT_CATEGORY_COLORS[key])}>
                {s.colorsReset}
              </button>
            )}
            <span className="color-hex mono">{colors[key]}</span>
          </div>
          <div className="color-picks">
            {QUICK_PICKS.map((hex) => (
              <button
                key={hex}
                className={colors[key] === hex ? "color-pick on" : "color-pick"}
                style={{ background: hex }}
                onClick={() => set(key, hex)}
                title={hex}
                aria-label={`${names[key]} ${hex}`}
                aria-pressed={colors[key] === hex}
              />
            ))}
          </div>
        </div>
      ))}

      <button
        className="btn-secondary full color-reset-all"
        onClick={() => onChange({ ...DEFAULT_CATEGORY_COLORS })}
        disabled={!modified}
      >
        {s.colorsResetAll}
      </button>
    </div>
  );
}
