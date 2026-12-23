"use client";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { Palette } from "lucide-react";
import { readTheme, themeCookie, themes, type Theme } from "@/lib/themes";

// <html data-theme> is the one record of the current theme. The server writes it from the
// cookie, so a page never flashes in the wrong colours.
const root = () => document.documentElement;
function subscribe(changed: () => void) {
  const observer = new MutationObserver(changed);
  observer.observe(root(), { attributeFilter: ["data-theme"] });
  return () => observer.disconnect();
}
function choose(theme: Theme, button: HTMLElement | null) {
  document.cookie = `${themeCookie}=${theme}; path=/; max-age=31536000; samesite=lax`;
  const apply = () => root().setAttribute("data-theme", theme);
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (calm || !document.startViewTransition) return apply();
  const box = button?.getBoundingClientRect();
  if (box) {
    root().style.setProperty("--from-x", `${box.x + box.width / 2}px`);
    root().style.setProperty("--from-y", `${box.y + box.height / 2}px`);
  }
  try {
    document.startViewTransition({ update: apply, types: ["theme"] });
  } catch {
    apply(); // Browsers whose first version took only a function.
  }
}
export function ThemePicker() {
  const theme = useSyncExternalStore(
    subscribe,
    () => readTheme(root().dataset.theme),
    () => null,
  );
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => {
      if (!box.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);
  return (
    <div
      className="themes"
      ref={box}
      onKeyDown={(event) => {
        if (event.key !== "Escape" || !open) return;
        setOpen(false);
        button.current?.focus();
      }}
    >
      <button
        ref={button}
        type="button"
        className="iconbutton"
        aria-expanded={open}
        aria-label="Colour theme"
        title="Colour theme"
        onClick={() => setOpen(!open)}
      >
        <Palette size={18} />
      </button>
      {open && (
        <fieldset className="themepanel">
          <legend>Colour theme</legend>
          {themes.map(([name, label]) => (
            <label className="themeoption" key={name}>
              <span className="swatch" data-theme={name} aria-hidden="true" />
              <span>{label}</span>
              <input
                type="radio"
                name="theme"
                checked={theme === name}
                onChange={() => choose(name, button.current)}
              />
            </label>
          ))}
        </fieldset>
      )}
    </div>
  );
}
