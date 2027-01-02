import { App } from "@modelcontextprotocol/ext-apps";
const app = new App(
  { name: "MoneyMotion preview", version: "1.0.0" },
  {},
  { autoResize: false },
);
const view = document.querySelector("main");
app.ontoolresult = ({ structuredContent: o }) => {
  if (o?.synthetic !== true || o?.currency !== "USD") return;
  view.replaceChildren();
  const add = (tag, value) => {
    const el = document.createElement(tag);
    el.textContent = value;
    view.append(el);
    return el;
  };
  const usd = (v) =>
    Number.isSafeInteger(v)
      ? (v / 100).toLocaleString("en-US", {
          currency: "USD",
          style: "currency",
          minimumFractionDigits: 0,
        })
      : "Review";
  add("small", "MONEYMOTION · SYNTHETIC");
  add("h2", usd(o.free) + " available cash");
  add(
    "p",
    usd(o.availableCredit) + " unused credit · " + usd(o.owed) + " owed",
  );
  add("p", usd(o.remaining) + " left in the monthly budget");
  const toggle = add("button", "Show commitments");
  const detail = add(
    "p",
    usd(o.bills) +
      " in upcoming outflows · " +
      usd(o.flexible) +
      " budget room after bills",
  );
  detail.hidden = true;
  toggle.onclick = () => {
    detail.hidden = !detail.hidden;
    toggle.textContent = detail.hidden
      ? "Show commitments"
      : "Hide commitments";
  };
};
app.connect().catch(() => {
  view.textContent = "Connect a local preview host.";
});
