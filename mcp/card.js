import { App } from "@modelcontextprotocol/ext-apps";
import { views, lines } from "./format.js";
const app = new App({ name: "MoneyMotion", version: "1.0.0" });
const main = document.querySelector("main"),
  button = document.querySelector("button");
let data,
  cents = false;
function add(parent, tag, value) {
  const el = document.createElement(tag);
  el.textContent = value;
  parent.append(el);
  return el;
}
function draw() {
  main.replaceChildren();
  button.hidden = !data || data.status !== "ready";
  if (!data) {
    main.textContent = "Report unavailable.";
    return;
  }
  const spec = views[data.view];
  add(main, "h1", spec.title);
  add(
    main,
    "p",
    "Synthetic · " + data.asOf + " · Revision " + data.revision + " · USD",
  );
  for (const row of lines(data, cents)) {
    if (typeof row === "string") {
      add(main, "p", row);
      return;
    }
    const section = add(main, "section", "");
    add(section, "span", row[0]);
    add(section, "strong", row[1]);
  }
  add(main, "p", spec.description);
  button.textContent = cents ? "Show dollars" : "Show cents";
}
button.onclick = () => {
  cents = !cents;
  draw();
};
app.ontoolresult = (result) => {
  data = result.isError ? null : result.structuredContent?.report;
  draw();
};
app.connect().catch(() => {
  main.textContent = "Use the text report in chat.";
});
