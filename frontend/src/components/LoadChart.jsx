import {
  ResponsiveContainer,
  ComposedChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from "recharts";

function formatTime(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Time unavailable"
    : date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function toFiniteNumber(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

export default function LoadChart({ timeseries = [], forecast }) {
  const liveSeries = (Array.isArray(timeseries) ? timeseries : [])
    .map((point) => ({
      ts: point?.minute,
      live_kwh: toFiniteNumber(point?.total_kwh),
    }))
    .filter((point) => point.live_kwh !== null && !Number.isNaN(new Date(point.ts).getTime()));

  const forecastSeries = (Array.isArray(forecast?.points) ? forecast.points : [])
    .map((point) => ({
      ts: point?.forecast_ts,
      forecast_mw: toFiniteNumber(point?.predicted_mw),
    }))
    .filter((point) => point.forecast_mw !== null && !Number.isNaN(new Date(point.ts).getTime()));

  const combined = [...liveSeries, ...forecastSeries].sort(
    (a, b) => new Date(a.ts) - new Date(b.ts)
  );

  if (combined.length === 0) {
    return <div className="empty-state">Waiting for consumption readings and forecast data.</div>;
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <ComposedChart data={combined} margin={{ top: 8, right: 10, left: -12, bottom: 0 }}>
        <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" vertical={false} />
        <XAxis
          dataKey="ts"
          tickFormatter={formatTime}
          stroke="var(--subtle)"
          tick={{ fontSize: 10 }}
          tickLine={false}
          axisLine={{ stroke: "var(--border)" }}
          minTickGap={28}
        />
        <YAxis
          yAxisId="live"
          stroke="var(--green)"
          tick={{ fontSize: 10 }}
          tickLine={false}
          axisLine={false}
          width={48}
          label={{ value: "kWh/min", angle: -90, position: "insideLeft", fontSize: 9, fill: "var(--muted)" }}
        />
        <YAxis
          yAxisId="forecast"
          orientation="right"
          stroke="var(--blue)"
          tick={{ fontSize: 10 }}
          tickLine={false}
          axisLine={false}
          width={42}
          label={{ value: "MW", angle: 90, position: "insideRight", fontSize: 9, fill: "var(--muted)" }}
        />
        <Tooltip
          labelFormatter={formatTime}
          contentStyle={{
            background: "var(--surface)",
            border: "1px solid var(--border)",
            borderRadius: 8,
            boxShadow: "var(--shadow)",
            fontSize: 11,
          }}
        />
        <Legend wrapperStyle={{ fontSize: 10, paddingTop: 8 }} />
        <Line
          yAxisId="live"
          type="monotone"
          dataKey="live_kwh"
          name="Live consumption (kWh/min)"
          stroke="var(--green)"
          dot={false}
          strokeWidth={2}
          connectNulls
          activeDot={{ r: 4 }}
        />
        <Line
          yAxisId="forecast"
          type="monotone"
          dataKey="forecast_mw"
          name={`Demand forecast (MW · ${forecast?.model_status || "pending"})`}
          stroke="var(--blue)"
          strokeDasharray="5 4"
          dot={false}
          strokeWidth={2}
          connectNulls
          activeDot={{ r: 4 }}
        />
      </ComposedChart>
    </ResponsiveContainer>
  );
}
