const STATUS_COLOR = {
  nominal: "var(--status-nominal)",
  warning: "var(--status-warning)",
  critical: "var(--status-critical)",
};

function statusFor(alertCountForRegion) {
  if (alertCountForRegion >= 3) return "critical";
  if (alertCountForRegion >= 1) return "warning";
  return "nominal";
}

export default function RegionPulseStrip({ regionTotals, alerts }) {
  const alertCountByRegion = {};
  for (const alert of alerts) {
    alertCountByRegion[alert.region] = (alertCountByRegion[alert.region] || 0) + 1;
  }

  if (regionTotals.length === 0) {
    return (
      <div className="pulse-strip">
        <div className="empty-state">waiting for meter telemetry…</div>
      </div>
    );
  }

  return (
    <div className="pulse-strip">
      {regionTotals.map((r) => {
        const status = statusFor(alertCountByRegion[r.region] || 0);
        return (
          <div
            key={r.region}
            className="pulse-node"
            style={{ "--status-color": STATUS_COLOR[status] }}
          >
            <span className="region-name">{r.region}</span>
            <span className="region-load">{r.total_kwh.toLocaleString()}</span>
            <span className="region-unit">kWh current</span>
          </div>
        );
      })}
    </div>
  );
}
