# Dive design guide

These are the design rules for every Dive in this repo. Read this file before you build or edit a Dive. The rules come from Dives that we built and changed, not from a wish list.

The money values in the code samples are fake.

## Runtime rules first

The MotherDuck Dive runtime sets some rules that a design choice cannot change. Where this guide and the runtime disagree, the runtime wins:

- Import only `react`, `recharts`, `lucide-react`, `d3` and `@motherduck/react-sql-query`. The smoke build (`npm run build` in the preview app) fails on any other import.
- Read data with `useSQLQuery`. Use `isPending` for the first-load skeleton, not `isLoading`. `isLoading` is true again on every refetch. A query with `enabled: false` stays `isPending`, so check the condition first and show a prompt, not a skeleton.
- Keep the tab, the year, filters and selections in `useDiveState(key, initial)`. A shared link then opens on the same view. Use React `useState` only for short-lived UI, for example an open menu.
- Any value that goes into SQL from a click must be safe. Take ids from an earlier query result and check them against that list. Quote strings with `quoteSqlString` from `@motherduck/react-sql-query`. Never put raw user text into SQL.
- The runtime strips default button styles. Give every control a 44 px target (`minHeight: 44`) and a visible focus ring (`focus:outline-none focus-visible:ring-2`).
- Every section shows its own error with `role="alert"`, and its own empty message.
- `REQUIRED_DATABASES` is one line. Deploy replaces it from the manifest.

The MotherDuck skill also asks for light and dark themes from the system setting. This guide keeps one dark theme on purpose. That is a design choice, not a runtime rule.

## Theme

All Dives use a **dark theme**. There is no light mode.

The palette is a layered near-black system with an electric violet accent:

```tsx
const D = {
  bg:         "#0e0e11",   // page background
  surface:    "#16161a",   // card / panel background
  surfaceHi:  "#1e1e24",   // elevated surface (inputs, skeleton base)
  border:     "#2a2a32",   // card borders
  borderSub:  "#1f1f28",   // subtle internal dividers
  text:       "#f0f0f4",   // primary text
  muted:      "#6b6b7a",   // labels, secondary text
  faint:      "#3a3a46",   // inactive chart bars, skeleton shimmer peak
  accent:     "#7c6aff",   // primary accent (electric violet)
  accentDim:  "#7c6aff22", // accent tinted background
  green:      "#34d399",   // positive / savings
  greenDim:   "#34d39918", // green tinted background
  greenBorder:"#34d39940", // green tinted border
  red:        "#f87171",   // negative / cost / warning
  redDim:     "#f8717118",
  redBorder:  "#f8717140",
  amber:      "#fbbf24",   // secondary metric (car costs, comparisons)
  amberDim:   "#fbbf2418",
  amberBorder:"#fbbf2440",
};
```

Colour roles:

- `accent` (violet): the primary data series, active states, slider thumbs and progress fills.
- `amber`: the secondary data series, when you compare two things (for example Uber and a car).
- `green` and `red`: verdict states only. Green means the user is better off. Red means the user is worse off.
- Never use green or red for a data series. Keep them for yes-or-no outcomes.

## Layout

### Page shell

```tsx
<div style={{ background: D.bg, minHeight: "100vh", padding: "24px 24px 64px",
              fontFamily: "system-ui,-apple-system,sans-serif" }}>
```

- Use `24px` horizontal padding. Use `64px` bottom padding, so the content does not touch the footer.
- Do not set a max width. The runtime shows a Dive in a container of fixed width.

### Header

Every Dive starts with a small icon badge, a title and a subtitle line:

```tsx
<div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 24 }}>
  <div style={{
    width: 34, height: 34, borderRadius: 9,
    background: D.accentDim, border: `1px solid ${D.accent}40`,
    display: "flex", alignItems: "center", justifyContent: "center", fontSize: 17,
  }}>🚗</div>
  <div>
    <h1 style={{ fontSize: 20, fontWeight: 700, color: D.text, margin: 0, letterSpacing: "-0.025em" }}>
      Title
    </h1>
    <p style={{ fontSize: 11, color: D.muted, margin: 0 }}>Date range · Currency · Data source</p>
  </div>
</div>
```

### Cards and panels

All content is in surface cards. No content sits directly on the background.

```tsx
<div style={{
  background: D.surface, border: `1px solid ${D.border}`,
  borderRadius: 12, padding: "18px 20px",
}}>
```

- `borderRadius: 12` is the standard card radius.
- `borderRadius: 14` is for the tab bar, a slightly larger pill.
- Cards have no box shadow. The border and the background layers give enough depth.

## Navigation: tabs

When a Dive has more than one view, put a **full-width segmented tab bar** directly below the header. Users miss small tabs in a corner. The tab bar must be easy to see.

```tsx
<div style={{
  display: "grid", gridTemplateColumns: "1fr 1fr",  // one column per tab
  background: D.surface, border: `1px solid ${D.border}`,
  borderRadius: 14, padding: 5, gap: 4, marginBottom: 28,
}}>
  {tabs.map(({ id, label }) => (
    <button key={id} onClick={() => setActiveTab(id)} style={{
      padding: "11px 0", fontSize: 13, fontWeight: 600, borderRadius: 10,
      border: "none", cursor: "pointer",
      background: activeTab === id ? D.surfaceHi : "transparent",
      color: activeTab === id ? D.text : D.muted,
      boxShadow: activeTab === id
        ? `0 0 0 1px ${D.border}, 0 2px 8px rgba(0,0,0,0.4)`
        : "none",
    }}>
      {label}
    </button>
  ))}
</div>
```

- Each label starts with an emoji: `"📊  Spend Analytics"`, `"🧮  Buy vs Ride"`.
- The active tab gets the `D.surfaceHi` background and the ring shadow. It looks raised.
- An inactive tab is transparent, with `D.muted` text.
- Keep `activeTab` in `useDiveState`, not `useState` (see the runtime rules). Add `minHeight: 44` and a focus ring.

## KPI scorecards

Users read the KPIs first. Put them in a horizontal grid. Never stack them.

```tsx
<div style={{ display: "grid", gridTemplateColumns: "repeat(4,1fr)", gap: 12, marginBottom: 16 }}>
  <div style={{ background: D.surface, border: `1px solid ${D.border}`, borderRadius: 12, padding: "14px 16px" }}>
    <p style={{ fontSize: 10, color: D.muted, margin: "0 0 8px",
                textTransform: "uppercase", letterSpacing: "0.07em" }}>Label</p>
    <p style={{ fontSize: 24, fontWeight: 700, color: D.text, margin: "0 0 3px",
                letterSpacing: "-0.03em" }}>₦123K</p>
    <p style={{ fontSize: 11, color: D.muted, margin: 0 }}>sub-label</p>
  </div>
</div>
```

- Label: `10px`, uppercase, `0.07em` letter spacing, `D.muted`.
- Value: `24px` (standard) or `26px` (hero), weight `700`, tight letter spacing (`-0.03em`), `D.text`.
- Sub-label: `11px`, `D.muted`.
- Put 4 KPIs or fewer in a row.
- On a narrow pane, use `className="grid grid-cols-2 md:grid-cols-4"` in place of the fixed columns. The runtime asks a Dive to reflow down to about 320 px.

**Coloured scorecards**, for verdict and comparison states:

```tsx
<div style={{ background: D.accentDim, border: `1px solid ${D.accent}40`, borderRadius: 12, padding: "14px 16px" }}>
  <p style={{ fontSize: 11, color: D.accent, ... }}>Label</p>
  <p style={{ fontSize: 22, fontWeight: 700, color: D.accent, ... }}>Value</p>
  <p style={{ fontSize: 11, color: D.accent, opacity: 0.65, ... }}>Sub</p>
</div>
```

Use the `Dim` background, a border at `40` opacity and the full colour for the text. Do not use white text.

## Verdict or decision hero

When a Dive answers a yes-or-no question (better off or worse off, save or spend), put the verdict at the **top of that section**, in a large coloured banner. Never hide it lower down.

```tsx
<div style={{
  background: uberWins ? D.greenDim : D.redDim,
  border: `1px solid ${uberWins ? D.greenBorder : D.redBorder}`,
  borderRadius: 16, padding: "24px 28px", marginBottom: 20,
}}>
  <p style={{ fontSize: 11, color: verdict, margin: "0 0 6px",
              textTransform: "uppercase", letterSpacing: "0.1em", opacity: 0.75 }}>
    Verdict: keep riding
  </p>
  <p style={{ fontSize: 32, fontWeight: 800, color: verdict, margin: "0 0 8px",
              letterSpacing: "-0.035em", lineHeight: 1.1 }}>
    Uber saves you ₦12K/mo
  </p>
  <p style={{ fontSize: 13, color: verdict, margin: 0, opacity: 0.7, lineHeight: 1.5 }}>
    Supporting explanation sentence.
  </p>
</div>
```

- The headline number is `32px`, weight `800`. It is the largest text on the page.
- The verdict changes live when the user moves an input or a slider.
- `borderRadius: 16` is slightly rounder than a card, so the banner stands out.

## Charts

### General rules

- **Always use Recharts.** Do not use raw SVG or d3 for charts.
- Remove all chart chrome: `axisLine={false}`, `tickLine={false}`, no visible borders.
- Grid lines: `<CartesianGrid strokeDasharray="3 3" stroke={D.borderSub} vertical={false} />`.
- Axis ticks: `fontSize={11}`, `tick={{ fill: D.muted }}`.
- Tooltip: dark, with the style below.
- Set `width={50}` on `YAxis`, so the labels do not clip.

### Chart types by use

| Use | Chart type |
|---|---|
| Trend over time | `AreaChart` with a gradient fill |
| Compare categories | `BarChart` |
| Distribution or breakdown | Progress bars in a list, not a chart |

### Area chart (time series)

```tsx
<AreaChart data={rows} margin={{ top: 4, right: 4, left: 0, bottom: 0 }}>
  <defs>
    <linearGradient id="grad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="5%"  stopColor={D.accent} stopOpacity={0.22} />
      <stop offset="95%" stopColor={D.accent} stopOpacity={0} />
    </linearGradient>
  </defs>
  ...
  <Area type="linear" dataKey="value"
    stroke={D.accent} strokeWidth={2}
    fill="url(#grad)" dot={false}
    activeDot={{ r: 4, fill: D.accent, stroke: D.bg, strokeWidth: 2 }} />
</AreaChart>
```

- Use `type="linear"`: straight segments between points, no curves.
- Show no dots on the line. Show only `activeDot` on hover.
- The gradient fades to opacity 0 at the bottom.

### Bar chart

```tsx
<Bar dataKey="trips" fill={D.faint} radius={[4, 4, 0, 0]} />
```

- `radius={[4, 4, 0, 0]}` rounds the top corners only.
- The default fill is `D.faint`.
- Show the peak bar in `D.accent` with `<Cell>`:

```tsx
<Bar dataKey="trips" radius={[4, 4, 0, 0]}>
  {rows.map(r => <Cell key={r.day} fill={r.trips === maxValue ? D.accent : D.faint} />)}
</Bar>
```

### Tooltip

```tsx
const ttStyle = {
  background: D.surface,
  border: `1px solid ${D.border}`,
  borderRadius: 8,
  fontSize: 12,
  color: D.text,
  boxShadow: "0 8px 32px rgba(0,0,0,0.6)",
};

<Tooltip contentStyle={ttStyle} cursor={{ fill: D.surfaceHi }} />
// For line/area charts: cursor={{ stroke: D.border }}
```

## Progress and comparison bars

For breakdowns and comparisons, use progress bars in a list, not a pie chart. Users read them faster, and they line up well.

```tsx
// Breakdown bar (proportion of a total)
<div style={{ height: 5, background: D.surfaceHi, borderRadius: 3, overflow: "hidden" }}>
  <div style={{
    height: "100%", borderRadius: 3, background: D.accent,
    width: `${(value / maxValue) * 100}%`,
    opacity: 0.6 + 0.4 * (value / maxValue), // darker = larger
  }} />
</div>

// Comparison bar (two things side by side, different colours)
// Uber: D.accent, Car: D.amber
<div style={{ height: 10, background: D.surfaceHi, borderRadius: 5, overflow: "hidden" }}>
  <div style={{ height: "100%", borderRadius: 5, background: D.accent,
                width: `${pct}%`, transition: "width 0.25s" }} />
</div>
```

- Breakdown bars: `height: 5`, `D.accent` fill.
- Comparison bars: `height: 10`, one colour per series, with `transition: "width 0.25s"`.

## Interactive inputs: sliders

For calculator inputs, where the user tries a range of values, use `<input type="range">` sliders, not number inputs. The value changes live, and the result changes at once.

Tailwind cannot style pseudo-elements, so style the range input with injected CSS:

```tsx
<style>{`
  input[type=range] {
    -webkit-appearance: none; appearance: none;
    height: 4px; border-radius: 2px;
    background: ${D.faint}; outline: none;
  }
  input[type=range]::-webkit-slider-thumb {
    -webkit-appearance: none;
    width: 16px; height: 16px; border-radius: 50%;
    background: ${D.accent}; cursor: pointer;
    border: 2px solid ${D.bg};
    box-shadow: 0 0 0 1px ${D.accent};
  }
  input[type=range]::-moz-range-thumb {
    width: 16px; height: 16px; border-radius: 50%;
    background: ${D.accent}; cursor: pointer;
    border: 2px solid ${D.bg};
    box-shadow: 0 0 0 1px ${D.accent};
  }
`}</style>
```

Slider row layout: the label on the left, the live value on the right, the range ends below:

```tsx
<div style={{ marginBottom: 18 }}>
  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", marginBottom: 6 }}>
    <span style={{ fontSize: 12, color: D.muted }}>{label}</span>
    <div style={{ display: "flex", alignItems: "baseline", gap: 6 }}>
      <span style={{ fontSize: 16, fontWeight: 700, color: D.text, letterSpacing: "-0.02em" }}>{display}</span>
      {hint && <span style={{ fontSize: 11, color: D.muted }}>{hint}</span>}
    </div>
  </div>
  <input type="range" min={min} max={max} step={step} value={value}
    onChange={e => onChange(Number(e.target.value))}
    style={{ width: "100%", accentColor: D.accent, cursor: "pointer" }} />
  <div style={{ display: "flex", justifyContent: "space-between", marginTop: 2 }}>
    <span style={{ fontSize: 10, color: D.faint }}>{fmt(min)}</span>
    <span style={{ fontSize: 10, color: D.faint }}>{fmt(max)}</span>
  </div>
</div>
```

## Loading skeletons

Every section has its own skeleton. Never block the whole page on one loader.

Use an animated shimmer gradient, not a flat grey pulse:

```tsx
<style>{`
  @keyframes shimmer {
    0%   { background-position: 200% 0 }
    100% { background-position: -200% 0 }
  }
`}</style>

const Skel = ({ h, w = "100%" }: { h: number; w?: string | number }) => (
  <div style={{
    height: h, width: w, borderRadius: 6,
    background: `linear-gradient(90deg, ${D.surfaceHi} 25%, ${D.faint} 50%, ${D.surfaceHi} 75%)`,
    backgroundSize: "400% 100%",
    animation: "shimmer 1.6s infinite",
  }} />
);
```

Usage. The first guide used `query.isLoading` here. The runtime rules above use `isPending`:

```tsx
{query.isPending ? <Skel h={200} /> : <ResponsiveContainer ...> ... </ResponsiveContainer>}
{query.isPending ? <Skel h={32} w={80} /> : <p style={{ fontSize: 24, ... }}>{value}</p>}
```

## Section labels

All panel and section labels have the same style: small, uppercase, spaced:

```tsx
<p style={{
  fontSize: 11, fontWeight: 600, color: D.muted, margin: "0 0 14px",
  textTransform: "uppercase", letterSpacing: "0.07em",
}}>
  Section title
</p>
```

Never put a large heading inside a card. The card structure gives the hierarchy.

## Typography scale

| Role | Size | Weight | Colour | Notes |
|---|---|---|---|---|
| Page title | 20px | 700 | `D.text` | `letterSpacing: "-0.025em"` |
| Verdict headline | 32px | 800 | verdict colour | `letterSpacing: "-0.035em"` |
| KPI value | 24–26px | 700 | `D.text` | `letterSpacing: "-0.03em"` |
| Slider value | 16px | 700 | `D.text` | `letterSpacing: "-0.02em"` |
| Section label | 11px | 600 | `D.muted` | uppercase, `0.07em` spacing |
| Body / table | 13px | 400 | `D.text` | none |
| Sub-labels | 11–12px | 400 | `D.muted` | none |
| Range endpoints | 10px | 400 | `D.faint` | none |

## Tailwind usage

Standard Tailwind utilities work (`grid`, `gap-8`, `font-bold` and so on). **Bracket syntax does not work in Dives.** The runtime cannot resolve arbitrary values.

| Do | Do not |
|---|---|
| `style={{ color: D.text }}` | `className="text-[#f0f0f4]"` |
| `style={{ background: D.surface }}` | `className="bg-[#16161a]"` |
| `className="grid grid-cols-4 gap-8"` | `className="grid-cols-[1fr_2fr]"` |

Use `style={{}}` for all custom colours, sizes and spacing values.

## Section order in a tab

**Analytics tab**: data first, context second.

1. KPI row (the numbers at once)
2. Primary trend chart (time series)
3. Breakdown charts (a grid of 2 columns)
4. Detail table or breakdown list

**Decision or calculator tab**: the answer first, the inputs second.

1. Verdict hero (the answer, always visible)
2. Scorecard row (the key numbers at a glance)
3. Inputs (sliders to explore)
4. Live results (they change when the inputs change)

Users must know where they stand before they touch a control.
