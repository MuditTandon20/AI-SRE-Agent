const uuid = "[0-9a-fA-F-]{36}";
// Mirrors READABLE in ai_sre_agent/public_demo.py; the API enforces its own copy.
const publicRules = [
  /^console\/(status|overview|incidents|comparison|runbooks|audit)$/,
  /^incidents\/[1-9]\d{0,17}(\/investigations)?$/,
  new RegExp(`^investigations/${uuid}(/report)?$`),
];
export function allowedPublic(method: string, path: string) {
  return method === "GET" && publicRules.some((rule) => rule.test(path));
}
export function allowed(method: string, path: string) {
  const rules: Record<string, RegExp[]> = {
    GET: [
      /^auth\/me$/,
      /^console\/(status|overview|incidents|audit|services|runbooks|connectors|onboarding|benchmarks|dependencies|comparison)$/,
      /^settings\/ai$/,
      /^incidents$/,
      /^incidents\/\d+(\/(timeline|investigations))?$/,
      new RegExp(`^investigations/${uuid}(/(report|evidence|reviews))?$`),
      /^connectors$/,
      /^scenarios$/,
      /^notifications$/,
      /^history$/,
    ],
    POST: [
      /^console\/sample$/,
      /^console\/connectors\/(prometheus|loki|tempo|github|kubernetes|runbooks)\/test$/,
      /^settings\/ai\/diagnostics$/,
      /^incidents\/\d+\/investigations$/,
      new RegExp(`^investigations/${uuid}/(cancel|review|archive)$`),
      new RegExp(`^notifications/${uuid}/retry$`),
    ],
    PUT: [/^settings\/ai$/, /^console\/onboarding$/],
    PATCH: [/^incidents\/\d+\/status$/],
    DELETE: [new RegExp(`^history/${uuid}$`)],
  };
  return (rules[method] || []).some((rule) => rule.test(path));
}
