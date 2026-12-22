"use client";
import { useEffect, useRef } from "react";

// Counts from the last shown number to the new one. React renders the true value, so the
// page is right without JavaScript, with reduced motion and for screen readers.
export function CountUp({ value }: { value: number }) {
  const element = useRef<HTMLSpanElement>(null);
  const shown = useRef(0);
  useEffect(() => {
    const node = element.current;
    const from = shown.current;
    shown.current = value;
    if (
      !node ||
      from === value ||
      matchMedia("(prefers-reduced-motion: reduce)").matches
    )
      return;
    const start = performance.now();
    let frame = requestAnimationFrame(function step(now) {
      const progress = Math.min(1, Math.max(0, now - start) / 600);
      const eased = 1 - (1 - progress) ** 3;
      node.textContent = String(Math.round(from + (value - from) * eased));
      if (progress < 1) frame = requestAnimationFrame(step);
    });
    return () => {
      cancelAnimationFrame(frame);
      node.textContent = String(value);
    };
  }, [value]);
  return <span ref={element}>{value}</span>;
}
