import { Check } from "lucide-react";
import { planNames, plans, rupees, type PlanName } from "@/lib/plans";

const summary: Record<PlanName, string> = {
  free: "For one service, or to try it on real alerts.",
  pro: "For a small team on call.",
  team: "For many services and noisy weeks.",
};
export function PlanCards({
  action,
}: {
  action: (name: PlanName) => React.ReactNode;
}) {
  return (
    <div className="plans">
      {planNames.map((name) => {
        const { price, limits } = plans[name];
        return (
          <section
            className="card plan"
            key={name}
            aria-label={plans[name].name}
          >
            <h3>{plans[name].name}</h3>
            <p className="muted">{summary[name]}</p>
            <p className="price">
              {rupees(price)} <small>a month</small>
            </p>
            <ul>
              {[
                `${limits.runs_per_month.toLocaleString("en-IN")} investigations a month`,
                `Up to ${limits.runs_per_day} a day`,
                `${limits.alerts_per_hour} alerts an hour`,
                `${limits.incidents.toLocaleString("en-IN")} stored incidents`,
                `${limits.retention_days} days of history`,
              ].map((text) => (
                <li key={text}>
                  <Check size={15} aria-hidden="true" /> {text}
                </li>
              ))}
            </ul>
            {action(name)}
          </section>
        );
      })}
    </div>
  );
}
