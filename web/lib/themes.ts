export const themes = [
  ["system", "Match my device"],
  ["daylight", "Daylight"],
  ["midnight", "Midnight"],
  ["aurora", "Aurora"],
  ["ember", "Ember"],
  ["paper", "Paper"],
  ["contrast", "High contrast"],
] as const;
export type Theme = (typeof themes)[number][0];
export const themeCookie = "sre_theme";
export function readTheme(value?: string): Theme {
  return themes.find(([name]) => name === value)?.[0] ?? "system";
}
