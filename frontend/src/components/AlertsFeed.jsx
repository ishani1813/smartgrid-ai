const STATUS_COLOR = {
  warning: "var(--status-warning)",
  critical: "var(--status-critical)",
};

function formatNumber(value, digits) {
  const number = Number(value);
  return Number.isFinite(number) ? number.toFixed(digits) : "—";
}

function formatTimestamp(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Time unavailable"
    : date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export default function AlertsFeed({ alerts = [] }) {
  if (alerts.length === 0) {
    return <div className="empty-state">No anomalies detected.</div>;
  }

  return (
    <div className="alert-list" aria-label="Recent grid alerts">
      {alerts.map((alert, index) => (
        <article
          key={alert.id ?? `${alert.meter_id ?? "meter"}-${alert.ts ?? "unknown"}-${index}`}
          className="alert-item"
          style={{ "--status-color": STATUS_COLOR[alert.severity] || "var(--status-warning)" }}
        >
          <div className="meta">
            <span className="severity">{alert.severity || "Unclassified"}</span>
            <time dateTime={alert.ts || undefined}>{formatTimestamp(alert.ts)}</time>
          </div>
          <div>
            <strong>{alert.meter_id || "Unknown meter"}</strong>
            {" · "}{alert.region || "Unknown region"} — {formatNumber(alert.consumption_kwh, 2)} kWh
            {" (z="}{formatNumber(alert.z_score, 1)}{")"}
          </div>
        </article>
      ))}
    </div>
  );
}
