// The Wrapped Dive (issue #157). It reads marts only (ADR 0017, ADR 0034).
// mart_wrapped gives the numbers. fct_orders and dim_date give the monthly spend chart.
import { useMemo, useState } from "react";
import type { ReactNode } from "react";
import { useDiveState, useSQLQuery } from "@motherduck/react-sql-query";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Moon, Sun } from "lucide-react";

// The local preview finds marts_share by name. Deploy replaces this line with the manifest mount.
export const REQUIRED_DATABASES = [{ type: "share", shareName: "marts_share", alias: "marts" }];

const THEMES = {
  light: { canvas: "#f8f8f8", text: "#231f20", muted: "#6a6a6a", grid: "#e6e6e6", bar: "#0777b3", skeleton: "#e9e9e9", control: "#ffffff", border: "#d6d6d6", active: "#0777b3", danger: "#bc1200" },
  dark: { canvas: "#15191e", text: "#eef1f4", muted: "#a3adb8", grid: "#2b333c", bar: "#5aa9e0", skeleton: "#252c34", control: "#1d232a", border: "#3a434d", active: "#5aa9e0", danger: "#ff8a7a" },
};
type Theme = typeof THEMES.light;
type Row = Record<string, unknown>;
type Query = { isPending: boolean; isError: boolean; error: Error | null; data?: unknown };

const SERVICES = [
  { key: "ride", label: "Uber rides" },
  { key: "eats", label: "Uber Eats" },
  { key: "glovo", label: "Glovo" },
];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

const N = (value: unknown): number => (value == null ? 0 : Number(value));
const rowsOf = (query: { data?: unknown }): Row[] => (Array.isArray(query.data) ? (query.data as Row[]) : []);
const ngn = (value: number) => value.toLocaleString(undefined, { style: "currency", currency: "NGN", maximumFractionDigits: 0 });
const count = (value: number) => value.toLocaleString();
const monthLabel = (label: string) => {
  const [year, month] = label.split("-");
  return MONTHS[N(month) - 1] ? `${MONTHS[N(month) - 1]} ${year}` : label;
};

function prefersDark(): boolean {
  return typeof window !== "undefined" && !!window.matchMedia?.("(prefers-color-scheme: dark)").matches;
}

// The tall table has one row per metric and rank. This groups the rows by metric.
function byMetric(rows: Row[]): Record<string, Row[]> {
  const groups: Record<string, Row[]> = {};
  for (const row of rows) (groups[String(row.metric_name)] ??= []).push(row);
  for (const list of Object.values(groups)) list.sort((a, b) => N(a.rank) - N(b.rank));
  return groups;
}

function Skeleton({ theme, height }: { theme: Theme; height: number }) {
  return <div className="animate-pulse rounded" style={{ height, background: theme.skeleton }} />;
}

function SectionState({ query, theme, height, empty, hasData, children }: {
  query: Query; theme: Theme; height: number; empty: string; hasData: boolean; children: ReactNode;
}) {
  if (query.isPending) return <Skeleton theme={theme} height={height} />;
  if (query.isError) return <p role="alert" className="text-sm" style={{ color: theme.danger }}>Could not load: {String(query.error?.message ?? query.error)}</p>;
  if (!hasData) return <p className="text-sm" style={{ color: theme.muted }}>{empty}</p>;
  return <>{children}</>;
}

function Control({ theme, active, ...props }: React.ButtonHTMLAttributes<HTMLButtonElement> & { theme: Theme; active?: boolean }) {
  // The runtime strips button styles, so every control gets a shape, a focus ring and a 44 px height.
  return (
    <button
      {...props}
      className="inline-flex h-11 items-center gap-2 rounded border px-3 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
      style={{ background: active ? theme.active : theme.control, color: active ? "#ffffff" : theme.text, borderColor: active ? theme.active : theme.border, fontWeight: active ? 600 : 400 }}
    />
  );
}

function Tile({ theme, label, value, note, pending }: { theme: Theme; label: string; value: string; note?: string; pending: boolean }) {
  return (
    <div>
      {pending ? <Skeleton theme={theme} height={44} /> : <p className="text-2xl font-bold md:text-3xl">{value}</p>}
      <p className="text-sm" style={{ color: theme.muted }}>{label}</p>
      {note && !pending && <p className="text-xs" style={{ color: theme.muted }}>{note}</p>}
    </div>
  );
}

function SpendChart({ theme, data }: { theme: Theme; data: { month: string; spend: number }[] }) {
  return (
    <ResponsiveContainer width="100%" height={240}>
      <BarChart data={data} margin={{ left: 4, right: 8, top: 8, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke={theme.grid} vertical={false} />
        <XAxis dataKey="month" fontSize={11} stroke={theme.muted} interval={0} />
        <YAxis fontSize={11} stroke={theme.muted} width={48} tickFormatter={(v) => `${Math.round(N(v) / 1000)}K`} />
        <Tooltip formatter={(v) => ngn(N(v))} contentStyle={{ background: theme.control, borderColor: theme.border, color: theme.text }} />
        <Bar dataKey="spend" name="Spent (NGN)" fill={theme.bar} radius={[3, 3, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

function RankedList({ theme, rows, unit }: { theme: Theme; rows: { label: string; value: number }[]; unit: string }) {
  const top = Math.max(1, ...rows.map((r) => r.value));
  return (
    <ol className="space-y-2">
      {rows.map((r, i) => (
        <li key={`${i}-${r.label}`} className="text-sm">
          <div className="flex justify-between gap-2">
            <span>{i + 1}. {r.label}</span>
            <span className="tabular-nums" style={{ color: theme.muted }}>{count(r.value)} {unit}</span>
          </div>
          <div className="mt-1 h-2 rounded" style={{ background: theme.grid }}>
            <div className="h-2 rounded" style={{ width: `${(r.value / top) * 100}%`, background: theme.bar }} />
          </div>
        </li>
      ))}
    </ol>
  );
}

export default function Wrapped() {
  const [dark, setDark] = useState<boolean>(prefersDark());
  const theme = dark ? THEMES.dark : THEMES.light;

  const years = useSQLQuery(`
    SELECT DISTINCT year::INTEGER AS year FROM "marts"."main"."mart_wrapped" ORDER BY year DESC
  `);
  const yearList = rowsOf(years).map((r) => N(r.year)).filter(Number.isInteger);
  const [picked, setPicked] = useDiveState<number | null>("year", null);
  // Default to the latest year. The year goes into SQL only as an integer from the list.
  const year = picked != null && yearList.includes(picked) ? picked : yearList[0] ?? null;
  const ready = year != null;

  const metrics = useSQLQuery(`
    SELECT metric_name, metric_value::DOUBLE AS metric_value, rank::INTEGER AS rank, detail
    FROM "marts"."main"."mart_wrapped" WHERE year = ${ready ? year : 0}
  `, { enabled: ready });
  const monthly = useSQLQuery(`
    WITH months AS (
      SELECT DISTINCT month FROM "marts"."main"."dim_date" WHERE year = ${ready ? year : 0}
    ),
    spend AS (
      SELECT d.month, SUM(o.amount_ngn) AS spend
      FROM "marts"."main"."fct_orders" AS o
      INNER JOIN "marts"."main"."dim_date" AS d ON o.order_date = d.date_day
      WHERE d.year = ${ready ? year : 0}
      GROUP BY d.month
    )
    SELECT months.month::INTEGER AS month, COALESCE(spend.spend, 0)::DOUBLE AS spend
    FROM months LEFT JOIN spend ON months.month = spend.month
    ORDER BY months.month
  `, { enabled: ready });
  const freshness = useSQLQuery(`
    SELECT strftime(MAX(order_date), '%Y-%m-%d') AS as_of FROM "marts"."main"."fct_orders"
  `);

  const m = useMemo(() => byMetric(rowsOf(metrics)), [metrics.data]);
  const first = (name: string): Row | undefined => m[name]?.[0];
  const services = SERVICES.map((s) => ({
    label: s.label,
    value: N((m.orders_by_service ?? []).find((r) => r.detail === s.key)?.metric_value),
  }));
  const orders = services.reduce((sum, s) => sum + s.value, 0);
  const merchants = (m.top_merchants ?? []).map((r) => ({ label: String(r.detail ?? ""), value: N(r.metric_value) }));
  const streak = first("longest_streak_days");
  const city = first("top_city");
  const busiest = first("busiest_month");
  const late = first("late_night_orders");
  const spendData = rowsOf(monthly).map((r) => ({ month: MONTHS[N(r.month) - 1] ?? String(r.month), spend: N(r.spend) }));
  const asOf = String(rowsOf(freshness)[0]?.as_of ?? "");
  const pending = !ready || metrics.isPending;
  // A failed query shows "–" in the tiles, never zeros that look like real numbers.
  const shown = (text: string) => (metrics.isError ? "–" : text);
  // The order count comes from mart_wrapped, so the chart waits for it as well.
  const hasSpend = spendData.some((d) => d.spend > 0);
  const noYears = !years.isPending && !years.isError && yearList.length === 0;

  return (
    <main className="min-h-screen p-4 md:p-6" style={{ background: theme.canvas, color: theme.text }}>
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Wrapped{ready ? ` ${year}` : ""}</h1>
          <p className="text-sm" style={{ color: theme.muted }}>
            Uber and Glovo orders for one year{asOf ? ` · data as of ${asOf}` : ""}
          </p>
        </div>
        <div className="flex flex-wrap gap-2" role="group" aria-label="Year and display">
          {yearList.map((y) => (
            <Control key={y} theme={theme} active={y === year} aria-pressed={y === year} onClick={() => setPicked(y)}>
              {y}
            </Control>
          ))}
          <Control theme={theme} aria-label={dark ? "Switch to light theme" : "Switch to dark theme"} onClick={() => setDark(!dark)}>
            {dark ? <Sun size={16} /> : <Moon size={16} />}
            <span className="sr-only md:not-sr-only">{dark ? "Light" : "Dark"}</span>
          </Control>
        </div>
      </header>

      {years.isError && <p role="alert" className="mt-4 text-sm" style={{ color: theme.danger }}>Could not load the years: {String(years.error?.message)}</p>}
      {noYears && <p className="mt-4 text-sm" style={{ color: theme.muted }}>No orders yet. Build the marts first.</p>}
      {metrics.isError && <p role="alert" className="mt-4 text-sm" style={{ color: theme.danger }}>Could not load the numbers: {String(metrics.error?.message)}</p>}

      {!noYears && !years.isError && (<>
        <section aria-label="Year in numbers" className="mt-6 grid grid-cols-2 gap-4 md:grid-cols-3 lg:grid-cols-6">
          <Tile theme={theme} pending={pending} label="Total spent (NGN)" value={shown(ngn(N(first("total_spent_ngn")?.metric_value)))} />
          <Tile theme={theme} pending={pending} label="Orders" value={shown(count(orders))} />
          <Tile theme={theme} pending={pending} label="Top city (orders)" value={city ? String(city.detail) : "–"} note={city ? `${count(N(city.metric_value))} orders` : undefined} />
          <Tile theme={theme} pending={pending} label="Longest streak (days)" value={streak ? count(N(streak.metric_value)) : "–"} note={streak ? String(streak.detail) : undefined} />
          <Tile theme={theme} pending={pending} label="Late-night orders (22:00 to 04:00)" value={shown(count(N(late?.metric_value)))} note={late ? String(late.detail) : undefined} />
          <Tile theme={theme} pending={pending} label="Busiest month (orders)" value={busiest ? monthLabel(String(busiest.detail)) : "–"} note={busiest ? `${count(N(busiest.metric_value))} orders` : undefined} />
        </section>

        <div className="mt-8 grid gap-6 lg:grid-cols-3">
          <section aria-label="Spend by month" className="lg:col-span-2">
            <h2 className="mb-2 text-sm font-semibold">Spent by month (NGN)</h2>
            <SectionState query={metrics.isPending ? metrics : monthly} theme={theme} height={240} empty="No orders in this year." hasData={orders > 0}>
              {hasSpend ? <SpendChart theme={theme} data={spendData} /> : (
                <p className="text-sm" style={{ color: theme.muted }}>No NGN amounts for this year.</p>
              )}
            </SectionState>
          </section>

          <section aria-label="Orders by service">
            <h2 className="mb-2 text-sm font-semibold">Orders by service</h2>
            <SectionState query={metrics} theme={theme} height={120} empty="No orders in this year." hasData={orders > 0}>
              <RankedList theme={theme} rows={services} unit="orders" />
            </SectionState>
          </section>

          <section aria-label="Top merchants" className="lg:col-span-3">
            <h2 className="mb-2 text-sm font-semibold">Top merchants (food orders)</h2>
            <SectionState query={metrics} theme={theme} height={160} empty="No food orders in this year." hasData={merchants.length > 0}>
              <RankedList theme={theme} rows={merchants} unit="orders" />
            </SectionState>
          </section>
        </div>
      </>)}
    </main>
  );
}
