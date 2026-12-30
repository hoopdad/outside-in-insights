import { useEffect, useRef, useState } from "react";
import { Contrast, Moon, SlidersHorizontal, Sun, Type, X } from "lucide-react";
import type {
  A11yPreferences,
  HeadlineFontMode,
  MotionMode,
  TextSizeMode,
  ThemeMode,
} from "../types/api";

interface A11yControlsProps {
  preferences: A11yPreferences;
  onChange: (next: A11yPreferences) => void;
}

const THEME_OPTIONS: { value: ThemeMode; label: string; icon: "sun" | "moon" | "contrast" }[] = [
  { value: "light", label: "Light", icon: "sun" },
  { value: "dark", label: "Dark", icon: "moon" },
  { value: "high-contrast", label: "High Contrast", icon: "contrast" },
];

const TEXT_SIZE_OPTIONS: { value: TextSizeMode; label: string }[] = [
  { value: "standard", label: "100%" },
  { value: "large", label: "112%" },
  { value: "xlarge", label: "125%" },
];

const HEADLINE_FONT_OPTIONS: { value: HeadlineFontMode; label: string }[] = [
  { value: "editorial", label: "Editorial" },
  { value: "hyperlegible", label: "All-Sans" },
];

const MOTION_OPTIONS: { value: MotionMode; label: string }[] = [
  { value: "standard", label: "Standard" },
  { value: "reduced", label: "Reduced" },
];

export function A11yControls({ preferences, onChange }: A11yControlsProps) {
  const [open, setOpen] = useState(false);
  const wrapperRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };

    const handlePointerDown = (event: MouseEvent) => {
      if (wrapperRef.current && !wrapperRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };

    document.addEventListener("keydown", handleKeyDown);
    document.addEventListener("mousedown", handlePointerDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      document.removeEventListener("mousedown", handlePointerDown);
    };
  }, [open]);

  return (
    <div className="a11y-wrapper" ref={wrapperRef}>
      <button
        ref={triggerRef}
        type="button"
        className="btn btn-sm"
        aria-expanded={open}
        aria-haspopup="dialog"
        aria-controls="a11y-controls-popover"
        aria-label="Display and accessibility settings"
        onClick={() => setOpen((prev) => !prev)}
      >
        <SlidersHorizontal size={15} aria-hidden="true" />
        <span>Display</span>
      </button>

      {open && (
        <div
          id="a11y-controls-popover"
          className="a11y-popover"
          role="dialog"
          aria-label="Display and accessibility settings"
        >
          <div className="a11y-popover-header">
            <h2 className="a11y-popover-title">Display &amp; Accessibility</h2>
            <button
              type="button"
              className="btn-icon"
              aria-label="Close display settings"
              onClick={() => {
                setOpen(false);
                triggerRef.current?.focus();
              }}
            >
              <X size={15} aria-hidden="true" />
            </button>
          </div>

          <div className="a11y-group">
            <span className="a11y-label" id="a11y-theme-label">
              Color Theme
            </span>
            <div className="segmented-control" role="group" aria-labelledby="a11y-theme-label">
              {THEME_OPTIONS.map((option) => (
                <button
                  key={option.value}
                  type="button"
                  className="segmented-btn"
                  aria-pressed={preferences.theme === option.value}
                  onClick={() => onChange({ ...preferences, theme: option.value })}
                >
                  {option.icon === "sun" && <Sun size={13} aria-hidden="true" />}
                  {option.icon === "moon" && <Moon size={13} aria-hidden="true" />}
                  {option.icon === "contrast" && <Contrast size={13} aria-hidden="true" />}
                  <span>{option.label}</span>
                </button>
              ))}
            </div>
          </div>

          <div className="a11y-group">
            <span className="a11y-label" id="a11y-text-label">
              Text Size
            </span>
            <div className="segmented-control" role="group" aria-labelledby="a11y-text-label">
              {TEXT_SIZE_OPTIONS.map((option) => (
                <button
                  key={option.value}
                  type="button"
                  className="segmented-btn"
                  aria-pressed={preferences.textSize === option.value}
                  onClick={() => onChange({ ...preferences, textSize: option.value })}
                >
                  {option.label}
                </button>
              ))}
            </div>
          </div>

          <div className="a11y-group">
            <span className="a11y-label" id="a11y-headline-font-label">
              Hyperlegible Headlines
            </span>
            <div
              className="segmented-control"
              role="group"
              aria-labelledby="a11y-headline-font-label"
            >
              {HEADLINE_FONT_OPTIONS.map((option) => (
                <button
                  key={option.value}
                  type="button"
                  className="segmented-btn"
                  aria-pressed={preferences.headlineFont === option.value}
                  onClick={() => onChange({ ...preferences, headlineFont: option.value })}
                >
                  <Type size={13} aria-hidden="true" />
                  <span>{option.label}</span>
                </button>
              ))}
            </div>
            <p className="a11y-help">
              Body uses Atkinson Hyperlegible Next. Switch headlines between Literata editorial serif
              and all-sans Atkinson Hyperlegible.
            </p>
          </div>

          <div className="a11y-group">
            <span className="a11y-label" id="a11y-motion-label">
              Motion
            </span>
            <div className="segmented-control" role="group" aria-labelledby="a11y-motion-label">
              {MOTION_OPTIONS.map((option) => (
                <button
                  key={option.value}
                  type="button"
                  className="segmented-btn"
                  aria-pressed={preferences.motion === option.value}
                  onClick={() => onChange({ ...preferences, motion: option.value })}
                >
                  {option.label}
                </button>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
