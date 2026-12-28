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

export default function RegionPulseStrip({ regionTotals = [], alerts = [] }) {
  const alertCountByRegion = {};
  for (const alert of alerts) {
    if (!alert.region) continue;
    const region = String(alert.region).toLowerCase();
    alertCountByRegion[region] = (alertCountByRegion[region] || 0) + 1;
  }

  if (regionTotals.length === 0) {
    return (
      <div className="pulse-strip">
        <div className="empty-state">Waiting for meter telemetry…</div>
      </div>
    );
  }

  return (
    <div className="pulse-strip" aria-label="Regional consumption status">
      {regionTotals.map((region, index) => {
        const name = region.region || `Region ${index + 1}`;
        const status = statusFor(alertCountByRegion[String(name).toLowerCase()] || 0);
        const total = Number(region.total_kwh);
        return (
          <article
            key={name}
            className="pulse-node"
            style={{ "--status-color": STATUS_COLOR[status] }}
          >
            <span className="region-name">{name}</span>
            <span className="region-load">
              {Number.isFinite(total) ? total.toLocaleString(undefined, { maximumFractionDigits: 1 }) : "—"}
            </span>
            <span className="region-unit">kWh current</span>
          </article>
        );
      })}
    </div>
  );
}
