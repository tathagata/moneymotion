import { useState as use, useEffect, ReactNode } from "react";
import { createRoot } from "react-dom/client";
import {
  CreditCard,
  House,
  ChartPie,
  Wallet,
  Inbox,
  SlidersHorizontal,
  Users,
  EyeOff,
  Eye,
  ChevronRight,
  ArrowRight,
  CalendarDays,
  LogOut,
  Upload,
  Plus,
  ArrowDownLeft,
  ArrowUpRight,
  ShieldCheck,
  FileText,
  CircleAlert,
  X,
} from "lucide-react";
import "./app.css";
type Row = [string, string, number, string, string, string, string?, string?];
const cashKinds = ["Checking", "Savings", "Cash"];
const debts = ["Credit Card", "Mortgage", "Loan"];
const accountKinds = [...cashKinds, ...debts, "Investment"];
type Mix = { cash: number; investments: number; debt: number };
type EventEstimate = { name: string; source: string; amount: number };
type Sale = {
  id: string;
  symbol: string;
  day: string;
  lot: string;
  quantity: string;
  acquired: string;
  basis: number;
  gain: number;
  proceeds: number;
};
type Holding = {
  lots?: {
    id: string;
    acquired: string;
    quantity: string;
    basis: number;
    value?: number;
  }[];
  rate?: number | null;
  override?: number | null;
  quote?: string;
  statementPrice?: string;
  status?: string;
  asof?: number;
  symbol: string;
  quantity: string;
  price: string;
  basis: number | null;
  value: number;
};
type Installment = {
  day: string;
  payment: number;
  principal: number;
  interest: number;
  balance: number;
};
type Detail = {
  sales?: Sale[];
  holdings?: Holding[];
  schedule?: Installment[];
  contract?: { apr: string };
};
type Account = Detail & {
  limit?: number;
  payment?: number;
  due?: string;
  id: string;
  name: string;
  source?: string;
  closed?: string;
  opened?: boolean;
  through: string;
  start: string;
  balance: number;
  opening: number;
  currency: string;
  kind: string;
  owner: string;
  stale: boolean;
  mapping: Record<string, string>;
};
type Policy = {
  budget?: number;
  asof: string;
  floor: number;
  held: number;
  room: number;
  target: number;
  events: { name: string; day: string; amount: number }[];
};
type Month = {
  amounts: number[];
  shares: number[];
  other: number;
  transfers: number;
};
type Result = {
  positions?: number[][];
  years: number[][];
  hit: number | null;
  breach: number | null;
};
type State = {
  family: {
    pricing: {
      configured: boolean;
      enabled: boolean;
      portfolio: Record<string, { holdings: Holding[]; value: number }>;
    };
    totals: (Mix & { net: number }) | null;
    combined: (Omit<Holding, "price"> & {
      sources: string[];
      currency: string;
    })[];
    current: boolean;
    owners: Record<string, Mix>;
    base:
      | [
          number,
          number,
          number,
          number,
          number,
          number[][],
          number[][],
          [number, number | null][],
        ]
      | null;
    expected: number | null;
    cards: boolean;
    credit: { limit: number | null; owed: number; day: string } | null;
    links: {
      day: string;
      sender: string;
      receiver: string;
      currency: string;
      amount: number;
    }[];
    recurring: (EventEstimate & {
      next: string;
      cadence: string;
      cash: boolean;
    })[];
    estimates: (EventEstimate & { day: string })[];
  };
  calendar: CalendarData;
  overview: Overview;
  credit?: { day: string; limit: number; owed: number };
  rev: number;
  csrf: string;
  user: string;
  demo: boolean;
  extractor?: boolean;
  day: string;
  accounts: Account[];
  cash: number | null;
  months: Month[];
  policy: Policy;
  version: number;
  decision: {
    block?: string;
    action: number;
    gap: number;
    points: [string, number][];
    free: number;
    low: number;
    constraint: string;
    until: string;
  };
  proposal?: { policy: Policy; votes: Record<string, string> };
  notes: { user: string; day: string; text: string; policy?: Policy }[];
  review: Record<string, { day: string; batches: number }>;
  batches: {
    id: string;
    source: string;
    start: string;
    end: string;
    count: number;
    accountName?: string;
    sales?: Sale[];
    undone: boolean;
  }[];
  plans: {
    id: string;
    asof: string;
    base: (number | number[][])[];
    plan: { name: string };
    version: number;
    solution?: { purchase: number; required: number | null };
    live?: { baseline: Result; result: Result };
    baseline: Result;
    result: Result;
    simulation: { bands: number[]; success: number };
  }[];
  mfa: boolean;
};
type Call = (op: string, data?: object) => Promise<any>;
type Props = { s: State; call: Call; go: (i: number) => void };
const nav = [
  "Today",
  "Cash flow",
  "Wealth",
  "Statements",
  "What-if",
  "Joint review",
];
const icons = [House, ChartPie, Wallet, Inbox, SlidersHorizontal, Users];
const labels = ["Spending", "Investing", "Debt principal", "Cash left"];
const colors = ["#167e70", "#e6aa48", "#8f83ce", "#85cbbc"];
const fmt = (v: number | null, c = "USD") =>
  v == null
    ? "Unknown"
    : (v / 100).toLocaleString("en-US", {
        style: "currency",
        currency: c,
        minimumFractionDigits: v % 100 ? 2 : 0,
      });
const date = (d: string) =>
  new Date(d + "T12:00").toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
const cents = (v: string) => Math.round(Number(v) * 100);
function save(text: string) {
  let a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
  a.download = "ledger.csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 500);
}
function Logo() {
  return (
    <h2 className="logo">
      <svg viewBox="0 0 36 36" width="35">
        <rect width="36" height="36" rx="11" fill="#0e7968" />
        <path
          d="M7 24L13 12L19 24L25 12L29 21"
          stroke="#fff"
          strokeWidth="3.5"
          strokeLinecap="round"
          strokeLinejoin="round"
          fill="none"
        />
      </svg>
      MoneyMotion
    </h2>
  );
}
function App() {
  const [unclaimed, setup] = use(false);
  const activation =
    unclaimed &&
    (window as Window & { __moneyMotionActivation?: string })
      .__moneyMotionActivation;
  const [ownerPassword, enterPassword] = use("");

  const [s, set] = use<State>(),
    [page, go] = use(0),
    [mask, hide] = use(false),
    [error, fail] = use(""),
    [login, auth] = use(false),
    [busy, wait] = use(false);
  async function call(op: string, data: object = {}): Promise<any> {
    if (op !== "model") wait(true);
    fail("");
    try {
      const r = await fetch("/api", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF": s?.csrf || "",
        },
        body: JSON.stringify({ op, rev: s?.rev, ...data }),
      });
      const j = await r.json();
      if (r.status === 401) {
        set(undefined);
        if (j.demo) return call("login", { user: "Alex" });
        setup(j.unclaimed === true);
        auth(true);
        return;
      }
      if (!r.ok) throw Error(j.error || "Unable to load");
      if (op === "state") {
        set(j);
        setup(false);
        enterPassword("");
        auth(false);
      } else if (op === "logout" || op === "mfa") {
        location.reload();
      } else if (
        ![
          "model",
          "discover",
          "inspect",
          "preview",
          "calendar",
          "spendDay",
          "entries",
          "sample",
          "secret",
        ].includes(op)
      )
        await call("state");
      return j;
    } catch (e) {
      fail(String(e));
      return null;
    } finally {
      if (op !== "model") wait(false);
    }
  }
  useEffect(() => {
    call("state");
  }, []);
  useEffect(() => {
    if (!s?.family.pricing.configured || !s.family.pricing.enabled) return;
    const controller = new AbortController();
    let pending = false;
    async function update() {
      if (!s || pending || document.visibilityState !== "visible") return;
      pending = true;
      try {
        const response = await fetch("/api", {
          method: "POST",
          signal: controller.signal,
          headers: { "Content-Type": "application/json", "X-CSRF": s.csrf },
          body: JSON.stringify({ op: "refreshQuotes", rev: s.rev }),
        });
        if (!response.ok) return;
        const fresh: State = await response.json();
        set((prev) =>
          prev &&
          prev.rev === fresh.rev &&
          prev.csrf === fresh.csrf &&
          prev.day === fresh.day
            ? { ...prev, family: fresh.family, plans: fresh.plans }
            : prev,
        );
      } catch {
        if (!controller.signal.aborted)
          fail("Quote refresh failed. Check the price timestamps.");
      } finally {
        pending = false;
      }
    }
    update();
    const timer = setInterval(update, 60000);
    document.addEventListener("visibilitychange", update);
    return () => {
      controller.abort();
      clearInterval(timer);
      document.removeEventListener("visibilitychange", update);
    };
  }, [
    s?.rev,
    s?.csrf,
    s?.family.pricing.enabled,
    s?.family.pricing.configured,
  ]);
  const alert = error && (
    <div role="alert">
      {error}
      <button onClick={() => fail("")}>
        <X size={16} />
      </button>
    </div>
  );
  if (!s)
    return (
      <main>
        <Logo />
        {alert}
        {login ? (
          <form
            className="panel narrow"
            onSubmit={(e) => {
              e.preventDefault();
              const data = Object.fromEntries(new FormData(e.currentTarget));
              if (activation && data.password !== ownerPassword) {
                fail("Passwords do not match.");
                return;
              }
              call(
                "login",
                activation
                  ? {
                      user: "Owner",
                      password: data.password,
                      token: activation,
                    }
                  : data,
              );
            }}
          >
            <h1>
              {activation ? "Create your household" : "Private household"}
            </h1>
            {activation ? (
              <>
                <p>
                  This Mac stores both adults’ accounts, balances and statements
                  together. Choose a unique owner password. This setup window
                  expires in 15 minutes. Reopen the app for a new window.
                </p>
                <label>
                  Owner password · at least 14 characters
                  <input
                    name="password"
                    type="password"
                    autoComplete="new-password"
                    required
                    minLength={14}
                    maxLength={128}
                  />
                </label>
                <label>
                  Confirm password
                  <input
                    type="password"
                    autoComplete="new-password"
                    value={ownerPassword}
                    onChange={(e) => enterPassword(e.target.value)}
                    required
                  />
                </label>
              </>
            ) : (
              <>
                <select name="user" aria-label="Member">
                  <option>Owner</option>
                  <option>Partner</option>
                </select>
                {["password", "code", "token"].map((k, i) => (
                  <label key={k}>
                    {
                      [
                        "Password · minimum 14 characters",
                        "Authenticator code if enrolled",
                        "Activation code on first use",
                      ][i]
                    }
                    <input name={k} type="password" required={!i} />
                  </label>
                ))}
              </>
            )}
            <button className="primary">
              {activation ? "Create owner account" : "Sign in"}
            </button>
          </form>
        ) : (
          "Loading household…"
        )}
      </main>
    );
  const props = {
      s,
      go: (i: number) => {
        go(i);
        scrollTo(0, 0);
      },
      call,
    },
    View = [Today, Flow, Wealth, Statements, Lab, Review][page];
  return (
    <>
      <aside>
        <Logo />
        <small className="section">Workspace</small>
        <nav>
          {nav.map((x, i) => {
            let Icon = icons[i];
            return (
              <button
                key={x}
                aria-current={page === i ? "page" : undefined}
                onClick={() => {
                  go(i);
                  fail("");
                  scrollTo(0, 0);
                }}
              >
                <Icon size={19} />
                {x}
              </button>
            );
          })}
        </nav>
        <footer>
          <ShieldCheck size={17} /> Local workspace
        </footer>
      </aside>
      <main>
        <header>
          <div>
            <h1>{page === 0 ? "Family overview" : nav[page]}</h1>
            <span className="muted">
              <CalendarDays size={15} /> {date(s.day)}
            </span>
          </div>
          <div className="tools">
            {s.demo && (
              <span
                title="Synthetic only. Never import personal data."
                className="badge"
              >
                Demo
              </span>
            )}
            <button
              title={mask ? "Show finances" : "Hide finances"}
              onClick={() => hide(!mask)}
            >
              {mask ? <Eye /> : <EyeOff />}
            </button>
            {s.demo ? (
              <button
                className="avatar"
                title="Switch demo partner"
                onClick={() =>
                  call("login", { user: s.user === "Alex" ? "Sam" : "Alex" })
                }
              >
                {s.user}
              </button>
            ) : (
              <button title="Sign out" onClick={() => call("logout")}>
                <LogOut />
              </button>
            )}
          </div>
        </header>
        {alert}
        {busy && <progress />}
        {mask ? (
          <section className="panel">Finances hidden</section>
        ) : (
          <View {...props} />
        )}
      </main>
    </>
  );
}
type CalendarData = { month: string; days: number[] | null; covered: boolean };
type Overview = {
  asOf: string;
  currency: string;
  cash: number | null;
  free: number | null;
  availableCredit: number | null;
  owed: number | null;
  budget: number | null;
  spent: number | null;
  remaining: number | null;
  bills: number | null;
  flexible: number | null;
  discretionary: number | null;
  daysLeft: number;
};
function Credit({ s, call }: Props) {
  if (s.family.cards)
    return (
      <section className="panel creditForm">
        <h2>Imported credit cards</h2>
        {s.accounts
          .filter((a) => a.kind === "Credit Card" && !a.closed)
          .map((a) => (
            <Line
              key={a.id}
              name={a.name + " · " + a.owner}
              value={
                fmt(-a.balance, a.currency) +
                " owed · " +
                (a.limit == null
                  ? "Limit unknown"
                  : fmt(a.limit, a.currency) + " limit")
              }
            />
          ))}
        <p>
          Update limits and payments in Statements. Imported cards replace the
          manual estimate.
        </p>
      </section>
    );
  const c = s.credit;
  return (
    <form
      className="panel creditForm"
      onSubmit={async (e) => {
        e.preventDefault();
        const data = new FormData(e.currentTarget);
        await call("credit", {
          limit: cents(String(data.get("limit"))),
          owed: cents(String(data.get("owed"))),
        });
      }}
    >
      <h2>Revolving credit</h2>
      <p>
        Enter combined card and credit line balances in USD. Borrowing capacity
        never increases spendable cash. Include minimum payments in Joint
        review.
      </p>
      <div className="fields">
        {["limit", "owed"].map((k, i) => (
          <label key={k}>
            {i ? "Outstanding debt" : "Combined limit"}
            <input
              name={k}
              type="number"
              step=".01"
              min="0"
              required
              defaultValue={c ? (i ? c.owed : c.limit) / 100 : ""}
            />
          </label>
        ))}
      </div>
      <button className="primary">Update credit</button>{" "}
      {c && (
        <span>
          As of {date(c.day)} ·{" "}
          {c.owed > c.limit
            ? fmt(c.owed - c.limit) + " over limit"
            : c.limit
              ? Math.round((100 * c.owed) / c.limit) + "% used"
              : "No credit line"}
        </span>
      )}
    </form>
  );
}
function CashStrip(p: Props) {
  const { s, go } = p,
    o = s.overview,
    [credit, show] = use(false);
  return (
    <>
      <section className="strip">
        <button onClick={() => go(2)}>
          <span>
            <Wallet />
            Cash on hand
          </span>
          <b>{fmt(o.cash)}</b>
          <em>
            {
              s.accounts.filter((a) => !a.closed && cashKinds.includes(a.kind))
                .length
            }{" "}
            cash{" "}
            {s.accounts.filter((a) => !a.closed && cashKinds.includes(a.kind))
              .length === 1
              ? "account"
              : "accounts"}{" "}
            · {s.calendar.covered ? "reconciled" : "partial"}
          </em>
        </button>
        <button onClick={() => show(!credit)} aria-expanded={credit}>
          <span>
            <CreditCard />
            Available credit <ChevronRight />
          </span>
          <b>
            {o.availableCredit === null ? "Add limit" : fmt(o.availableCredit)}
          </b>
          <em>
            {o.owed === null ? "Update debt balance" : fmt(o.owed) + " owed"}
          </em>
        </button>
        <button className="liquid" onClick={() => go(5)}>
          <span>
            <ShieldCheck />
            {o.free !== null && o.free < 0
              ? "Reserve shortfall"
              : "Available cash"}
          </span>
          <b>{o.free === null ? "Review" : fmt(Math.abs(o.free))}</b>
          <em>After bills & reserve · 30 days</em>
        </button>
      </section>
      {credit && <Credit {...p} />}
    </>
  );
}
const monthLabel = (m: string) =>
  new Date(m + "-01T12:00").toLocaleDateString("en-US", {
    month: "long",
    year: "numeric",
  });
function Heat({ s, call }: Props) {
  const [cal, set] = use(s.calendar),
    [selected, pick] = use(0),
    [rows, load] = use<[string, number, string][]>([]),
    [pending, wait] = use(false);
  const { days, month } = cal;
  const first = new Date(month + "-01T12:00"),
    offset = (first.getDay() + 6) % 7;
  const last =
    month === s.day.slice(0, 7) ? Number(s.day.slice(-2)) : days?.length || 0;
  const max = Math.max(1, ...(days || [])),
    peak = (days || []).indexOf(max) + 1;
  async function shift(n: number) {
    const d = new Date(first);
    d.setDate(1);
    d.setMonth(d.getMonth() + n);
    wait(true);
    const next = await call("calendar", {
      month: d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0"),
    });
    wait(false);
    if (next) {
      set(next);
      pick(0);
      load([]);
    }
  }
  async function inspect(i: number) {
    pick(i);
    load([]);
    wait(true);
    const r = await call("spendDay", {
      day: month + "-" + String(i).padStart(2, "0"),
    });
    load(r?.rows || []);
    wait(false);
  }
  return (
    <section className="panel heat">
      <h2>
        Daily spending{" "}
        <span className="arrows">
          <button
            aria-label="Previous month"
            disabled={pending}
            onClick={() => shift(-1)}
          >
            ‹
          </button>
          <span>{monthLabel(month)}</span>
          <button
            aria-label="Next month"
            disabled={pending || month === s.day.slice(0, 7)}
            onClick={() => shift(1)}
          >
            ›
          </button>
        </span>
      </h2>
      {days ? (
        <>
          <div className="week">
            {["M", "T", "W", "T", "F", "S", "S"].map((d, i) => (
              <span key={i}>{d}</span>
            ))}
          </div>
          <div className="tiles">
            {Array.from({ length: offset }, (_, i) => (
              <i key={"gap" + i} />
            ))}
            {days.map((v, i) => {
              let n = i + 1,
                level =
                  n > last
                    ? "future"
                    : v < 0
                      ? "refund"
                      : v === 0
                        ? cal.covered
                          ? "zero"
                          : "future"
                        : v >= max * 0.5
                          ? "l5"
                          : v >= max * 0.15
                            ? "l4"
                            : v >= max * 0.04
                              ? "l3"
                              : v >= max * 0.02
                                ? "l2"
                                : "l1";
              return (
                <button
                  aria-label={
                    monthLabel(month) +
                    " day " +
                    n +
                    " " +
                    (n > last ? "future" : fmt(v))
                  }
                  key={n}
                  className={level}
                  aria-pressed={selected === n}
                  disabled={pending || n > last}
                  onClick={() => inspect(n)}
                >
                  <b>{n}</b>
                  <span>{n > last || !v ? "" : fmt(v)}</span>
                </button>
              );
            })}
          </div>
          <div className="scale">
            <span>{cal.covered ? "Net of refunds" : "Partial coverage"}</span>
            Less{" "}
            {["zero", "l1", "l2", "l3", "l4", "l5"].map((x) => (
              <i key={x} className={x} />
            ))}{" "}
            More
          </div>
          {selected ? (
            <div className="dayDetail">
              <Line
                name={
                  monthLabel(month).split(" ")[0] +
                  " " +
                  selected +
                  " · recorded"
                }
                value={fmt(days[selected - 1])}
              />
              {!pending && !rows.length && <p>No recorded expenses</p>}
              {rows.map(([m, v, c], i) => (
                <Line key={i} name={m} value={fmt(v, c)} />
              ))}
              {rows.length === 100 && <p>First 100 entries</p>}
            </div>
          ) : peak ? (
            <button className="peak" onClick={() => inspect(peak)}>
              Peak day · {monthLabel(month).split(" ")[0]} {peak} · {fmt(max)}{" "}
              <ChevronRight />
            </button>
          ) : (
            <p>No spending recorded</p>
          )}
        </>
      ) : (
        <p>Refresh FX to view spending</p>
      )}
    </section>
  );
}
function Budget({ s, go }: Props) {
  const o = s.overview,
    b = o.budget,
    v = o.spent,
    r = o.remaining,
    f = o.flexible,
    cap = o.discretionary;
  const pct = b && v !== null ? Math.round((100 * v) / b) : 0;
  const spent = Math.min(100, Math.max(0, pct)),
    reserved = b ? Math.min(100 - spent, (100 * (o.bills || 0)) / b) : 0;
  return (
    <section className="panel budget">
      <h2>
        Monthly budget
        <button onClick={() => go(5)}>
          Edit <ChevronRight />
        </button>
      </h2>
      {b === null ? (
        <button onClick={() => go(5)}>Set your spending limit</button>
      ) : r === null ? (
        <p>Reconcile this month before using the budget.</p>
      ) : (
        <>
          <div className="budgetTop">
            <div>
              <em>{r < 0 ? "Over budget" : "Remaining"}</em>
              <strong>{fmt(Math.abs(r))}</strong>
            </div>
            <span className={r < 0 || (f !== null && f < 0) ? "bad" : "good"}>
              {r < 0
                ? "Over limit"
                : f === null
                  ? "Check bills"
                  : f < 0
                    ? "Bills exceed plan"
                    : o.daysLeft + " days left"}
            </span>
          </div>
          <svg
            className="track"
            viewBox="0 0 100 4"
            preserveAspectRatio="none"
            aria-label="Budget allocation"
          >
            <rect width="100" height="4" fill="#e8ece9" />
            <rect
              width={spent}
              height="4"
              fill={r < 0 ? "#a83d27" : "#18796b"}
            />
            <rect x={spent} width={reserved} height="4" fill="#f1b657" />
          </svg>
          <div className="between">
            <span>{b ? pct + "% used" : "Zero limit"}</span>
            {fmt(b)} limit
          </div>
          <Line
            name={
              <>
                <i className="dot" />
                Spent so far
              </>
            }
            value={fmt(v)}
          />
          <Line
            name={
              <>
                <i className="dot bill" />
                Upcoming outflows
              </>
            }
            value={fmt(o.bills)}
          />
          <Line
            name={
              f !== null && f < 0
                ? "Projected overrun"
                : "Left after commitments"
            }
            value={fmt(f)}
          />
          {cap !== null && (
            <div className="pace">
              <b>{fmt(cap)} available for new spending</b>
              <div>
                {f! > cap ? "Cash reserves are the tighter limit. " : ""}
                {o.daysLeft
                  ? fmt(Math.floor(cap / o.daysLeft)) +
                    " per day from tomorrow if you defer investing."
                  : "Last day of the month."}
              </div>
            </div>
          )}
        </>
      )}
    </section>
  );
}
function Choice({ s, go }: Props) {
  const [amount, change] = use(0);
  const o = s.overview,
    d = s.decision;
  if (o.discretionary === null || d.block || !d.action) return null;
  const cap = o.discretionary,
    spend = Math.min(amount, cap),
    invest = Math.min(d.action, Math.max(0, d.free - spend));
  return (
    <section className="panel split">
      <h2>
        Spend or invest?
        <button onClick={() => go(4)}>
          Explore What-if <ArrowRight />
        </button>
      </h2>
      <p>
        Keep your reserve intact. Try setting aside more for family spending
        before investing.
      </p>
      <div className="between">
        <span>
          New spending<b>{fmt(spend)}</b>
        </span>
        <span>
          Invest up to<b>{fmt(invest)}</b>
        </span>
      </div>
      <input
        type="range"
        aria-label="New spending"
        min="0"
        max={cap}
        value={spend}
        onChange={(e) => change(+e.target.value)}
      />
      <Line
        name="Remaining investment target"
        value={fmt(d.gap + d.action - invest)}
      />
    </section>
  );
}
function Today(p: Props) {
  const { s, go } = p,
    d = s.decision,
    [open, toggle] = use(false);
  const due = [...(s.policy?.events || []), ...s.family.estimates]
    .filter((e) => e.amount < 0 && e.day > s.day && e.day <= d.until)
    .sort((a, b) => a.day.localeCompare(b.day))[0];
  const over = s.overview.flexible !== null && s.overview.flexible < 0;
  const card = s.family.cards ? s.family.credit : s.credit;
  const creditExcess =
    card && card.limit != null && card.day === s.day
      ? Math.max(0, card.owed - card.limit)
      : 0;
  useEffect(() => {
    const sync = () => {
      if (
        document.visibilityState === "visible" &&
        !document.querySelector(".creditForm")
      )
        p.call("state");
    };
    const timer = setInterval(sync, 60000);
    document.addEventListener("visibilitychange", sync);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", sync);
    };
  }, [s.rev, s.user]);
  return (
    <>
      <CashStrip {...p} />
      <button
        className="miniBudget"
        onClick={() =>
          document.querySelector(".budget")?.scrollIntoView({ block: "center" })
        }
      >
        <span>
          Budget ·{" "}
          {s.overview.remaining == null
            ? "Review"
            : fmt(Math.abs(s.overview.remaining)) +
              (s.overview.remaining < 0 ? " over" : " left")}
        </span>
        <span>
          {s.overview.budget != null &&
          s.overview.spent != null &&
          s.overview.budget > 0
            ? Math.round((100 * s.overview.spent) / s.overview.budget) +
              "% used"
            : ""}{" "}
          <ChevronRight />
        </span>
      </button>
      <section className="next">
        <div>
          <small>Today’s decision</small>
          <h2>
            {d.block ||
              (d.free < 0
                ? "Cover a " + fmt(-d.free) + " shortfall"
                : creditExcess
                  ? "Check the credit limit"
                  : over
                    ? "Review spending first"
                    : d.action
                      ? "Invest up to " + fmt(d.action)
                      : "Hold cash for now")}
          </h2>
          <p>
            {d.block
              ? "Complete the missing checks before deciding how much to invest."
              : d.free < 0
                ? "Your projected balance falls below protected cash. Review bills before investing."
                : creditExcess
                  ? fmt(creditExcess) +
                    " over the credit limit. Confirm any extra payments before investing."
                  : over
                    ? "Upcoming outflows put you " +
                      fmt(-s.overview.flexible!) +
                      " over budget. Check the bill schedule before investing."
                    : `${due ? fmt(-due.amount) + " due " + date(due.day).split(",")[0] + ". " : ""}After investing, cash bottoms at ${fmt(d.low)}. ${d.gap ? fmt(d.gap) + " of your target remains." : "Your target is covered."}`}
          </p>
          <button
            onClick={() =>
              d.block ? go(d.block.startsWith("Review") ? 5 : 3) : toggle(!open)
            }
          >
            {d.block
              ? "Review inputs"
              : open
                ? "Hide calculation"
                : "See calculation"}{" "}
            <ArrowRight size={17} />
          </button>
        </div>
      </section>
      {open && !d.block && (
        <section className="panel">
          <h2>How this works</h2>Policy v{s.version} · through {date(d.until)} ·{" "}
          {s.accounts.filter((a) => !a.closed).length} sources reconciled
          {d.points.map(([day, v], i) => (
            <Line
              key={i}
              name={date(day) + " before investing"}
              value={fmt(v)}
            />
          ))}
          <Line
            name="Protected cash"
            value={fmt(s.policy.floor + s.policy.held)}
          />
          <Line name="Contribution room" value={fmt(s.policy.room)} />
          <Line name="Target gap before action" value={fmt(d.gap + d.action)} />
          <Line name="Binding constraint" value={d.constraint} />
          <Line name="Low point after action" value={fmt(d.low)} />
          <p>
            Based on today’s closing cash, which already includes this month’s
            residual. Higher bills reduce room. Waiting preserves liquidity but
            delays investing. Recheck before acting today.
          </p>
          <button onClick={() => go(4)}>
            Compare alternatives <ChevronRight />
          </button>
        </section>
      )}
      <div className="grid">
        <Heat key={s.rev} {...p} />
        <Budget {...p} />{" "}
      </div>
      {!creditExcess && !over && <Choice {...p} />}
      <div className="grid">
        <Allocation {...p} index={0} />
        <Forecast {...p} />
      </div>
      <Activity {...p} limit={4} />
    </>
  );
}
function Line({ name, value }: { name: ReactNode; value: ReactNode }) {
  return (
    <div className="line">
      <span>{name}</span>
      <strong>{value}</strong>
    </div>
  );
}
function Allocation({ s, go, index }: Props & { index: number }) {
  const m = s.months[index];
  let offset = 0;
  return (
    <section className="panel">
      <h2>
        Income allocation{" "}
        <button title="Open cash flow" onClick={() => go(1)}>
          <ChevronRight />
        </button>
      </h2>
      {!m ? (
        "Update FX to continue"
      ) : (
        <>
          <p>
            {
              [
                "Month to date",
                "Last 3 months",
                "Last 12 months",
                "Same month last year",
                "Previous month",
              ][index]
            }{" "}
            · includes card charges
          </p>
          <div className="alloc">
            {m.shares.length > 0 && m.shares.every((v) => v >= 0) && (
              <div className="ring">
                <svg viewBox="0 0 120 120">
                  {m.shares.map((v, i) => {
                    let pos = offset;
                    offset += v;
                    return (
                      <circle
                        key={i}
                        cx="60"
                        cy="60"
                        r="51"
                        pathLength="100"
                        fill="none"
                        stroke={colors[i]}
                        strokeWidth="13"
                        strokeDasharray={Math.max(0, v - 0.65) + " 100"}
                        strokeDashoffset={-pos}
                        transform="rotate(-90 60 60)"
                      />
                    );
                  })}
                </svg>
                <div>
                  <strong>{fmt(m.amounts[0])}</strong>Income
                </div>
              </div>
            )}
            <div>
              {labels.map((l, i) => (
                <div className="legend" key={i}>
                  <svg width="10" height="10">
                    <circle cx="5" cy="5" r="5" fill={colors[i]} />
                  </svg>
                  {l}
                  <b>{m.shares.length ? m.shares[i] + "%" : "—"}</b>
                </div>
              ))}
            </div>
          </div>
          {!m.shares.length && "Ratios need positive income."}
          {s.policy && (
            <Line name="Investing target" value={s.policy.target + "%"} />
          )}
        </>
      )}
    </section>
  );
}
function Forecast({ s, go }: Props) {
  const d = s.decision;
  return (
    <section className="panel">
      <h2>
        Cash outlook
        <button title="Open wealth" onClick={() => go(2)}>
          <ChevronRight />
        </button>
      </h2>
      <p>Next 30 days · before action</p>
      {s.family.expected != null && s.family.estimates.length > 0 && (
        <>
          <Line name="Estimated ending cash" value={fmt(s.family.expected)} />
          <p>
            Includes expected income. The reserve chart below counts only
            confirmed income and includes estimated cash outflows.
          </p>
        </>
      )}
      <strong className="big">{fmt(s.cash)}</strong> available today
      {d.block ? (
        <p>{d.block}</p>
      ) : (
        <Chart
          points={d.points}
          floor={s.policy.floor + s.policy.held}
          until={d.until}
        />
      )}
    </section>
  );
}
function Chart({
  points,
  floor,
  until,
}: {
  points: [string, number][];
  floor: number;
  until: string;
}) {
  let data = [...points, [until, points.at(-1)![1]] as [string, number]],
    vs = [floor, ...data.map((x) => x[1])],
    hi = Math.max(...vs),
    lo = Math.min(...vs),
    y = (v: number) => 18 + (76 * (hi - v)) / (hi - lo || 1),
    x = (d: string) =>
      6 + (345 * (Date.parse(d) - Date.parse(data[0][0]))) / 2592000000;
  let path =
    "M6 " +
    y(data[0][1]) +
    data.map(([d, v]) => " H" + x(d) + " V" + y(v)).join("");
  return (
    <>
      <svg className="chart" viewBox="0 0 360 115" aria-label="Cash projection">
        <defs>
          <linearGradient id="area" x2="0" y2="1">
            <stop stopColor="#99d9c6" stopOpacity=".6" />
            <stop offset="1" stopColor="#99d9c6" stopOpacity=".04" />
          </linearGradient>
        </defs>
        <path d={path + "V110H6Z"} fill="url(#area)" />
        <path d={path} stroke="#157b6b" strokeWidth="3" fill="none" />
        <path
          d={"M0 " + y(floor) + "h360"}
          stroke="#ab741b"
          strokeDasharray="5 4"
        />
        {data.map(([d, v], i) => (
          <circle key={i} cx={x(d)} cy={y(v)} r="4" fill="#107567" />
        ))}
      </svg>
      <div className="between">
        <span>Today</span>
        {date(until)}
      </div>
      <Line name="Protected floor" value={fmt(floor)} />
      <details>
        <summary>Daily changes</summary>
        {data.map(([d, v], i) => (
          <Line key={i} name={date(d)} value={fmt(v)} />
        ))}
      </details>
    </>
  );
}
function Activity({ s, call, limit = 100 }: Props & { limit?: number }) {
  const [rows, set] = use<Row[]>([]);
  useEffect(() => {
    call("entries").then((r) => set(r?.rows || []));
  }, [s.rev]);
  return (
    <section className="panel">
      <h2>
        Recent entries <span className="muted">Journal</span>
      </h2>
      {!rows.length && "No entries yet."}
      {rows.slice(0, limit).map(([day, m, v, k, c, id, b], i) => (
        <details key={i}>
          <summary>
            {v > 0 ? <ArrowDownLeft /> : <ArrowUpRight />}
            <span>
              {m}
              <em>
                {date(day)} · {k}
              </em>
            </span>
            <strong>{fmt(v, c)}</strong>
          </summary>
          {s.accounts.find((a) => a.id === id)?.name} · Batch {b}
        </details>
      ))}
    </section>
  );
}
function Flow(p: Props) {
  const [i, set] = use(0),
    m = p.s.months[i],
    t = p.s.policy?.target;
  return (
    <>
      <select
        aria-label="Period"
        value={i}
        onChange={(e) => set(+e.target.value)}
      >
        {[
          "This month",
          "3 months",
          "12 months",
          "Last year",
          "Previous month",
        ].map((x, j) => (
          <option key={j} value={j}>
            {x}
          </option>
        ))}
      </select>
      <div className="grid">
        <Allocation {...p} index={i} />
        {m && (
          <section className="panel">
            <h2>Cash breakdown</h2>
            {[
              "Take-home",
              ...labels,
              "Other funding",
              "Unmatched transfers",
            ].map((x, j) => (
              <Line
                key={j}
                name={x}
                value={fmt([...m.amounts, m.other, m.transfers][j])}
              />
            ))}
            {m.shares.length > 0 && t != null && (
              <p>
                Investing vs target · {(m.shares[1] - t).toFixed(1)} pp ·{" "}
                {fmt(m.amounts[2] - Math.round((m.amounts[0] * t) / 100))}
              </p>
            )}
          </section>
        )}
      </div>
      <Activity {...p} />
    </>
  );
}
function Realized({ sales, currency }: { sales: Sale[]; currency: string }) {
  if (!sales.length) return null;
  return (
    <details>
      <summary>
        Realized gain / loss ·{" "}
        {fmt(
          sales.reduce((v, x) => v + x.gain, 0),
          currency,
        )}
      </summary>
      {sales.map((x) => (
        <Line
          key={x.id}
          name={
            <span>
              {x.symbol} · {x.lot} · {x.quantity} units
              <em>
                {x.acquired} → {x.day}
              </em>
              <em>
                Cost {fmt(x.basis, currency)} · Proceeds{" "}
                {fmt(x.proceeds, currency)}
              </em>
            </span>
          }
          value={fmt(x.gain, currency)}
        />
      ))}
    </details>
  );
}
function HoldingControls({
  a,
  p,
  call,
}: {
  a: Account;
  p: Holding;
  call: Call;
}) {
  return (
    <details>
      <summary>{p.symbol} · Pricing and return</summary>
      <form
        key={JSON.stringify([p.quote, p.override])}
        onSubmit={async (e) => {
          e.preventDefault();
          const data = new FormData(e.currentTarget);
          const rate = String(data.get("rate") || "");
          await call("holdingSettings", {
            id: a.id,
            symbol: p.symbol,
            quote: String(data.get("quote") || "")
              .trim()
              .toUpperCase(),
            rate: rate === "" ? null : cents(rate),
          });
        }}
      >
        {p.symbol !== "CASH" && (
          <>
            <p>
              Enter a ticker to send it to Twelve Data for automatic pricing.
              Use ticker:exchange for a specific listing. Clear to use the
              statement price.
            </p>
            <label>
              Quote ticker for {p.symbol}
              <input
                name="quote"
                defaultValue={p.quote || ""}
                placeholder="Statement only"
              />
            </label>
          </>
        )}
        <label>
          Annual return for {p.symbol} (%)
          <input
            name="rate"
            type="number"
            min="-100"
            max="100"
            step=".01"
            defaultValue={p.override == null ? "" : p.override / 100}
            placeholder="Use imported or scenario rate"
          />
        </label>
        <button>Save {p.symbol} settings</button>
      </form>
    </details>
  );
}
function PositionList({
  items,
  currency,
}: {
  items: Holding[];
  currency: string;
}) {
  const value = items.reduce((sum, p) => sum + p.value, 0);
  return (
    <div>
      <h3>Holdings · {items.length}</h3>
      {items.map((p) => (
        <Line
          key={p.symbol}
          name={
            <span>
              {p.symbol}
              <em>
                {p.quantity} × {p.price} {currency}
                {value
                  ? " · " + ((p.value / value) * 100).toFixed(1) + "%"
                  : ""}
              </em>
              {p.status && (
                <em>
                  {p.status}
                  {p.asof
                    ? " · " +
                      new Date(p.asof * 1000).toLocaleString() +
                      " · statement " +
                      p.statementPrice
                    : p.quote
                      ? " · using statement price"
                      : ""}
                </em>
              )}
              <em>
                Annual return ·{" "}
                {p.rate == null ? "Scenario rate" : p.rate / 100 + "%"}
              </em>
              {p.basis != null && (
                <em>
                  Cost {fmt(p.basis, currency)} · Gain / loss{" "}
                  {fmt(p.value - p.basis, currency)}
                </em>
              )}
            </span>
          }
          value={fmt(p.value, currency)}
        />
      ))}
      <Line name="Position value" value={fmt(value, currency)} />
      {items
        .filter((p) => p.lots?.length)
        .map((p) => (
          <details key={p.symbol}>
            <summary>
              {p.symbol} · {p.lots!.length} open tax lots
            </summary>
            {p.lots!.map((l) => (
              <Line
                key={l.id}
                name={
                  <span>
                    {l.id} · {l.acquired}
                    <em>
                      {l.quantity} units · Cost {fmt(l.basis, currency)}
                    </em>
                  </span>
                }
                value={
                  l.value == null
                    ? fmt(l.basis, currency)
                    : fmt(l.value - l.basis, currency) + " unrealized"
                }
              />
            ))}
          </details>
        ))}
    </div>
  );
}
function PaymentTable({
  rows,
  currency,
  apr,
}: {
  rows: Installment[];
  currency: string;
  apr?: string;
}) {
  const last = rows.at(-1)!;
  const interest = rows.reduce((sum, p) => sum + p.interest, 0);
  return (
    <div>
      <h3>{apr != null ? apr + "% fixed annual rate" : "Lender schedule"}</h3>
      <Line
        name={"Next payment · " + rows[0].day}
        value={fmt(rows[0].payment, currency)}
      />
      <Line name="Remaining interest" value={fmt(interest, currency)} />
      <Line
        name={"Final payment · " + last.day}
        value={fmt(last.payment, currency)}
      />
      <details>
        <summary>Amortization schedule · {rows.length} payments</summary>
        <div className="schedule">
          <table>
            <thead>
              <tr>
                {["Due", "Payment", "Principal", "Interest", "Balance"].map(
                  (x) => (
                    <th key={x}>{x}</th>
                  ),
                )}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.day}>
                  <th scope="row">{r.day}</th>
                  {[r.payment, r.principal, r.interest, r.balance].map(
                    (v, i) => (
                      <td key={i}>{fmt(v, currency)}</td>
                    ),
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
function FamilyGraph({ s, call }: Props) {
  const f = s.family,
    t = f.totals;
  const account = (id: string) => s.accounts.find((a) => a.id === id);
  return (
    <>
      <section className="panel">
        <h2>
          Family net worth{" "}
          <span>{f.current ? "Reconciled" : "Partial balances"}</span>
        </h2>
        {!t ? (
          <p>Update FX to combine balances.</p>
        ) : (
          <>
            <strong className="big">{fmt(t.net)}</strong>
            <p>
              Across tracked accounts · USD · ledger date {date(s.day)}
              {f.pricing.enabled ? " · quote dates below" : ""}
            </p>
            <div className="fields">
              {Object.entries(f.owners).map(([owner, b]) => (
                <div key={owner}>
                  <h3>
                    {owner} · {fmt(b.cash + b.investments - b.debt)}
                  </h3>
                  {s.accounts
                    .filter((a) => a.owner === owner && !a.closed)
                    .map((a) => (
                      <Line
                        key={a.id}
                        name={
                          <span>
                            {a.name}
                            <em>
                              {a.kind} · {a.through || "Pending"}
                            </em>
                          </span>
                        }
                        value={fmt(
                          f.pricing.portfolio[a.id]?.value ?? a.balance,
                          a.currency,
                        )}
                      />
                    ))}
                </div>
              ))}
            </div>
            <Line name="Liquid cash" value={fmt(t.cash)} />
            <Line name="Investments" value={fmt(t.investments)} />
            <Line name="Debt outstanding" value={fmt(t.debt)} />
            <p>
              Shared balances count once. Only imported or manually created
              accounts enter net worth. Manual credit estimates are excluded.
            </p>
          </>
        )}
        {Object.keys(f.pricing.portfolio).length > 0 && (
          <p>
            {f.pricing.configured
              ? "Quote requests are cached for five minutes. Prices may be delayed."
              : "Statement pricing · set TWELVE_DATA_API_KEY on the server to enable optional quotes."}
          </p>
        )}
        {f.combined.length > 0 && (
          <>
            <h3>Holdings across accounts</h3>
            {f.combined.map((x) => (
              <Line
                key={x.currency + x.symbol}
                name={
                  <span>
                    {x.symbol} · {x.quantity} units
                    <em>
                      {x.sources.map((id) => account(id)?.name).join(" · ")}
                    </em>
                    {x.basis != null && (
                      <em>Gain / loss {fmt(x.value - x.basis, x.currency)}</em>
                    )}
                  </span>
                }
                value={fmt(x.value, x.currency)}
              />
            ))}
          </>
        )}
        {s.accounts
          .filter((a) => !a.closed && (a.holdings?.length || a.schedule))
          .map((a) => (
            <section className="instrument" key={a.id}>
              <h3>
                {a.owner} · {a.name} · {a.currency}
              </h3>
              <p>Statement through {a.through}</p>
              {!!a.holdings?.length && (
                <>
                  <PositionList
                    items={f.pricing.portfolio[a.id].holdings}
                    currency={a.currency}
                  />
                  {f.pricing.portfolio[a.id].holdings.map((p) => (
                    <HoldingControls key={p.symbol} a={a} p={p} call={call} />
                  ))}
                </>
              )}
              {a.schedule && (
                <PaymentTable
                  rows={a.schedule}
                  currency={a.currency}
                  apr={a.contract?.apr}
                />
              )}
            </section>
          ))}
        {s.accounts.map((a) => {
          const sales = s.batches
            .filter((b) => b.source === a.id && !b.undone)
            .flatMap((b) => b.sales || []);
          return sales.length ? (
            <section key={a.id}>
              <h3>{a.name} · Sales</h3>
              <Realized sales={sales} currency={a.currency} />
            </section>
          ) : null;
        })}
        {f.links.length > 0 && (
          <details>
            <summary>Likely transfers · {f.links.length}</summary>
            <p>Unique same-day matches in the last year · latest 50</p>
            {f.links.map((x, i) => (
              <Line
                key={i}
                name={
                  x.day +
                  " · " +
                  account(x.sender)?.name +
                  " → " +
                  account(x.receiver)?.name
                }
                value={fmt(x.amount, x.currency)}
              />
            ))}
          </details>
        )}
      </section>
      <section className="panel">
        <h2>Recurring income & expenses</h2>
        {f.recurring.length === 0 && (
          <p>
            Import at least three similar payments from the same account to
            detect a pattern.
          </p>
        )}
        {f.recurring.map((r, i) => (
          <Line
            key={i}
            name={
              <span>
                {r.name} · {r.cadence}
                <em>
                  {account(r.source)?.name} · next {r.next}
                  {!r.cash ? " · noncash" : ""}
                </em>
              </span>
            }
            value={fmt(r.amount)}
          />
        ))}
        <p>
          Estimated from the last three amounts. Confirmed events take priority.
          Noncash charges have no direct impact on the cash outlook.
        </p>
        {f.estimates.length > 0 && (
          <>
            <h3>Upcoming estimates & statement payments</h3>
            {f.estimates.map((e, i) => (
              <Line
                key={i}
                name={e.day + " · " + e.name}
                value={fmt(e.amount)}
              />
            ))}
          </>
        )}
      </section>
    </>
  );
}
function Wealth(p: Props) {
  const { s } = p;
  return (
    <>
      <FamilyGraph {...p} />
      <div className="grid">
        <Forecast {...p} />
        <section className="panel">
          <h2>Liquid cash</h2>
          {s.accounts
            .filter((a) => !a.closed && cashKinds.includes(a.kind))
            .map((a) => (
              <Line
                key={a.id}
                name={a.owner + " · " + a.name}
                value={fmt(a.balance, a.currency)}
              />
            ))}
          {s.cash != null && s.months[0]?.amounts[1] > 0 && (
            <p>
              {(s.cash / s.months[0].amounts[1]).toFixed(1)} months at this
              month’s recorded spending. Partial months can overstate runway.
            </p>
          )}
          <p>
            Cash only. Investment values and outstanding loans are excluded.
          </p>
        </section>
      </div>
      <Activity {...p} />
    </>
  );
}
function Field({
  title,
  v,
  set,
  type = "number",
}: {
  title: string;
  v: string | number;
  set: (v: string) => void;
  type?: string;
}) {
  return (
    <label>
      {title}
      <input
        required
        type={type}
        onBlur={(e) => {
          if (type === "number") e.currentTarget.value = String(v);
        }}
        step={type === "number" ? "any" : undefined}
        {...(type === "number" ? { defaultValue: v } : { value: v })}
        onChange={(e) => set(e.target.value)}
      />
    </label>
  );
}
function Statements(p: Props) {
  const { s, call } = p,
    [id, choose] = use(s.accounts[0]?.id || ""),
    a = s.accounts.find((x) => x.id === id);
  return (
    <>
      <section className="panel">
        <h2>Monthly inbox</h2>
        <p>
          {s.demo
            ? "Evaluation only. Use invented statements."
            : "Review every balance before confirming. Original files are discarded."}
        </p>
        <InboxFiles {...p} a={a} choose={choose} />
        <h3>Family accounts</h3>
        {s.accounts.map((x) => (
          <button
            className="account"
            key={x.id}
            aria-pressed={x.id === id}
            onClick={() => choose(x.id)}
          >
            {x.name} · {x.kind} · {x.currency} · {x.owner}
            <em>
              {x.start} → Through {x.closed || x.through || "Pending"} ·{" "}
              {x.closed
                ? "Closed"
                : x.stale || x.through !== s.day
                  ? "Reconcile"
                  : "Reconciled"}
            </em>
          </button>
        ))}
        <details open={!a}>
          <summary>
            <Plus /> Add account
          </summary>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              const f = e.currentTarget,
                data = Object.fromEntries(new FormData(f));
              if (
                await call("account", {
                  ...data,
                  opening: cents(String(data.opening)),
                })
              )
                f.reset();
            }}
          >
            <label>
              Account name
              <input name="name" required />
            </label>
            {Object.entries({
              currency: ["USD", "INR"],
              owner: [
                "Shared",
                ...(s.demo ? ["Alex", "Sam"] : ["Owner", "Partner"]),
              ],
              kind: accountKinds,
            }).map(([k, v]) => (
              <label key={k}>
                {k}
                <select name={k}>
                  {v.map((x) => (
                    <option key={x}>{x}</option>
                  ))}
                </select>
              </label>
            ))}
            <label>
              First day
              <input
                name="start"
                type="date"
                defaultValue={s.day.slice(0, 8) + "01"}
                required
              />
            </label>
            <label>
              Opening balance
              <input type="number" step=".01" name="opening" required />
            </label>
            <button className="primary">Create account</button>
          </form>
        </details>
        {s.accounts.some((a) => a.currency === "INR") && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              call("fx", {
                fx: Math.round(
                  Number(new FormData(e.currentTarget).get("fx")) * 1e6,
                ),
              });
            }}
          >
            <label>
              USD per INR today
              <input name="fx" type="number" step=".000001" required />
            </label>
            <button>Update FX</button>
          </form>
        )}
      </section>
      {a && !a.closed && (
        <details open>
          <summary>Manual verification · {a.name}</summary>
          <Import
            key={a.id + s.rev}
            {...p}
            a={a}
            done={choose}
            mapping={a.mapping}
          />
        </details>
      )}
      <section className="panel">
        <h2>Statement history</h2>
        {[...s.batches].reverse().map((b) => (
          <Line
            key={b.id}
            name={
              (s.accounts.find((x) => x.id === b.source)?.name ||
                b.accountName) +
              " · " +
              b.end +
              " · " +
              b.count +
              " entries"
            }
            value={
              b.undone ? (
                "Reversed"
              ) : (
                <button
                  onClick={() =>
                    confirm("Append a reversal for this statement?") &&
                    call("undo", { id: b.id })
                  }
                >
                  Undo
                </button>
              )
            }
          />
        ))}
      </section>
    </>
  );
}
type Discovery = {
  rows: Row[];
  source: string;
  match: string;
  currency: string;
  info: {
    institution?: string;
    account_name?: string;
    opening?: number;
    closing?: number;
    start?: string;
    end?: string;
    owner?: string;
    kind?: string;
    status?: string;
    holdings?: Omit<Holding, "value">[];
    sales?: Omit<Sale, "gain" | "basis" | "acquired">[];
    snapshotOnly?: boolean;
    installments?: Pick<Installment, "day" | "principal" | "interest">[];
    apr?: string;
    months?: number;
    limit?: number;
    payment?: number;
    due?: string;
  };
};
const importHints: Record<string, string> = {
  sheet: "Choose a visible worksheet with one transaction table.",
  columns:
    "Check the header names below. Use Date, Description and either Amount or separate Debit and Credit columns.",
  workbook:
    "Open the workbook in Excel and save an unprotected, values-only .xlsx copy without macros or external links.",
  cells:
    "The sheet has formulas, errors or unsupported cells. Paste the transaction table as values into a new workbook.",
  order: "Choose the date order printed on this statement.",
  date: "Check the transaction dates and remove any summary rows from the table.",
  year: "These dates have no year. Enter the year only if all entries are in the same year.",
  amount:
    "Check amounts for missing values, conflicting signs or more than two decimal places.",
  currency: "Choose the currency shown on this statement.",
  mixed:
    "Choose the matching currency. Each file must use only USD or only INR.",
  password:
    "Enter the PDF password to unlock it on this Mac. It won’t be saved.",
  scan: "At least one page has no readable text. Use a searchable PDF or export transaction activity as Excel or CSV.",
  summary:
    "This PDF shows spending totals. I couldn’t find individual dated transactions. Download transaction activity for one account as CSV or Excel, or choose a statement with itemized purchases.",
  noRows:
    "No dated transactions were found. Choose a statement with dates, descriptions and amounts, or export individual transactions as Excel or CSV.",
  failed:
    "The reader stopped before it could return a preview. Check the file and try again.",
  incomplete:
    "Some dated rows could not be read. To avoid skipping entries, use a complete transaction export in Excel or CSV.",

  layout:
    "The transaction table couldn’t be read reliably. Try a searchable PDF with dates and amounts on each line, or a spreadsheet export.",
  alignment:
    "The debit and credit columns or running balances don’t line up. Use an Excel export to verify the signs.",
  size: "Use a file up to 2 MB, 30 PDF pages and 10,000 transactions.",
  aiLogin:
    "Your AWS sign-in has expired. Run aws sso login for the MoneyMotion profile, then try AI extraction again.",
  aiMask:
    "Some account numbers could not be masked, so nothing was sent. Use the bank’s Excel or CSV export.",
  aiConfig:
    "AI extraction is not set up correctly on this Mac. Check extractor.json.",
  aiLocal:
    "The local model server isn’t reachable, so nothing was extracted. Start it on this Mac, then try AI extraction again.",
  aiFailed:
    "AI extraction didn’t return usable transactions. Try again or use the bank’s Excel or CSV export.",
};
const aiRetry = [
  "layout",
  "noRows",
  "incomplete",
  "alignment",
  "workbook",
  "aiLogin",
  "aiLocal",
  "aiFailed",
];
function encode(f: File) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(f);
  });
}
type ReadOptions = {
  currency?: string;
  order?: string;
  sheet?: string;
  year?: string;
  password?: string;
};
function InboxFiles({
  s,
  call,
  a,
  choose,
}: Props & { a?: Account; choose: (id: string) => void }) {
  const [files, pick] = use<File[]>([]),
    [data, set] = use<Discovery>(),
    [mapping, map] = use(a?.mapping || {}),
    [options, configure] = use<ReadOptions>({}),
    [sheets, list] = use<string[]>([]),
    [issue, report] = use(""),
    [reading, busy] = use(false),
    [reverse, flip] = use(false),
    [aiFrom, fromAi] = use("");
  const file = files[0];
  const binary = file && /\.(pdf|xlsx?)$/i.test(file.name);
  useEffect(() => {
    map(a?.mapping || {});
  }, [a]);
  const pdfFile = file && /\.pdf$/i.test(file.name);
  const blocked =
    ["scan", "summary", "noRows", "size", "incomplete", "alignment"].includes(
      issue,
    ) || !!(pdfFile && issue === "layout");
  const correction = [
    "year",
    "order",
    "currency",
    "sheet",
    "password",
    "columns",
    "date",
    "mixed",
  ].includes(issue);
  // Offer AI only where local readers failed on layout, never for scans or passwords.
  const aiEligible =
    !!s.extractor &&
    !!file &&
    !aiFrom &&
    /\.(pdf|xlsx?)$/i.test(file.name) &&
    aiRetry.includes(issue);
  async function convert() {
    if (!file) return;
    busy(true);
    try {
      const response = await call("convert", {
        file: await encode(file),
        options,
      });
      if (response?.file) {
        const bytes = Uint8Array.from(atob(response.file), (c) =>
          c.charCodeAt(0),
        );
        const source = file.name;
        next(
          new File([bytes], source.replace(/\.[^.]+$/, "") + " (AI).csv", {
            type: "text/csv",
          }),
        );
        fromAi(source);
      } else report(response?.problem || "aiFailed");
    } catch {
      report("aiFailed");
    } finally {
      busy(false);
    }
  }
  function next(replacement?: File) {
    fromAi("");
    set(undefined);
    report("");
    list([]);
    configure({});
    flip(false);
    pick(replacement ? [replacement, ...files.slice(1)] : files.slice(1));
  }
  async function read(f: File, settings: ReadOptions) {
    if (f.size > 2000000 || !f.size) {
      report("size");
      return;
    }
    busy(true);
    report("");
    try {
      const body = await encode(f);
      const response = await call("discover", {
        file: body,
        mapping,
        options: settings,
      });
      if (response?.sheets) {
        list(response.sheets);
        report("sheet");
      } else if (response?.problem) {
        report(response.problem);
      } else if (response) {
        set(response);
        report("");
        configure({ ...settings, password: undefined });
      } else report("failed");
    } catch {
      report("failed");
    } finally {
      busy(false);
    }
  }
  useEffect(() => {
    if (file) read(file, {});
  }, [file]);
  if (data) {
    const entries: Row[] = reverse
      ? data.rows.map(([d, m, v, k, c, i]) => [d, m, -v, k, c, i])
      : data.rows;
    return (
      <>
        {(binary || aiFrom) && entries.length > 0 && (
          <section className={aiFrom ? "readback aiResult" : "readback"}>
            <h3>
              {entries.length.toLocaleString()} transactions{" "}
              {options.sheet && " · " + options.sheet}
            </h3>
            <p>
              {aiFrom
                ? `Extracted by AI from ${aiFrom}. Check every date, amount and sign against the statement. `
                : "Check dates and signs against your statement. "}
              Nothing has been posted.
            </p>
            {entries.slice(0, 3).map(([d, m, v], i) => (
              <div key={i}>
                <span>
                  {date(d)} · {m}
                </span>
                <b>{fmt(v, data.currency)}</b>
              </div>
            ))}
            <div>
              <strong>Net movement</strong>
              <strong>
                {fmt(
                  entries.reduce((total, r) => total + r[2], 0),
                  data.currency,
                )}
              </strong>
            </div>
            {!data.info.holdings &&
              !data.info.installments &&
              !data.info.sales && (
                <label>
                  <input
                    type="checkbox"
                    checked={reverse}
                    onChange={(e) => flip(e.target.checked)}
                  />{" "}
                  Reverse signs if the bank lists purchases as positive
                </label>
              )}
            {/\.xls$/i.test(file.name) && (
              <p>
                Legacy Excel uses saved values. Check that formulas were up to
                date.
              </p>
            )}
            <button
              onClick={() => {
                set(undefined);
                flip(false);
              }}
            >
              Change import settings
            </button>
          </section>
        )}
        <RouteStatement
          key={s.rev + "-" + reverse}
          {...{ s, call, mapping }}
          data={{ ...data, rows: entries }}
          name={file.name}
          cancel={next}
          done={(id) => {
            choose(id);
            next();
          }}
        />
      </>
    );
  }
  return (
    <>
      {!file && (
        <label
          className="drop"
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            pick([...e.dataTransfer.files]);
          }}
        >
          <span>
            <Upload size={19} /> Drop statements or choose files
          </span>
          <input
            type="file"
            multiple
            accept=".pdf,.xlsx,.xls,.csv,.ofx,.qfx,.xml,.txt"
            onChange={(e) => pick([...(e.target.files || [])])}
          />
          <small>PDF · Excel (.xlsx, .xls) · CSV · XML OFX/QFX</small>
          <small>Up to 2 MB each. Files are reviewed one at a time.</small>
        </label>
      )}
      {file && (
        <section
          className={
            "readback fileReview" + (issue && !reading ? " attention" : "")
          }
          aria-busy={reading}
        >
          <header className="fileStatus" role="status">
            {issue ? <CircleAlert size={20} /> : <FileText size={20} />}
            <strong>
              {reading
                ? "Reading statement…"
                : !issue
                  ? "Import settings"
                  : correction
                    ? "Needs your input"
                    : "Couldn’t import this file"}
            </strong>
            {files.length > 1 && <span>{files.length - 1} more in queue</span>}
          </header>
          <h3>{file.name}</h3>
          {!reading && (
            <>
              {issue && <p>{importHints[issue] || importHints.layout}</p>}
              {issue && (
                <p className="unchanged">No transactions were added.</p>
              )}
              {!blocked && (binary || issue) && (
                <div className="fields">
                  {sheets.length > 0 && (
                    <label>
                      Worksheet
                      <select
                        value={options.sheet || ""}
                        onChange={(e) =>
                          configure({ ...options, sheet: e.target.value })
                        }
                      >
                        <option value="">Select a sheet</option>
                        {sheets.map((n) => (
                          <option key={n}>{n}</option>
                        ))}
                      </select>
                    </label>
                  )}
                  <label>
                    Statement currency
                    <select
                      value={options.currency || ""}
                      onChange={(e) =>
                        configure({ ...options, currency: e.target.value })
                      }
                    >
                      <option value="">From statement</option>
                      <option>USD</option>
                      <option>INR</option>
                    </select>
                  </label>
                  <label>
                    Date order
                    <select
                      value={options.order || ""}
                      onChange={(e) =>
                        configure({ ...options, order: e.target.value })
                      }
                    >
                      <option value="">Detect</option>
                      <option value="MDY">Month / Day</option>
                      <option value="DMY">Day / Month</option>
                    </select>
                  </label>
                  {/\.pdf$/i.test(file.name) && (
                    <label>
                      Year if missing
                      <input
                        inputMode="numeric"
                        maxLength={4}
                        placeholder="YYYY"
                        value={options.year || ""}
                        onChange={(e) =>
                          configure({ ...options, year: e.target.value })
                        }
                      />
                    </label>
                  )}
                  {issue === "password" && (
                    <label>
                      PDF password
                      <input
                        type="password"
                        autoComplete="off"
                        value={options.password || ""}
                        onChange={(e) =>
                          configure({ ...options, password: e.target.value })
                        }
                      />
                    </label>
                  )}
                </div>
              )}
              {aiEligible && (
                <div className="aiOffer">
                  <strong>Try AI extraction</strong>
                  <p>
                    Card and account numbers are masked on this Mac first. Only
                    the masked text goes to Claude in your own AWS Bedrock
                    project, which keeps no copy. You review every row before
                    anything is saved.
                  </p>
                  <button className="primary" onClick={convert}>
                    Extract with AI
                  </button>
                </div>
              )}
              <footer className="fileActions">
                {!blocked && (
                  <button
                    className="primary"
                    disabled={!!(sheets.length && !options.sheet)}
                    onClick={() => read(file, options)}
                  >
                    Retry file
                  </button>
                )}
                <label
                  className={blocked ? "replaceFile mainAction" : "replaceFile"}
                >
                  <Upload size={16} /> Choose another file
                  <input
                    type="file"
                    accept=".pdf,.xlsx,.xls,.csv,.ofx,.qfx,.xml,.txt"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) next(f);
                    }}
                  />
                </label>
                <button onClick={() => next()}>
                  {files.length > 1 ? "Skip file" : "Remove file"}
                </button>
              </footer>
            </>
          )}
        </section>
      )}
      {!pdfFile && (
        <details open={issue === "columns" || undefined}>
          <summary>CSV and Excel column names</summary>
          <div className="fields">
            {"date description amount debit credit category currency id"
              .split(" ")
              .map((k) => (
                <Field
                  key={k}
                  title={k}
                  type="text"
                  v={mapping[k] ?? k}
                  set={(v) => map({ ...mapping, [k]: v })}
                />
              ))}
          </div>
        </details>
      )}
    </>
  );
}
function RouteStatement({
  s,
  call,
  data,
  mapping,
  name,
  cancel,
  done,
}: {
  s: State;
  call: Call;
  data: Discovery;
  mapping: Account["mapping"];
  name: string;
  cancel: () => void;
  done: (id: string) => void;
}) {
  const { source, match, currency } = data;
  const [target, set] = use(match || (source ? "new" : ""));
  const a = s.accounts.find((x) => x.id === target);
  return (
    <>
      <h3>
        {name} · {currency}
      </h3>
      {match ? (
        <p>
          Matched {a?.name} · {a?.owner}
        </p>
      ) : (
        <>
          <p>
            {source
              ? "New statement identity. Check for an existing family account before creating one."
              : "No reliable account ID. Choose where these entries belong."}
          </p>
          <label>
            Destination
            <select value={target} onChange={(e) => set(e.target.value)}>
              <option value="">Select account</option>
              <option value="new">Create a new account</option>
              {s.accounts
                .filter(
                  (x) =>
                    x.currency === currency &&
                    (!data.info.kind || x.kind === data.info.kind) &&
                    (!source || !x.source),
                )
                .map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.name} · {x.owner} {x.closed ? "(closed)" : ""}
                  </option>
                ))}
            </select>
          </label>
        </>
      )}
      {target && (
        <Import key={target} {...{ s, call, a, data, mapping, done }} />
      )}
      <button onClick={cancel}>Skip file</button>
    </>
  );
}
function Import({
  s,
  call,
  a,
  data,
  mapping,
  done,
}: {
  s: State;
  call: Call;
  a?: Account;
  data?: Discovery;
  mapping: Account["mapping"];
  done: (id: string) => void;
}) {
  const info = data?.info || {},
    currency = a?.currency || data!.currency;
  const owners = [
      "Shared",
      ...(s.demo ? ["Alex", "Sam"] : ["Owner", "Partner"]),
    ],
    kinds = accountKinds;
  const dates = data?.rows.map((r) => r[0]).sort() || [];
  const initial =
    info.opening ??
    (!a && data && !data.rows.length ? info.closing : undefined);
  const [name, rename] = use(info.account_name || info.institution || ""),
    [owner, setOwner] = use(owners.find((x) => x === info.owner) || "Shared"),
    [kind, setKind] = use(
      kinds.find((x) => x === info.kind) ||
        (info.installments || info.apr ? "Loan" : "Checking"),
    ),
    [start, from] = use(info.start || dates[0] || a?.through || a?.start || ""),
    [end, to] = use(info.end || dates.at(-1) || s.day),
    [opening, open] = use(initial == null ? "" : String(initial / 100)),
    [closing, close] = use(
      info.closing == null ? "" : String(info.closing / 100),
    ),
    [opened, setOpened] = use(info.status?.toLowerCase() === "opened"),
    [closed, setClosed] = use(info.status?.toLowerCase() === "closed"),
    [rows, edit] = use<Row[]>(),
    [warn, mark] = use<number[]>([]),
    [invalid, flag] = use<number[]>([]),
    [duplicates, accept] = use(false);
  const type = a?.kind || kind;
  const [limit, setLimit] = use(
      String((info.limit ?? a?.limit ?? 0) / 100 || ""),
    ),
    [payment, setPayment] = use(
      String((info.payment ?? (!data ? a?.payment : 0) ?? 0) / 100 || ""),
    ),
    [due, setDue] = use(info.due || (!data && a?.due) || ""),
    [apr, setApr] = use(info.apr ?? ""),
    [months, setMonths] = use(String(info.months ?? "")),
    [detail, setDetail] = use<Detail>({});
  const fixed =
    (type === "Mortgage" || type === "Loan") && (apr !== "" || months !== "");
  const options =
    type === "Investment"
      ? ["Transfer", "Market", "Other"]
      : debts.includes(type)
        ? [
            "Transfer",
            "Interest",
            "Other",
            ...(type === "Credit Card" ? ["Spend"] : []),
          ]
        : [
            "Income",
            "Spend",
            "Interest",
            "Invest",
            "Principal",
            "Transfer",
            "Other",
          ];
  const backfill = a && end < a.start;
  const args = {
    id: a?.id || "",
    start,
    end,
    closing: cents(closing),
    mapping,
    source: data?.source || "",
    new: { name, owner, kind, currency, opening: cents(opening) },
    holdings: info.holdings,
    sales: info.sales,
    installments: info.installments,
    terms:
      debts.includes(type) && !info.installments && (data || !a?.schedule)
        ? {
            ...(type === "Credit Card" && limit ? { limit: cents(limit) } : {}),
            ...(payment ? { payment: cents(payment) } : {}),
            ...(due ? { due } : {}),
            ...(fixed ? { apr, months: Number(months) } : {}),
          }
        : {},
    statementOpening: a ? info.opening : undefined,
    opened: (!a?.through || backfill) && opened,
    closed: !backfill && closed,
  };
  async function preview() {
    const entries: Row[] = [...(data?.rows || [])];
    if (info.snapshotOnly && info.holdings?.length) {
      const change =
        args.closing -
        (backfill
          ? (info.opening ?? args.closing)
          : (a?.balance ?? args.new.opening));
      if (change)
        entries.push([
          end,
          "Statement valuation change",
          change,
          "Market",
          currency,
          "",
        ]);
    }
    const j = data
      ? await call("inspect", { ...args, rows: entries })
      : await call("preview", {
          ...args,
          file: btoa((await call("sample")).file),
        });
    if (!j) return;
    setDetail({
      holdings: j.holdings,
      sales: j.sales,
      contract: j.contract,
      schedule: j.schedule,
    });
    edit((data ? entries : j.rows).map((r: Row) => [...r]));
    mark(j.warning);
    flag(j.invalid);
    accept(false);
  }
  const delta = (rows || []).reduce((v, r) => v + r[2], 0);
  const sum = backfill ? a.opening : (a?.balance ?? cents(opening)) + delta;
  return (
    <section className="panel">
      {!data && a && (
        <h2>
          {a.name}{" "}
          <button onClick={() => call("stale", { id: a.id })}>
            Mark stale
          </button>
        </h2>
      )}
      <fieldset className="statement-inputs" disabled={!!rows && !!data}>
        {!a && (
          <div className="fields">
            <Field title="Account name" type="text" v={name} set={rename} />
            <label>
              Owner
              <select value={owner} onChange={(e) => setOwner(e.target.value)}>
                {owners.map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select>
            </label>
            <label>
              Type
              <select value={kind} onChange={(e) => setKind(e.target.value)}>
                {kinds.map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select>
            </label>
            <Field title="Opening balance" v={opening} set={open} />
          </div>
        )}
        {debts.includes(type) && (
          <>
            <p>
              Enter negative balances for debt. Use Transfer on both sides of a
              payment, positive here and negative in cash. Record interest
              separately as negative.
            </p>
            {info.installments && (
              <p>
                {info.installments.length} lender installments · future payments
                only
              </p>
            )}
            {!info.installments && !backfill && (data || !a?.schedule) && (
              <div className="fields">
                {type !== "Credit Card" && data && (
                  <>
                    <Field title="Fixed annual rate %" v={apr} set={setApr} />
                    <Field
                      title="Remaining months"
                      v={months}
                      set={setMonths}
                    />
                  </>
                )}
                {type === "Credit Card" && (
                  <Field
                    title="Credit limit (optional)"
                    v={limit}
                    set={setLimit}
                  />
                )}
                <Field
                  title="Next payment (optional)"
                  v={payment}
                  set={setPayment}
                />
                <Field title="Payment due" v={due} set={setDue} type="date" />
              </div>
            )}
          </>
        )}
        {type === "Investment" && (
          <p>
            Use total market value for balances, Transfer for deposits and
            withdrawals, and Market for valuation changes. Record the matching
            cash transfer.
          </p>
        )}
        {a && (
          <p>
            {backfill
              ? "Must close at " + fmt(a.opening, currency)
              : "Starting balance " + fmt(a.balance, currency)}
          </p>
        )}
        {a && info.owner && info.owner !== a.owner && (
          <p role="alert">
            Statement owner {info.owner} differs from {a.owner}. Check the
            destination before confirming.
          </p>
        )}
        {a && a.closed && (
          <p>
            Closed {a.closed}. Only earlier history can be added. Undo the final
            statement to correct a closure.
          </p>
        )}
        {data && (
          <p>
            {data.rows.length} entries · Verify the full statement dates and
            balances. Missing dates default to the first and last transaction.
          </p>
        )}
        <div className="fields">
          <Field title="From" v={start} set={from} type="date" />
          <Field title="Through" v={end} set={to} type="date" />
          <Field title="Closing balance" v={closing} set={close} />
        </div>
        {(!a?.through || backfill) && (
          <label>
            <input
              type="checkbox"
              checked={opened}
              onChange={(e) => setOpened(e.target.checked)}
            />{" "}
            Account opened on the first day shown
          </label>
        )}
        {!backfill && (
          <label>
            <input
              type="checkbox"
              checked={closed}
              onChange={(e) => setClosed(e.target.checked)}
            />{" "}
            Final statement · close account at zero
          </label>
        )}
        {info.snapshotOnly && !!info.holdings?.length && (
          <p>
            Holdings snapshot · any change from the starting value is proposed
            as Market. Include separate transfers in the file if money moved.
          </p>
        )}
        {a?.holdings && data && !info.holdings && end > a.through && (
          <p>
            This statement has no positions. Only the total will be current.
          </p>
        )}
      </fieldset>
      {!rows ? (
        <>
          {data ? (
            <button
              className="primary"
              disabled={
                !closing || !start || !end || (!a && (!opening || !name.trim()))
              }
              onClick={preview}
            >
              Review entries
            </button>
          ) : (
            <>
              {s.demo && <button onClick={preview}>Preview example CSV</button>}
              {a?.through === s.day && (
                <button disabled={!closing} onClick={() => edit([])}>
                  Verify unchanged balance
                </button>
              )}
            </>
          )}
        </>
      ) : (
        <>
          {detail.sales && (
            <Realized sales={detail.sales} currency={currency} />
          )}
          {detail.holdings && (
            <PositionList items={detail.holdings} currency={currency} />
          )}
          {detail.schedule && (
            <PaymentTable
              rows={detail.schedule}
              currency={currency}
              apr={detail.contract?.apr}
            />
          )}
          {rows.some((r) => !options.includes(r[3])) && (
            <div className="readback">
              <p>
                Choose a category for each unassigned transaction before
                confirming.
              </p>
              {options.includes("Spend") &&
                rows.some((r) => r[2] < 0 && !options.includes(r[3])) && (
                  <button
                    onClick={() =>
                      edit(
                        rows.map((r) =>
                          r[2] < 0 && !options.includes(r[3])
                            ? [r[0], r[1], r[2], "Spend", r[4], r[5]]
                            : r,
                        ),
                      )
                    }
                  >
                    Mark unassigned outflows as Spend
                  </button>
                )}
            </div>
          )}
          {rows.map((r, n) => (
            <div className="line" key={n}>
              <span>
                {r[0]} · {r[1]} · {fmt(r[2], r[4] === "INR" ? "INR" : "USD")}{" "}
                {warn.includes(n) && " · Possible duplicate"}
                {invalid.includes(n) &&
                  !options.includes(r[3]) &&
                  " · Choose category"}
              </span>
              <select
                aria-label={"Category " + n}
                value={options.includes(r[3]) ? r[3] : "Review"}
                onChange={(e) => {
                  r[3] = e.target.value;
                  edit([...rows]);
                }}
              >
                {["Review", ...options].map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select>
              <button
                onClick={() => {
                  edit(rows.filter((_, i) => i !== n));
                  const shift = (v: number[]) =>
                    v.filter((i) => i !== n).map((i) => (i > n ? i - 1 : i));
                  mark(shift(warn));
                  flag(shift(invalid));
                }}
              >
                Exclude
              </button>
            </div>
          ))}
          {backfill && (
            <Line
              name="Earlier opening balance"
              value={fmt(a.opening - delta, currency)}
            />
          )}
          <Line name="Expected closing" value={fmt(sum, currency)} />
          <label>
            <input
              type="checkbox"
              checked={duplicates}
              onChange={(e) => accept(e.target.checked)}
            />{" "}
            I reviewed repeated purchases and confirmed they are distinct.
          </label>
          <button
            className="primary"
            disabled={
              !closing ||
              sum !== args.closing ||
              rows.some((r) => !options.includes(r[3])) ||
              (!a && (!opening || !name.trim()))
            }
            onClick={async () => {
              const result = await call("confirm", {
                ...args,
                rows,
                duplicates,
              });
              if (result) done(result.id);
            }}
          >
            Confirm statement
          </button>
          <button onClick={() => edit(undefined)}>Cancel</button>
        </>
      )}
    </section>
  );
}
function Review({ s, call }: Props) {
  const [p, set] = use<Policy>({
    ...(s.proposal?.policy ||
      s.policy || { floor: 0, held: 0, target: 0, room: 0, events: [] }),
    asof: s.day,
  });
  const [text, note] = use(""),
    [password, pw] = use(""),
    [code, otp] = use(""),
    [secret, seed] = use(""),
    [newcode, verify] = use(""),
    [token, invite] = use("");
  const creds = { password, code };
  return (
    <>
      <section className="panel">
        <h2>Household policy · v{s.version}</h2>
        <p>
          Signed in as {s.user}. Both adults see all balances, entries, notes
          and scenarios. Approval moves no money.
        </p>
        <div className="fields">
          {(["floor", "held", "room", "target"] as const).map((k, i) => (
            <Field
              key={k}
              title={
                [
                  "Reserve floor",
                  "Other earmarks",
                  "Remaining contribution room",
                  "Investing target %",
                ][i]
              }
              v={p[k] / (i === 3 ? 1 : 100)}
              set={(v) => set({ ...p, [k]: i === 3 ? +v : cents(v) })}
            />
          ))}
        </div>
        <Field
          title="Monthly spending limit (USD)"
          v={p.budget === undefined ? "" : p.budget / 100}
          set={(v) => set({ ...p, budget: v === "" ? undefined : cents(v) })}
        />
        <p>
          Budget reserves all remaining negative events this month, including
          any debt minimums. Edit credit on Today.
        </p>
        <h3>Confirmed cash events</h3>
        <p>
          Enter bills and minimums as negatives. Exclude uncertain income and
          amounts already earmarked.
        </p>
        {p.events.map((e, i) => (
          <div className="fields" key={i + "-" + p.events.length}>
            <Field
              title="Description"
              type="text"
              v={e.name}
              set={(v) => {
                e.name = v;
                set({ ...p });
              }}
            />
            <Field
              title="Due date"
              type="date"
              v={e.day}
              set={(v) => {
                e.day = v;
                set({ ...p });
              }}
            />
            <Field
              title="Amount"
              v={e.amount / 100}
              set={(v) => {
                e.amount = cents(v);
                set({ ...p });
              }}
            />
            <button
              onClick={() =>
                set({ ...p, events: p.events.filter((_, j) => i !== j) })
              }
            >
              Remove
            </button>
          </div>
        ))}
        <button
          onClick={() =>
            set({
              ...p,
              events: [...p.events, { name: "Bill", amount: 0, day: s.day }],
            })
          }
        >
          + Add event
        </button>
        <hr />
        <button
          className="primary"
          onClick={() => call("propose", { policy: p })}
        >
          Propose policy
        </button>
        {s.demo && (
          <button onClick={() => call("trial", { policy: p })}>
            Apply in demo
          </button>
        )}
        {s.proposal && (
          <>
            <h3>Pending proposal</h3>
            {Object.entries(s.proposal.votes).map(([k, v]) => (
              <Line name={k} value={v} key={k} />
            ))}
            {JSON.stringify(p) === JSON.stringify(s.proposal.policy)
              ? ["Accept", "Defer", "Reject"].map((v) => (
                  <button key={v} onClick={() => call("vote", { vote: v })}>
                    {v}
                  </button>
                ))
              : "Submit edits to replace the proposal."}
          </>
        )}
      </section>
      <section className="panel">
        <h2>Review notes</h2>
        {s.notes.map((n, i) => (
          <p key={i}>
            {n.day} · {n.user} · {n.text}
          </p>
        ))}
        <Field title="Comment" type="text" v={text} set={note} />
        <button
          onClick={() => {
            call("comment", { text });
            note("");
          }}
        >
          Add comment
        </button>
        <button onClick={() => call("review")}>Mark reviewed</button>
        {Object.entries(s.review).map(([user, x]) => (
          <p key={user}>
            {user} reviewed {x.day} · {s.batches.length - x.batches} imports
            since
          </p>
        ))}
      </section>
      <section className="panel">
        <h2>Access & export</h2>
        {!s.demo && (
          <>
            <Field
              title="Re-enter password"
              type="password"
              v={password}
              set={pw}
            />
            {s.mfa && (
              <Field
                title="Authenticator code"
                type="password"
                v={code}
                set={otp}
              />
            )}
            {s.user === "Owner" && (
              <button
                onClick={async () =>
                  invite((await call("invite", creds))?.token)
                }
              >
                Invite partner
              </button>
            )}
            {token && <p>Single use · 15 minutes · {token}</p>}
            <button onClick={async () => seed((await call("secret"))?.secret)}>
              Set up authenticator
            </button>
            {secret && (
              <>
                <p>Manual setup key · {secret}</p>
                <Field
                  title="New authenticator code"
                  type="text"
                  v={newcode}
                  set={verify}
                />
                <button
                  onClick={() => call("mfa", { ...creds, secret, newcode })}
                >
                  Enable and sign out
                </button>
              </>
            )}
          </>
        )}
        <button
          onClick={async () => {
            const j = await call("export", creds);
            if (j) save(j.csv);
          }}
        >
          Export journal CSV
        </button>
      </section>
    </>
  );
}
function Lab({ s, call, go }: Props) {
  const blank = {
    name: "Alternative " + (s.plans.length + 1),
    rate: 0,
    fees: 0,
    tax: 0,
    inflation: 0,
    vol: 0,
    extra: 0,
    goal: 0,
    floor: s.policy?.floor || 0,
    changes: [] as { start: number; end: number; amount: number }[],
  };
  const [draft, set] = use(blank),
    [real, toggle] = use(false),
    [mode, choose] = use(0),
    [amount, change] = use(25000),
    [horizon, select] = use(1),
    [preview, display] = use<{ baseline: Result; result: Result }>(),
    [saving, savePlan] = use(false),
    [reset, refresh] = use(0);
  const income = s.months[0]?.amounts[0] || 0;
  const presets = [
    "Invest more",
    "Cut spending",
    "Big purchase",
    "Income pause",
  ];
  const effect = mode === 0 ? 0 : mode === 1 ? amount : -amount;
  const plan = {
    ...draft,
    extra: mode === 0 ? amount : 0,
    changes:
      mode === 0
        ? draft.changes
        : [
            { start: 1, end: mode === 1 ? 240 : 1, amount: effect },
            ...draft.changes,
          ],
  };
  const encoded = JSON.stringify(plan);
  useEffect(() => {
    let active = true;
    display(undefined);
    if (s.decision.block) return;
    const timer = setTimeout(async () => {
      const j = await call("model", { plan: JSON.parse(encoded) });
      if (active) display(j || undefined);
    }, 110);
    return () => {
      clearTimeout(timer);
      active = false;
    };
  }, [encoded, s.rev, JSON.stringify(s.family.base)]);
  const monthly =
    (s.family.base?.[2] || 0) -
    (s.family.base?.[6]?.[0]?.[0] || 0) +
    effect -
    plan.extra +
    draft.changes.reduce((sum, e) => sum + (e.start === 1 ? e.amount : 0), 0);
  const low =
    s.decision.low +
    s.decision.action +
    Math.min(0, effect - plan.extra) -
    plan.floor -
    (s.policy?.held || 0);
  const years = [1, 5, 10, 20],
    future = preview?.result.years[horizon][+real],
    before = preview?.baseline.years[horizon][+real];
  const signed = (n: number) => (n > 0 ? "+" : "") + fmt(n);
  function preset(i: number) {
    choose(i);
    change([25000, 20000, 100000, income][i]);
    set({ ...draft, name: presets[i] + " " + (s.plans.length + 1) });
  }
  return (
    <>
      {s.decision.block ? (
        <section className="panel">
          <h2>{s.decision.block}</h2>
          <button onClick={() => go(0)}>Review Today</button>
        </section>
      ) : (
        <section className="panel fast">
          <div className="modes">
            {presets.map((name, i) => (
              <button
                key={name}
                aria-pressed={mode === i}
                onClick={() => preset(i)}
              >
                {name}
              </button>
            ))}
          </div>
          <div className="sandbox">
            <div>
              <label className="dial">
                {
                  [
                    "Extra per month",
                    "Spend less each month",
                    "One-time cost",
                    "Lost income in month 1",
                  ][mode]
                }
                <input
                  type="number"
                  aria-label="Change amount"
                  min="0"
                  step=".01"
                  value={amount / 100 || ""}
                  onChange={(e) => change(Math.max(0, cents(e.target.value)))}
                />
              </label>
              <input
                type="range"
                aria-label="Adjust amount"
                min={0}
                step={2500}
                max={Math.max(
                  250000,
                  mode === 3 ? income : mode === 2 ? 500000 : 0,
                  amount,
                )}
                value={amount}
                onChange={(e) => change(+e.target.value)}
              />
              <div className="steps">
                {[-100, -25, 25, 100].map((n) => (
                  <button
                    key={n}
                    onClick={() => change(Math.max(0, amount + n * 100))}
                  >
                    {n > 0 ? "+" : "−"}${Math.abs(n)}
                  </button>
                ))}
                <button
                  onClick={() => {
                    set(blank);
                    choose(0);
                    change(0);
                    refresh(reset + 1);
                  }}
                >
                  Reset
                </button>
              </div>
              <Line name="First month cash change" value={signed(monthly)} />
              <Line
                name="30-day reserve stress test"
                value={low < 0 ? fmt(-low) + " short" : fmt(low) + " spare"}
              />
              <p>
                Stress test applies the preset cost today, before any savings or
                custom changes. Long-term projections use the loan schedules in
                Wealth.
              </p>
            </div>
            <div className="projection">
              <div className="modes">
                {years.map((y, i) => (
                  <button
                    key={i}
                    aria-pressed={i === horizon}
                    onClick={() => select(i)}
                  >
                    {y} yr
                  </button>
                ))}
              </div>
              <em>Change in modeled wealth</em>
              <strong>
                {future != null && before != null
                  ? signed(future - before)
                  : "…"}
              </strong>
              <Line name="Baseline" value={fmt(before ?? null)} />
              <Line name="Alternative" value={fmt(future ?? null)} />
              <p>
                {mode === 0 &&
                amount > 0 &&
                draft.rate === 0 &&
                draft.fees === 0
                  ? fmt(amount * 12 * years[horizon]) +
                    " moves from cash to investments at 0% return. "
                  : ""}
                {!preview
                  ? "Updating"
                  : preview.result.breach
                    ? "Below floor in month " + preview.result.breach
                    : "No modeled month-end breach"}{" "}
                · {real ? "Real" : "Nominal"} USD
              </p>
            </div>
          </div>
          {preview?.result.positions && (
            <details>
              <summary>Holding projections · {years[horizon]} yr</summary>
              <p>
                Nominal USD · existing units after modeled withdrawals. New
                contributions earn the scenario rate.
              </p>
              {s.accounts
                .flatMap((a) =>
                  (s.family.pricing.portfolio[a.id]?.holdings || []).map(
                    (p) => ({ p, a }),
                  ),
                )
                .map(({ p, a }, i) => (
                  <Line
                    key={a.id + p.symbol}
                    name={
                      <span>
                        {p.symbol} · {a.name}
                        <em>{(p.rate ?? plan.rate) / 100}% annual return</em>
                      </span>
                    }
                    value={fmt(preview.result.positions![horizon][i])}
                  />
                ))}
            </details>
          )}
          <details key={reset}>
            <summary>
              Assumptions & additional changes <ChevronRight />
            </summary>
            <p>
              Starts with tracked cash, investments and debt. Repeats this
              month’s contributions and residual adjusted for detected patterns.
              Scheduled loans use dated payments instead of repeating posted
              payments. Rates set in Wealth override imported returns. Other
              holdings use the scenario rate. Positive changes add cash.
              Negative changes spend it.
            </p>
            <div className="fields">
              {(
                [
                  "goal",
                  "floor",
                  "rate",
                  "fees",
                  "inflation",
                  "vol",
                  "tax",
                ] as const
              ).map((k, i) => (
                <Field
                  key={k}
                  title={
                    [
                      "Investment goal",
                      "Cash floor",
                      "Annual return %",
                      "Annual fee %",
                      "Inflation %",
                      "Annual volatility %",
                      "Tax on returns %",
                    ][i]
                  }
                  v={draft[k] / (i === 6 ? 1 : 100)}
                  set={(v) => set({ ...draft, [k]: i === 6 ? +v : cents(v) })}
                />
              ))}
            </div>
            {draft.changes.map((e, i) => (
              <div key={i + "-" + draft.changes.length} className="fields">
                {(["start", "end", "amount"] as const).map((k, j) => (
                  <Field
                    key={j}
                    title={
                      ["First month", "Last month", "Monthly cash change"][j]
                    }
                    v={e[k] / (j === 2 ? 100 : 1)}
                    set={(v) =>
                      set({
                        ...draft,
                        changes: draft.changes.map((x, n) =>
                          n === i ? { ...x, [k]: j === 2 ? cents(v) : +v } : x,
                        ),
                      })
                    }
                  />
                ))}
                <button
                  onClick={() =>
                    set({
                      ...draft,
                      changes: draft.changes.filter((_, n) => n !== i),
                    })
                  }
                >
                  Remove
                </button>
              </div>
            ))}
            <button
              onClick={() =>
                set({
                  ...draft,
                  changes: [...draft.changes, { start: 1, end: 1, amount: 0 }],
                })
              }
            >
              + Add change
            </button>
          </details>
          <div className="saveRow">
            <Field
              title="Scenario"
              type="text"
              v={draft.name}
              set={(name) => set({ ...draft, name })}
            />
            <button
              className="primary"
              disabled={saving}
              onClick={async () => {
                savePlan(true);
                await call("plan", { plan });
                savePlan(false);
              }}
            >
              {saving ? "Saving…" : "Save comparison"}
            </button>
          </div>
        </section>
      )}
      <button onClick={() => toggle(!real)}>
        {real ? "Real dollars" : "Nominal dollars"} · switch
      </button>
      <div className="grid">
        {s.plans.map((x) => (
          <section key={x.id} className="panel">
            <h2>{x.plan.name}</h2>
            {(x.live || s.decision.block) && (
              <div>
                {x.live ? (
                  <>
                    <strong>Updated with current family balances</strong>
                    {[1, 5, 10, 20].map((y, i) => (
                      <Line
                        key={y}
                        name={y + " yr"}
                        value={
                          fmt(x.live!.baseline.years[i][+real]) +
                          " → " +
                          fmt(x.live!.result.years[i][+real])
                        }
                      />
                    ))}
                    <p>
                      Goal month · {x.live.result.hit ?? "Beyond horizon"} ·
                      Floor breach · {x.live.result.breach ?? "None"}
                    </p>
                  </>
                ) : (
                  <p>Live forecast paused · {s.decision.block}</p>
                )}
                <strong>Original snapshot</strong>
              </div>
            )}
            <p>{x.asof} · baseline → alternative</p>
            {[1, 5, 10, 20].map((y, i) => (
              <Line
                key={y}
                name={y + " yr"}
                value={
                  fmt(x.baseline.years[i][+real]) +
                  " → " +
                  fmt(x.result.years[i][+real])
                }
              />
            ))}
            <p>
              Floor breach month · {x.result.breach ?? "None"}
              <br />
              Goal month · {x.result.hit ?? "Beyond horizon"}
            </p>
            {x.solution && (
              <>
                <Line
                  name="Maximum extra purchase now"
                  value={fmt(x.solution.purchase)}
                />
                <Line
                  name="Extra monthly investment to hit goal within 20 years"
                  value={
                    x.solution.required === null
                      ? "Infeasible"
                      : fmt(x.solution.required)
                  }
                />
              </>
            )}
            <p>
              200 independent normal return paths · seed 42 · nominal year 20
              P10 / P50 / P90
            </p>
            {x.simulation.bands.map((v) => fmt(v)).join(" / ")}
            <p>
              {x.simulation.success}% reached the goal without a breach under
              these assumptions.
            </p>
            <button onClick={() => call("remove", { id: x.id })}>
              Delete scenario
            </button>
          </section>
        ))}
      </div>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
