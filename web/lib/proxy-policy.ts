const uuid = "[0-9a-fA-F-]{36}";
export function allowed(method: string, path: string) {
  const rules: Record<string, RegExp[]> = {
    GET: [
      /^auth\/me$/,
      /^console\/(status|overview|incidents|audit|services|runbooks|connectors|onboarding|benchmarks|dependencies)$/,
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
