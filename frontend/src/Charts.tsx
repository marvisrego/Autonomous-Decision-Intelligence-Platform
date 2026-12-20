import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

export function RevenueChart({
  data,
}: {
  data: { date: string; revenue: number }[];
}) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={data}>
        <defs>
          <linearGradient id="revenue-fill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--accent)" stopOpacity={0.3} />
            <stop offset="100%" stopColor="var(--accent)" stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid vertical={false} stroke="var(--border)" />
        <XAxis
          dataKey="date"
          tickFormatter={(v) => v.slice(0, 7)}
          minTickGap={60}
          tick={{ fill: "var(--muted)", fontSize: 11 }}
        />
        <YAxis
          tickFormatter={(v) => `${Math.round(v / 1000)}k`}
          tick={{ fill: "var(--muted)", fontSize: 11 }}
        />
        <Tooltip
          contentStyle={{
            background: "var(--panel)",
            borderColor: "var(--border)",
            color: "var(--text)",
          }}
        />
        <Area
          dataKey="revenue"
          type="monotone"
          stroke="var(--accent)"
          fill="url(#revenue-fill)"
          strokeWidth={2}
        />
      </AreaChart>
    </ResponsiveContainer>
  );
}
export function ForecastChart({
  data,
}: {
  data: {
    date: string;
    prediction: number;
    lower80: number;
    upper80: number;
  }[];
}) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={data}>
        <CartesianGrid vertical={false} stroke="var(--border)" />
        <XAxis
          dataKey="date"
          minTickGap={50}
          tick={{ fill: "var(--muted)", fontSize: 11 }}
        />
        <YAxis tick={{ fill: "var(--muted)", fontSize: 11 }} />
        <Tooltip
          contentStyle={{
            background: "var(--panel)",
            borderColor: "var(--border)",
          }}
        />
        <Area
          type="monotone"
          dataKey="prediction"
          stroke="#83bfa7"
          fill="#83bfa722"
        />
        <Area
          type="monotone"
          dataKey="upper80"
          stroke="#83bfa755"
          fill="none"
          strokeDasharray="4 4"
        />
        <Area
          type="monotone"
          dataKey="lower80"
          stroke="#83bfa755"
          fill="none"
          strokeDasharray="4 4"
        />
      </AreaChart>
    </ResponsiveContainer>
  );
}
