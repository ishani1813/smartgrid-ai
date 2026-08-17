const STATUS_COLOR = {
  warning: "var(--status-warning)",
  critical: "var(--status-critical)",
};

export default function AlertsFeed({ alerts }) {
  if (alerts.length === 0) {
    return <div className="empty-state">no anomalies detected</div>;
  }

  return (
    <div className="alert-list">
      {alerts.map((a, i) => (
        <div
          key={`${a.meter_id}-${a.ts}-${i}`}
          className="alert-item"
          style={{ "--status-color": STATUS_COLOR[a.severity] || "var(--status-warning)" }}
        >
          <div className="meta">
            <span className="severity">{a.severity}</span>
            <span>{new Date(a.ts).toLocaleTimeString()}</span>
          </div>
          <div>
            <strong>{a.meter_id}</strong> · {a.region} — {a.consumption_kwh.toFixed(2)} kWh
            (z={a.z_score.toFixed(1)})
          </div>
        </div>
      ))}
    </div>
  );
}
