// The Wrapped Dive (issue #157). It reads marts only (ADR 0017, ADR 0034).
// The design follows dives/DESIGN.md. A Dive deploys as one file, so all parts are here.
import { useMemo } from "react";
import type { ReactNode } from "react";
import { quoteSqlString, useDiveState, useSQLQuery } from "@motherduck/react-sql-query";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

// The local preview finds marts_share by name. Deploy replaces this line with the manifest mount.
export const REQUIRED_DATABASES = [{ type: "share", shareName: "marts_share", alias: "marts" }];

const D = {
  bg: "#0e0e11", surface: "#16161a", surfaceHi: "#1e1e24", border: "#2a2a32", borderSub: "#1f1f28",
  text: "#f0f0f4", muted: "#6b6b7a", faint: "#3a3a46", accent: "#7c6aff", accentDim: "#7c6aff22",
  red: "#f87171", amber: "#fbbf24", amberDim: "#fbbf2418",
};
const TT = { background: D.surface, border: `1px solid ${D.border}`, borderRadius: 8, fontSize: 12, color: D.text, boxShadow: "0 8px 32px rgba(0,0,0,0.6)" };
const FOCUS = "focus:outline-none focus-visible:ring-2 focus-visible:ring-violet-400";
const M = `"marts"."main"`;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const SERVICES: Record<string, string> = { ride: "Uber rides", eats: "Uber Eats", glovo: "Glovo" };
const TABS = [
  { id: "wrapped", label: "✨  Wrapped" },
  { id: "merchants", label: "🍔  Merchants" },
  { id: "items", label: "🛒  Items" },
  { id: "places", label: "📍  Places" },
];

type Row = Record<string, unknown>;
type Query = { isPending: boolean; isError: boolean; error: Error | null; data?: unknown };

const N = (v: unknown): number => (v != null ? Number(v) : 0);
const rowsOf = (q: { data?: unknown }): Row[] => (Array.isArray(q.data) ? (q.data as Row[]) : []);
const S = (v: unknown): string => (v == null ? "" : String(v));
const count = (n: number) => Math.round(n).toLocaleString();
const money = (n: number) => {
  if (Math.abs(n) >= 1_000_000) return `₦${(n / 1_000_000).toFixed(1)}M`;
  if (Math.abs(n) >= 1_000) return `₦${(n / 1_000).toFixed(0)}K`;
  return `₦${Math.round(n)}`;
};
const full = (n: number) => `₦${Math.round(n).toLocaleString()}`;
// A null NGN sum means no amount is known. It shows as "–", never as ₦0.
const moneyOr = (v: unknown) => (v == null ? "–" : money(N(v)));
const fullOr = (v: unknown) => (v == null ? "–" : full(N(v)));
// The coverage note for a partial NGN total. Empty when every amount is known.
const gap = (v: unknown, what: "order" | "line") => {
  const n = N(v);
  const lack = what === "line" ? "no item spend" : "no NGN amount";
  return n > 0 ? `${count(n)} ${what}${n === 1 ? " has" : "s have"} ${lack}` : "";
};
const join = (...parts: string[]) => parts.filter(Boolean).join(" · ");
const monthLabel = (ym: string) => {
  const [y, m] = ym.split("-");
  return MONTHS[N(m) - 1] ? `${MONTHS[N(m) - 1]} ${y}` : ym;
};

// ── SQL. Every value from a click is an id from an earlier result, quoted with quoteSqlString.

// One row per month of the year, with zeros for months with no rows.
function monthlySql(year: number, from: string, measures: [string, string][], filter = "") {
  const cols = measures.map(([alias, expr]) => `${expr} AS ${alias}`).join(", ");
  const out = measures.map(([alias]) => `(CASE WHEN agg.month IS NULL THEN 0 ELSE agg.${alias} END)::DOUBLE AS ${alias}`).join(", ");
  return `
    WITH months AS (SELECT DISTINCT month FROM ${M}."dim_date" WHERE year = ${year}),
    agg AS (
      SELECT d.month, ${cols}
      FROM ${M}."${from}" AS x INNER JOIN ${M}."dim_date" AS d ON x.order_date = d.date_day
      WHERE d.year = ${year} ${filter}
      GROUP BY d.month
    )
    SELECT months.month::INTEGER AS month, ${out}
    FROM months LEFT JOIN agg ON months.month = agg.month ORDER BY months.month`;
}

const merchantsSql = (year: number) => `
  SELECT o.merchant_id, m.merchant_name, m.service, m.city_id, c.city_name,
    COUNT(*)::INTEGER AS orders, SUM(o.amount_ngn)::DOUBLE AS spend, AVG(o.amount_ngn)::DOUBLE AS avg_order,
    COUNT(*) FILTER (WHERE o.amount_ngn IS NULL)::INTEGER AS no_ngn
  FROM ${M}."fct_orders" AS o
  INNER JOIN ${M}."dim_date" AS d ON o.order_date = d.date_day
  INNER JOIN ${M}."dim_merchant" AS m ON o.merchant_id = m.merchant_id
  LEFT JOIN ${M}."dim_city" AS c ON m.city_id = c.city_id
  WHERE d.year = ${year}
  GROUP BY ALL ORDER BY spend DESC NULLS LAST, orders DESC, m.merchant_name`;

const itemsSql = (year: number, filter = "", limit = "") => `
  SELECT i.item_name, COALESCE(SUM(i.quantity), 0)::DOUBLE AS quantity, SUM(i.item_spend_ngn)::DOUBLE AS spend,
    COUNT(*) FILTER (WHERE i.item_spend_ngn IS NULL)::INTEGER AS no_ngn,
    COUNT(DISTINCT i.order_id)::INTEGER AS orders, COUNT(DISTINCT i.merchant_id)::INTEGER AS merchants
  FROM ${M}."fct_order_items" AS i INNER JOIN ${M}."dim_date" AS d ON i.order_date = d.date_day
  WHERE d.year = ${year} AND i.item_name IS NOT NULL ${filter}
  GROUP BY i.item_name ORDER BY quantity DESC, spend DESC NULLS LAST, i.item_name ${limit}`;

const itemMerchantsSql = (year: number, item: string) => `
  SELECT i.merchant_id, m.merchant_name, c.city_name,
    COALESCE(SUM(i.quantity), 0)::DOUBLE AS quantity, SUM(i.item_spend_ngn)::DOUBLE AS spend,
    strftime(MIN(i.order_date), '%Y-%m-%d') AS first_date, strftime(MAX(i.order_date), '%Y-%m-%d') AS last_date
  FROM ${M}."fct_order_items" AS i
  INNER JOIN ${M}."dim_date" AS d ON i.order_date = d.date_day
  LEFT JOIN ${M}."dim_merchant" AS m ON i.merchant_id = m.merchant_id
  LEFT JOIN ${M}."dim_city" AS c ON m.city_id = c.city_id
  WHERE d.year = ${year} AND i.item_name = ${quoteSqlString(item)}
  GROUP BY ALL ORDER BY quantity DESC, spend DESC NULLS LAST`;

const citiesSql = (year: number) => `
  SELECT o.city_id, c.city_name, COUNT(*)::INTEGER AS orders, SUM(o.amount_ngn)::DOUBLE AS spend,
    COUNT(*) FILTER (WHERE o.amount_ngn IS NULL)::INTEGER AS no_ngn,
    COUNT(*) FILTER (WHERE o.service = 'ride')::INTEGER AS rides,
    COUNT(*) FILTER (WHERE o.service != 'ride')::INTEGER AS food
  FROM ${M}."fct_orders" AS o
  INNER JOIN ${M}."dim_date" AS d ON o.order_date = d.date_day
  LEFT JOIN ${M}."dim_city" AS c ON o.city_id = c.city_id
  WHERE d.year = ${year}
  GROUP BY ALL ORDER BY orders DESC, spend DESC NULLS LAST`;

// Monthly spend, orders and the orders with no NGN amount.
const SPEND: [string, string][] = [["spend", "SUM(x.amount_ngn)"], ["orders", "COUNT(*)"], ["no_ngn", "COUNT(*) FILTER (WHERE x.amount_ngn IS NULL)"]];

// ── Building blocks from DESIGN.md.

const Skel = ({ h, w = "100%" }: { h: number; w?: string | number }) => (
  <div style={{ height: h, width: w, borderRadius: 6, background: `linear-gradient(90deg, ${D.surfaceHi} 25%, ${D.faint} 50%, ${D.surfaceHi} 75%)`, backgroundSize: "400% 100%", animation: "shimmer 1.6s infinite" }} />
);

const Label = ({ children }: { children: ReactNode }) => (
  <p style={{ fontSize: 11, fontWeight: 600, color: D.muted, margin: "0 0 14px", textTransform: "uppercase", letterSpacing: "0.07em" }}>{children}</p>
);

const Note = ({ children }: { children: ReactNode }) => <p style={{ fontSize: 12, color: D.muted, margin: 0 }}>{children}</p>;

const Card = ({ children, className = "" }: { children: ReactNode; className?: string }) => (
  <div className={className} style={{ background: D.surface, border: `1px solid ${D.border}`, borderRadius: 12, padding: "18px 20px", minWidth: 0 }}>{children}</div>
);

// One card per query: its own skeleton, error and empty message.
function Panel({ label, query, h, empty, hasData, className, children }: {
  label: string; query: Query; h: number; empty: string; hasData: boolean; className?: string; children: ReactNode;
}) {
  let body: ReactNode = children;
  if (query.isPending) body = <Skel h={h} />;
  else if (query.isError) body = <p role="alert" style={{ fontSize: 12, color: D.red, margin: 0 }}>Could not load: {S(query.error?.message ?? query.error)}</p>;
  else if (!hasData) body = <Note>{empty}</Note>;
  return <Card className={className}><Label>{label}</Label>{body}</Card>;
}

function Kpi({ label, value, sub, pending, hero }: { label: string; value: string; sub?: string; pending: boolean; hero?: boolean }) {
  return (
    <div style={{ background: hero ? D.accentDim : D.surface, border: `1px solid ${hero ? `${D.accent}40` : D.border}`, borderRadius: 12, padding: "14px 16px", minWidth: 0 }}>
      <p style={{ fontSize: 10, color: hero ? D.accent : D.muted, margin: "0 0 8px", textTransform: "uppercase", letterSpacing: "0.07em" }}>{label}</p>
      {pending ? <Skel h={28} w={90} /> : (
        <p style={{ fontSize: hero ? 26 : 24, fontWeight: 700, color: hero ? D.accent : D.text, margin: "0 0 3px", letterSpacing: "-0.03em", overflowWrap: "anywhere" }}>{value}</p>
      )}
      {sub && !pending && <p style={{ fontSize: 11, color: hero ? D.accent : D.muted, opacity: hero ? 0.65 : 1, margin: 0 }}>{sub}</p>}
    </div>
  );
}

const KpiRow = ({ children }: { children: ReactNode }) => <div className="grid grid-cols-2 md:grid-cols-4 gap-3" style={{ marginBottom: 16 }}>{children}</div>;

function Pill({ active, onClick, children, label }: { active?: boolean; onClick: () => void; children: ReactNode; label?: string }) {
  return (
    <button type="button" aria-pressed={active} aria-label={label} onClick={onClick} className={FOCUS} style={{
      minHeight: 44, padding: "0 14px", fontSize: 13, fontWeight: 600, borderRadius: 10, cursor: "pointer",
      border: `1px solid ${active ? `${D.accent}80` : D.border}`, background: active ? D.accentDim : D.surface, color: active ? D.text : D.muted,
    }}>{children}</button>
  );
}

function TabBar({ tab, setTab }: { tab: string; setTab: (t: string) => void }) {
  return (
    <div role="tablist" aria-label="Views" className="grid grid-cols-2 md:grid-cols-4" style={{ background: D.surface, border: `1px solid ${D.border}`, borderRadius: 14, padding: 5, gap: 4, marginBottom: 28 }}>
      {TABS.map(({ id, label }) => (
        <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => setTab(id)} className={FOCUS} style={{
          minHeight: 44, padding: "11px 0", fontSize: 13, fontWeight: 600, borderRadius: 10, border: "none", cursor: "pointer",
          background: tab === id ? D.surfaceHi : "transparent", color: tab === id ? D.text : D.muted,
          boxShadow: tab === id ? `0 0 0 1px ${D.border}, 0 2px 8px rgba(0,0,0,0.4)` : "none",
        }}>{label}</button>
      ))}
    </div>
  );
}

// A breakdown bar in a list. With onClick, the whole row is a drill-in control.
function BarRow({ rank, label, sub, value, max, display, onClick }: {
  rank?: number; label: string; sub?: string; value: number; max: number; display: string; onClick?: () => void;
}) {
  const share = max > 0 ? Math.max(0, value) / max : 0;
  const inner = (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", gap: 12, alignItems: "baseline", marginBottom: 6 }}>
        <span style={{ fontSize: 13, color: D.text, minWidth: 0, overflowWrap: "anywhere" }}>
          {rank != null && <span style={{ color: D.muted, marginRight: 8 }}>{rank}</span>}{label}
          {sub && <span style={{ fontSize: 11, color: D.muted, marginLeft: 8 }}>{sub}</span>}
        </span>
        <span style={{ fontSize: 13, fontWeight: 600, color: D.text, whiteSpace: "nowrap" }}>{display}{onClick && <span style={{ color: D.muted, marginLeft: 6 }}>›</span>}</span>
      </div>
      <div style={{ height: 5, background: D.surfaceHi, borderRadius: 3, overflow: "hidden" }}>
        <div style={{ height: "100%", borderRadius: 3, background: D.accent, width: `${share * 100}%`, opacity: 0.6 + 0.4 * share, transition: "width 0.25s" }} />
      </div>
    </>
  );
  if (!onClick) return <div style={{ padding: "6px 0" }}>{inner}</div>;
  return (
    <button type="button" onClick={onClick} className={`${FOCUS} block w-full text-left`} style={{ minHeight: 44, padding: "6px 8px", margin: "0 -8px", width: "calc(100% + 16px)", background: "transparent", border: "none", borderRadius: 8, cursor: "pointer" }}>
      {inner}
    </button>
  );
}

// Rides (accent) against food orders (amber) in one bar.
function SplitBar({ a, b }: { a: number; b: number }) {
  const total = a + b;
  return (
    <div style={{ display: "flex", height: 10, background: D.surfaceHi, borderRadius: 5, overflow: "hidden" }}>
      <div style={{ width: `${total ? (a / total) * 100 : 0}%`, background: D.accent, transition: "width 0.25s" }} />
      <div style={{ width: `${total ? (b / total) * 100 : 0}%`, background: D.amber, transition: "width 0.25s" }} />
    </div>
  );
}

const axis = { fontSize: 11, tick: { fill: D.muted }, axisLine: false, tickLine: false } as const;

function Trend({ id, data, dataKey, color = D.accent, fmt = money, name }: {
  id: string; data: Row[]; dataKey: string; color?: string; fmt?: (n: number) => string; name: string;
}) {
  return (
    <ResponsiveContainer width="100%" height={220}>
      <AreaChart data={data} margin={{ top: 4, right: 4, left: 0, bottom: 0 }}>
        <defs>
          <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
            <stop offset="5%" stopColor={color} stopOpacity={0.35} />
            <stop offset="95%" stopColor={color} stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid strokeDasharray="3 3" stroke={D.borderSub} vertical={false} />
        <XAxis dataKey="label" {...axis} />
        <YAxis {...axis} width={50} tickFormatter={(v) => fmt(N(v))} />
        <Tooltip contentStyle={TT} cursor={{ stroke: D.border }} formatter={(v) => [fmt(N(v)), name]} />
        <Area type="linear" dataKey={dataKey} stroke={color} strokeWidth={2} fill={`url(#${id})`} dot={false} activeDot={{ r: 4, fill: color, stroke: D.bg, strokeWidth: 2 }} />
      </AreaChart>
    </ResponsiveContainer>
  );
}

// The peak bar is accent, the rest are faint.
function PeakBars({ data, dataKey, name, fmt = count }: { data: Row[]; dataKey: string; name: string; fmt?: (n: number) => string }) {
  const peak = Math.max(0, ...data.map((r) => N(r[dataKey])));
  return (
    <ResponsiveContainer width="100%" height={220}>
      <BarChart data={data} margin={{ top: 4, right: 4, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke={D.borderSub} vertical={false} />
        <XAxis dataKey="label" {...axis} />
        <YAxis {...axis} width={50} allowDecimals={false} tickFormatter={(v) => fmt(N(v))} />
        <Tooltip contentStyle={TT} cursor={{ fill: D.surfaceHi }} formatter={(v) => [fmt(N(v)), name]} />
        <Bar dataKey={dataKey} radius={[4, 4, 0, 0]}>
          {data.map((r) => <Cell key={S(r.label)} fill={peak > 0 && N(r[dataKey]) === peak ? D.accent : D.faint} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

const withLabels = (rows: Row[]) => rows.map((r) => ({ ...r, label: MONTHS[N(r.month) - 1] ?? S(r.month) }));
const hasAny = (rows: Row[], key: string) => rows.some((r) => N(r[key]) > 0);

function Back({ onClick, children }: { onClick: () => void; children: ReactNode }) {
  return <div style={{ marginBottom: 16 }}><Pill onClick={onClick}>← {children}</Pill></div>;
}

function DrillTitle({ title, sub }: { title: string; sub: string }) {
  return (
    <div style={{ marginBottom: 16 }}>
      <p style={{ fontSize: 22, fontWeight: 800, color: D.text, margin: 0, letterSpacing: "-0.03em", overflowWrap: "anywhere" }}>{title}</p>
      <Note>{sub}</Note>
    </div>
  );
}

// ── Tabs. Each gets the year as an integer taken from the year list.

type Nav = { year: number; openMerchant: (id: string) => void; openItem: (name: string) => void };

function WrappedTab({ year }: { year: number }) {
  const metrics = useSQLQuery(`
    SELECT metric_name, metric_value::DOUBLE AS metric_value, rank::INTEGER AS rank, detail
    FROM ${M}."mart_wrapped" WHERE year = ${year} ORDER BY metric_name, rank`);
  const monthly = useSQLQuery(monthlySql(year, "fct_orders", SPEND));
  const m = useMemo(() => {
    const groups: Record<string, Row[]> = {};
    for (const r of rowsOf(metrics)) (groups[S(r.metric_name)] ??= []).push(r);
    return groups;
  }, [metrics.data]);
  const one = (name: string) => m[name]?.[0];
  const services = (m.orders_by_service ?? []).map((r) => ({ label: SERVICES[S(r.detail)] ?? S(r.detail), value: N(r.metric_value) }));
  const orders = services.reduce((sum, s) => sum + s.value, 0);
  const top = (m.top_merchants ?? []).map((r) => ({ label: S(r.detail), value: N(r.metric_value) }));
  const months = withLabels(rowsOf(monthly));
  const missing = gap(rowsOf(monthly).reduce((sum, r) => sum + N(r.no_ngn), 0), "order");
  const total = one("total_spent_ngn")?.metric_value;
  const busy = one("busiest_month");
  const streak = one("longest_streak_days");
  const city = one("top_city");
  const late = one("late_night_orders");
  const p = metrics.isPending;
  const failed = metrics.isError;
  const dash = (text: string) => (failed ? "–" : text);
  return (
    <>
      {failed && <p role="alert" style={{ fontSize: 12, color: D.red, marginBottom: 12 }}>Could not load the numbers: {S(metrics.error?.message)}</p>}
      <div style={{ background: `linear-gradient(135deg, ${D.accentDim}, ${D.amberDim})`, border: `1px solid ${D.accent}40`, borderRadius: 16, padding: "24px 28px", marginBottom: 16 }}>
        <p style={{ fontSize: 11, color: D.accent, margin: "0 0 6px", textTransform: "uppercase", letterSpacing: "0.1em" }}>Your {year}, wrapped</p>
        {p ? <Skel h={38} w={220} /> : (
          <p style={{ fontSize: 32, fontWeight: 800, color: D.text, margin: "0 0 8px", letterSpacing: "-0.035em", lineHeight: 1.1 }}>
            {dash(fullOr(total))} spent
          </p>
        )}
        {!p && <p style={{ fontSize: 13, color: D.muted, margin: 0 }}>{dash(`${count(orders)} orders on Uber and Glovo`)}</p>}
        {!p && !failed && missing && <p style={{ fontSize: 12, color: D.amber, margin: "6px 0 0" }}>Partial total: {missing}.</p>}
      </div>
      <KpiRow>
        <Kpi pending={p} label="Top city" value={city ? S(city.detail) : "–"} sub={city ? `${count(N(city.metric_value))} orders` : undefined} />
        <Kpi pending={p} label="Busiest month" value={busy ? monthLabel(S(busy.detail)) : "–"} sub={busy ? `${count(N(busy.metric_value))} orders` : undefined} />
        <Kpi pending={p} label="Longest streak" value={streak ? `${count(N(streak.metric_value))} days` : "–"} sub={streak ? S(streak.detail) : undefined} />
        <Kpi pending={p} label="Late-night orders" value={dash(count(N(late?.metric_value)))} sub="local 22:00 to 04:00" />
      </KpiRow>
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel label="Spent by month (NGN)" query={monthly} h={220} empty="No NGN amounts in this year." hasData={hasAny(months, "spend")}>
          <Trend id="g-spend" data={months} dataKey="spend" name="Spent" />
          {missing && <Note>Partial: {missing}.</Note>}
        </Panel>
        <Panel label="Orders by month" query={monthly} h={220} empty="No orders in this year." hasData={hasAny(months, "orders")}>
          <PeakBars data={months} dataKey="orders" name="Orders" />
        </Panel>
        <Panel label="Orders by service" query={metrics} h={120} empty="No orders in this year." hasData={orders > 0}>
          {services.map((s) => <BarRow key={s.label} label={s.label} value={s.value} max={Math.max(...services.map((x) => x.value))} display={count(s.value)} />)}
        </Panel>
        <Panel label="Top merchants (food orders)" query={metrics} h={160} empty="No food orders in this year." hasData={top.length > 0}>
          {top.map((r, i) => <BarRow key={`${i}-${r.label}`} rank={i + 1} label={r.label} value={r.value} max={top[0].value} display={`${count(r.value)} orders`} />)}
        </Panel>
      </div>
    </>
  );
}

function MerchantDetail({ year, row, yearSpend, back, openItem }: { year: number; row: Row; yearSpend: number; back: () => void; openItem: (n: string) => void }) {
  const id = quoteSqlString(S(row.merchant_id));
  const monthly = useSQLQuery(monthlySql(year, "fct_orders", SPEND, `AND x.merchant_id = ${id}`));
  const items = useSQLQuery(itemsSql(year, `AND i.merchant_id = ${id}`, "LIMIT 10"));
  const months = withLabels(rowsOf(monthly));
  const top = rowsOf(items);
  const missing = gap(row.no_ngn, "order");
  return (
    <>
      <Back onClick={back}>All merchants</Back>
      <DrillTitle title={S(row.merchant_name)} sub={`${SERVICES[S(row.service)] ?? S(row.service)} · ${S(row.city_name) || "no city"} · ${year}`} />
      <KpiRow>
        <Kpi hero pending={false} label={`Spent in ${year}`} value={fullOr(row.spend)} sub={missing ? `Partial: ${missing}` : undefined} />
        <Kpi pending={false} label="Orders" value={count(N(row.orders))} />
        <Kpi pending={false} label="Average order" value={moneyOr(row.avg_order)} sub={missing ? "of orders with an NGN amount" : undefined} />
        <Kpi pending={false} label="Share of food spend" value={row.spend != null && yearSpend > 0 ? `${Math.round((N(row.spend) / yearSpend) * 100)}%` : "–"} sub="of known food spend this year" />
      </KpiRow>
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel label="Spent by month (NGN)" query={monthly} h={220} empty="No NGN amounts for this merchant." hasData={hasAny(months, "spend")}>
          <Trend id="g-merchant" data={months} dataKey="spend" name="Spent" />
          {missing && <Note>Partial: {missing}.</Note>}
        </Panel>
        <Panel label="Top items (units)" query={items} h={220} empty="No item lines for this merchant." hasData={top.length > 0}>
          {top.map((r, i) => <BarRow key={S(r.item_name)} rank={i + 1} label={S(r.item_name)} value={N(r.quantity)} max={N(top[0].quantity)} display={`${count(N(r.quantity))} × · ${moneyOr(r.spend)}`} onClick={() => openItem(S(r.item_name))} />)}
        </Panel>
      </div>
    </>
  );
}

function MerchantsTab({ year, merchants, selected, setSelected, openItem }: Nav & { merchants: Query; selected: Row | undefined; setSelected: (id: string | null) => void }) {
  const rows = rowsOf(merchants);
  const yearSpend = rows.reduce((sum, r) => sum + N(r.spend), 0);
  if (selected) return <MerchantDetail year={year} row={selected} yearSpend={yearSpend} back={() => setSelected(null)} openItem={openItem} />;
  const shown = rows.slice(0, 25);
  const missing = gap(rows.reduce((sum, r) => sum + N(r.no_ngn), 0), "order");
  return (
    <Panel label={`Merchants by NGN spend in ${year}${rows.length > shown.length ? ` · top 25 of ${rows.length}` : ""}`} query={merchants} h={320} empty="No food orders in this year." hasData={rows.length > 0}>
      {shown.map((r, i) => (
        <BarRow key={S(r.merchant_id)} rank={i + 1} label={S(r.merchant_name)} sub={join(SERVICES[S(r.service)] ?? "", `${count(N(r.orders))} orders`, `avg ${moneyOr(r.avg_order)}`, gap(r.no_ngn, "order"))}
          value={N(r.spend)} max={N(shown[0].spend)} display={moneyOr(r.spend)} onClick={() => setSelected(S(r.merchant_id))} />
      ))}
      {missing && <div style={{ marginTop: 8 }}><Note>Partial totals: {missing}.</Note></div>}
    </Panel>
  );
}

function ItemDetail({ year, row, back, openMerchant }: { year: number; row: Row; back: () => void; openMerchant: (id: string) => void }) {
  const name = S(row.item_name);
  const monthly = useSQLQuery(monthlySql(year, "fct_order_items", [["quantity", "SUM(x.quantity)"]], `AND x.item_name = ${quoteSqlString(name)}`));
  const sources = useSQLQuery(itemMerchantsSql(year, name));
  const months = withLabels(rowsOf(monthly));
  const list = rowsOf(sources);
  return (
    <>
      <Back onClick={back}>All items</Back>
      <DrillTitle title={name} sub={`Item lines on food orders in ${year}`} />
      <KpiRow>
        <Kpi hero pending={false} label="Units" value={count(N(row.quantity))} />
        <Kpi pending={false} label="Item spend" value={moneyOr(row.spend)} sub={gap(row.no_ngn, "line") || "every line has item spend"} />
        <Kpi pending={false} label="Orders" value={count(N(row.orders))} />
        <Kpi pending={false} label="Merchants" value={count(N(row.merchants))} />
      </KpiRow>
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel label="Units by month" query={monthly} h={220} empty="No units in this year." hasData={hasAny(months, "quantity")}>
          <PeakBars data={months} dataKey="quantity" name="Units" />
        </Panel>
        <Panel label="Where it came from" query={sources} h={220} empty="No merchants for this item." hasData={list.length > 0}>
          {list.map((r, i) => (
            <BarRow key={`${i}-${S(r.merchant_id)}`} label={S(r.merchant_name) || "Unknown merchant"} sub={`${S(r.city_name) || "no city"} · ${S(r.first_date)} to ${S(r.last_date)}`}
              value={N(r.quantity)} max={N(list[0].quantity)} display={`${count(N(r.quantity))} ×`}
              onClick={r.merchant_id ? () => openMerchant(S(r.merchant_id)) : undefined} />
          ))}
        </Panel>
      </div>
    </>
  );
}

function ItemsTab({ year, items, selected, setSelected, openMerchant }: Nav & { items: Query; selected: Row | undefined; setSelected: (n: string | null) => void }) {
  const rows = rowsOf(items);
  if (selected) return <ItemDetail year={year} row={selected} back={() => setSelected(null)} openMerchant={openMerchant} />;
  const byUnits = rows.slice(0, 15);
  const bySpend = [...rows].sort((a, b) => N(b.spend) - N(a.spend)).filter((r) => N(r.spend) > 0).slice(0, 15);
  const list = (label: string, data: Row[], key: "quantity" | "spend", fmt: (n: number) => string) => (
    <Panel label={label} query={items} h={320} empty="No item lines in this year." hasData={data.length > 0}>
      {data.map((r, i) => (
        <BarRow key={S(r.item_name)} rank={i + 1} label={S(r.item_name)} sub={`${count(N(r.orders))} orders`}
          value={N(r[key])} max={N(data[0][key])} display={fmt(N(r[key]))} onClick={() => setSelected(S(r.item_name))} />
      ))}
    </Panel>
  );
  return (
    <>
      <div className="grid gap-4 lg:grid-cols-2">
        {list(`Most bought in ${year} (units)`, byUnits, "quantity", (n) => `${count(n)} ×`)}
        {list(`Most spent on in ${year} (NGN)`, bySpend, "spend", money)}
      </div>
      <div style={{ marginTop: 12 }}><Note>Item spend uses only orders whose lines add up to the subtotal and have an NGN amount. Other lines have no item spend.</Note></div>
    </>
  );
}

function PlacesTab({ year, merchants, openMerchant, cityId, setCityId }: Nav & { merchants: Query; cityId: string | null; setCityId: (id: string | null) => void }) {
  const cities = useSQLQuery(citiesSql(year));
  const rows = rowsOf(cities);
  const known = rows.filter((r) => r.city_id != null);
  const noCity = rows.find((r) => r.city_id == null);
  const city = known.find((r) => S(r.city_id) === cityId) ?? known[0];
  const local = city ? rowsOf(merchants).filter((r) => S(r.city_id) === S(city.city_id)).slice(0, 10) : [];
  return (
    <>
      <div style={{ marginBottom: 16 }}><Note>📌 Ride receipts in the marts have no pickup or drop-off place. This tab shows cities and merchants only.</Note></div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel label={`Cities in ${year} (orders)`} query={cities} h={240} empty="No orders with a city in this year." hasData={known.length > 0}>
          {known.map((r) => (
            <div key={S(r.city_id)} style={{ marginBottom: 6 }}>
              <BarRow label={`${S(r.city_id) === S(city?.city_id) ? "● " : ""}${S(r.city_name)}`} sub={join(moneyOr(r.spend), gap(r.no_ngn, "order"))} value={N(r.orders)} max={N(known[0].orders)}
                display={`${count(N(r.orders))} orders`} onClick={() => setCityId(S(r.city_id))} />
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <div style={{ flex: 1 }}><SplitBar a={N(r.rides)} b={N(r.food)} /></div>
                <span style={{ fontSize: 11, color: D.muted, whiteSpace: "nowrap" }}>{count(N(r.rides))} rides · {count(N(r.food))} food</span>
              </div>
            </div>
          ))}
          <div style={{ display: "flex", gap: 16, marginTop: 10, fontSize: 11, color: D.muted }}>
            <span><span style={{ color: D.accent }}>■</span> rides</span><span><span style={{ color: D.amber }}>■</span> food orders</span>
          </div>
          {noCity && <div style={{ marginTop: 8 }}><Note>{count(N(noCity.orders))} orders have no city on the receipt.</Note></div>}
        </Panel>
        <Panel label={city ? `Top merchants in ${S(city.city_name)}` : "Top merchants"} query={cities.isPending || cities.isError ? cities : merchants} h={240} empty="No food orders in this city." hasData={local.length > 0}>
          {local.map((r, i) => (
            <BarRow key={S(r.merchant_id)} rank={i + 1} label={S(r.merchant_name)} sub={`${count(N(r.orders))} orders`} value={N(r.spend)} max={N(local[0].spend)}
              display={moneyOr(r.spend)} onClick={() => openMerchant(S(r.merchant_id))} />
          ))}
        </Panel>
      </div>
    </>
  );
}

// ── The page.

export default function Wrapped() {
  const years = useSQLQuery(`SELECT DISTINCT year::INTEGER AS year FROM ${M}."mart_wrapped" ORDER BY year DESC`);
  const freshness = useSQLQuery(`SELECT strftime(MAX(order_date), '%Y-%m-%d') AS as_of FROM ${M}."fct_orders"`);
  const [tab, setTab] = useDiveState<string>("tab", "wrapped");
  const [picked, setPicked] = useDiveState<number | null>("year", null);
  const [merchantId, setMerchantId] = useDiveState<string | null>("merchant", null);
  const [itemName, setItemName] = useDiveState<string | null>("item", null);
  const [cityId, setCityId] = useDiveState<string | null>("city", null);

  const yearList = rowsOf(years).map((r) => N(r.year)).filter(Number.isInteger);
  // The year goes into SQL only as an integer from this list. The latest year is the default.
  const year = picked != null && yearList.includes(picked) ? picked : yearList[0] ?? null;
  const ready = year != null;
  const merchants = useSQLQuery(merchantsSql(year ?? 0), { enabled: ready });
  const items = useSQLQuery(itemsSql(year ?? 0), { enabled: ready });
  // A selection counts only when it matches a row of the year's results.
  const merchant = rowsOf(merchants).find((r) => S(r.merchant_id) === merchantId);
  const item = rowsOf(items).find((r) => S(r.item_name) === itemName);
  const asOf = S(rowsOf(freshness)[0]?.as_of);
  const noYears = !years.isPending && !years.isError && yearList.length === 0;
  const current = TABS.some((t) => t.id === tab) ? tab : "wrapped";
  const nav: Nav = {
    year: year ?? 0,
    openMerchant: (id) => { setMerchantId(id); setTab("merchants"); },
    openItem: (name) => { setItemName(name); setTab("items"); },
  };

  return (
    <div style={{ background: D.bg, minHeight: "100vh", padding: "24px 24px 64px", fontFamily: "system-ui,-apple-system,sans-serif", color: D.text }}>
      <style>{`@keyframes shimmer { 0% { background-position: 200% 0 } 100% { background-position: -200% 0 } }`}</style>
      <div className="flex flex-wrap items-center justify-between gap-3" style={{ marginBottom: 24 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <div style={{ width: 34, height: 34, borderRadius: 9, background: D.accentDim, border: `1px solid ${D.accent}40`, display: "flex", alignItems: "center", justifyContent: "center", fontSize: 17 }}>🎁</div>
          <div>
            <h1 style={{ fontSize: 20, fontWeight: 700, color: D.text, margin: 0, letterSpacing: "-0.025em" }}>Wrapped{ready ? ` ${year}` : ""}</h1>
            <p style={{ fontSize: 11, color: D.muted, margin: 0 }}>Uber and Glovo · NGN at the order-date rate{asOf ? ` · data as of ${asOf}` : ""}</p>
          </div>
        </div>
        <div className="flex flex-wrap gap-2" role="group" aria-label="Year">
          {years.isPending && <Skel h={44} w={160} />}
          {yearList.map((y) => <Pill key={y} active={y === year} onClick={() => setPicked(y)}>{y}</Pill>)}
        </div>
      </div>
      <TabBar tab={current} setTab={setTab} />
      {years.isError && <p role="alert" style={{ fontSize: 12, color: D.red }}>Could not load the years: {S(years.error?.message)}</p>}
      {noYears && <Card><Note>No orders yet. Build the marts first.</Note></Card>}
      {year != null && current === "wrapped" && <WrappedTab year={year} />}
      {year != null && current === "merchants" && <MerchantsTab {...nav} merchants={merchants} selected={merchant} setSelected={setMerchantId} />}
      {year != null && current === "items" && <ItemsTab {...nav} items={items} selected={item} setSelected={setItemName} />}
      {year != null && current === "places" && <PlacesTab {...nav} merchants={merchants} cityId={cityId} setCityId={setCityId} />}
    </div>
  );
}
