import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { readTheme, themes } from "../lib/themes";

const css = readFileSync("app/themes.css", "utf8");
function tokens(name: string) {
  const start = css.indexOf(`[data-theme="${name}"] {`);
  const block = css.slice(start, css.indexOf("}", start));
  return Object.fromEntries(
    [...block.matchAll(/--([a-z-]+): (#[0-9a-f]+);/g)].map((m) => [m[1], m[2]]),
  );
}
function luminance(hex: string) {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
function contrast(a: string, b: string) {
  const [low, high] = [luminance(a), luminance(b)].sort((x, y) => x - y);
  return (high + 0.05) / (low + 0.05);
}
const text = [
  ...["bg", "surface", "subtle"].flatMap((b) =>
    ["ink", "muted", "accent-text", "red"].map((t) => [t, b]),
  ),
  ["ink", "accent-soft"],
  ["accent-text", "accent-soft"],
  ["ink", "amber-soft"],
  ["muted", "amber-soft"],
  ["green", "green-soft"],
  ["ink", "green-soft"],
  ["ink", "red-soft"],
  ["green", "surface"],
  ["amber", "amber-soft"],
  ["red", "red-soft"],
  ["on-accent", "accent"],
  ["on-accent", "accent-strong"],
  ["code-ink", "code-bg"],
  ...["nav", "nav-raised", "nav-active"].map((b) => ["nav-ink", b]),
  ...["nav", "nav-raised"].map((b) => ["nav-muted", b]),
  ["nav-accent", "nav-raised"],
  ...["hero-a", "hero-b"].flatMap((b) =>
    ["hero-ink", "hero-muted", "hero-accent"].map((t) => [t, b]),
  ),
];
// Edges and indicators that carry meaning need 3:1.
const marks = [
  ["focus", "bg"],
  ["focus", "surface"],
  ["field-line", "surface"],
  ["accent", "surface"],
];
describe("themes", () => {
  it.each(themes.slice(1).map(([name]) => name))("%s is readable", (name) => {
    const theme = tokens(name);
    const low = [
      ...text.map((pair) => [pair[0], pair[1], 4.5] as const),
      ...marks.map((pair) => [pair[0], pair[1], 3] as const),
    ]
      .map(([a, b, needed]) => ({
        pair: `${a} on ${b}`,
        ratio: Number(contrast(theme[a], theme[b]).toFixed(2)),
        needed,
      }))
      .filter((x) => !(x.ratio >= x.needed));
    expect(low).toEqual([]);
  });
  it("defines the same colours everywhere, and uses no others", () => {
    const names = Object.keys(tokens("daylight")).sort();
    for (const [name] of themes)
      expect(Object.keys(tokens(name)).sort(), name).toEqual(names);
    expect(tokens("system")).toEqual(tokens("midnight"));
    const used = ["app/globals.css", "app/site.css", "app/decide.css"]
      .map((file) => readFileSync(file, "utf8"))
      .join("\n");
    expect(used.match(/#[0-9a-f]{3,8}\b(?=[;, )])/gi)).toBeNull();
    // The others say which font, or where and when something moves.
    const other = ["font-sans", "font-mono", "step", "at", "from-x", "from-y"];
    for (const [, token] of used.matchAll(/var\(--([a-z-]+)\)/g))
      expect([...names, ...other], token).toContain(token);
  });
  it("falls back to the device setting for an unknown cookie", () => {
    expect(readTheme("ember")).toBe("ember");
    expect(readTheme('"><script>')).toBe("system");
    expect(readTheme()).toBe("system");
  });
});
