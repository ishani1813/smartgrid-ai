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

function formatTime(ts) {
  return new Date(ts).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export default function LoadChart({ timeseries, forecast }) {
  const liveSeries = (timeseries || []).map((point) => ({
    ts: point.minute,
    live_kwh: point.total_kwh,
  }));

  const forecastSeries = (forecast?.points || []).map((p) => ({
    ts: p.forecast_ts,
    forecast_mw: p.predicted_mw,
  }));

  const combined = [...liveSeries, ...forecastSeries].sort(
    (a, b) => new Date(a.ts) - new Date(b.ts)
  );

  return (
    <ResponsiveContainer width="100%" height="100%">
      <ComposedChart data={combined} margin={{ top: 4, right: 8, left: -12, bottom: 0 }}>
        <CartesianGrid stroke="var(--line)" strokeDasharray="3 3" />
        <XAxis
          dataKey="ts"
          tickFormatter={formatTime}
          stroke="var(--text-dim)"
          tick={{ fontSize: 10, fontFamily: "var(--font-display)" }}
        />
        <YAxis stroke="var(--text-dim)" tick={{ fontSize: 10, fontFamily: "var(--font-display)" }} />
        <Tooltip
          labelFormatter={formatTime}
          contentStyle={{
            background: "var(--bg-panel-raised)",
            border: "1px solid var(--line)",
            fontSize: 12,
            fontFamily: "var(--font-body)",
          }}
        />
        <Legend wrapperStyle={{ fontSize: 11, fontFamily: "var(--font-display)" }} />
        <Line
          type="monotone"
          dataKey="live_kwh"
          name="Live (kWh/min, all meters)"
          stroke="var(--status-nominal)"
          dot={false}
          strokeWidth={2}
          connectNulls
        />
        <Line
          type="monotone"
          dataKey="forecast_mw"
          name={`Forecast (MW, ${forecast?.model_status || "…"})`}
          stroke="var(--forecast-blue)"
          strokeDasharray="4 3"
          dot={false}
          strokeWidth={2}
          connectNulls
        />
      </ComposedChart>
    </ResponsiveContainer>
  );
}
