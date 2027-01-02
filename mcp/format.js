export const views = {
  reserve: {
    title: "30-day reserve",
    description:
      "Current cash, headroom after holds and reserve, modeled contribution and lowest cash after contribution.",
    fields: {
      cash: "Current cash",
      free: "Headroom",
      contribution: "Modeled contribution",
      lowAfter: "Lowest cash after contribution",
    },
  },
  allocation: {
    title: "Month to date",
    description:
      "Income and allocation this month. Spending includes interest. Residual excludes transfers and Other and is already reflected in cash.",
    fields: {
      income: "Income",
      spending: "Spending",
      invested: "Invested",
      principal: "Principal paid",
      residual: "Residual",
    },
  },
  budget: {
    title: "Monthly budget",
    description:
      "Month-to-date spending, budget balance, upcoming bills this month and discretionary limit. Unset values are unavailable.",
    fields: {
      budget: "Budget",
      spent: "Spent",
      remaining: "Remaining",
      bills: "Upcoming bills",
      discretionary: "Discretionary limit",
    },
  },
};
export function lines(data, cents = false) {
  const view = views[data.view];
  if (data.status === "withheld")
    return [
      "Figures withheld. Check Today in MoneyMotion for reconciliation or policy issues.",
    ];
  const usd = new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
  });
  const rows = Object.entries(view.fields).map(([key, label]) => {
    const n = data.values[key];
    return [
      label,
      n == null
        ? "Unavailable"
        : cents
          ? n.toLocaleString("en-US") + " ¢"
          : usd.format(n / 100),
    ];
  });
  if (data.constraint)
    rows.push(["Constraint", data.constraint], ["Through", data.until]);
  return rows;
}
export function summary(d) {
  return [
    "MoneyMotion · Synthetic demo · " + d.asOf + " · revision " + d.revision,
    views[d.view].title + " (USD)",
    ...lines(d).map((r) => (Array.isArray(r) ? r.join(": ") : r)),
    views[d.view].description,
  ].join("\n");
}
