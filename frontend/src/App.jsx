import { useEffect, useMemo, useState } from "react";
import { api } from "./api";
import RegionPulseStrip from "./components/RegionPulseStrip.jsx";
import LoadChart from "./components/LoadChart.jsx";
import AlertsFeed from "./components/AlertsFeed.jsx";
import CopilotChat from "./components/CopilotChat.jsx";

const REGION = "central";
const POLL_MS = 5000;

function formatUpdatedAt(value) {
  if (!value) return "Waiting for data";
  return value.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export default function App() {
  const [timeseries, setTimeseries] = useState([]);
  const [regionTotals, setRegionTotals] = useState([]);
  const [forecast, setForecast] = useState(null);
  const [alerts, setAlerts] = useState([]);
  const [error, setError] = useState(null);
  const [lastUpdated, setLastUpdated] = useState(null);
  const [hasLoaded, setHasLoaded] = useState(false);

  useEffect(() => {
    let cancelled = false;
    let timer;

    async function poll() {
      try {
        const [seriesData, summary, forecastData, alertData] = await Promise.all([
          api.timeseries(60),
          api.regionSummary(),
          api.forecast(REGION),
          api.alerts(30),
        ]);
        if (cancelled) return;
        setTimeseries(seriesData);
        setRegionTotals(summary);
        setForecast(forecastData);
        setAlerts(alertData);
        setLastUpdated(new Date());
        setHasLoaded(true);
        setError(null);
      } catch (err) {
        if (!cancelled) setError(err.message || "Unable to reach the service.");
      } finally {
        // Schedule after completion so slow API responses cannot pile up.
        if (!cancelled) timer = setTimeout(poll, POLL_MS);
      }
    }

    poll();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, []);

  const totalConsumption = useMemo(
    () => regionTotals.reduce((sum, region) => sum + (Number(region.total_kwh) || 0), 0),
    [regionTotals]
  );
  const connectionLabel = error
    ? "Connection issue"
    : hasLoaded
      ? "Live data"
      : "Connecting";

  return (
    <main className="app-shell">
      <header className="app-header">
        <a className="brand" href="/" aria-label="Grid Operations home">
          <span className="brand-mark" aria-hidden="true">G</span>
          <span className="brand-copy">
            <strong>Grid Operations</strong>
            <span>Energy monitoring platform</span>
          </span>
        </a>
        <div className="header-meta">
          <span className={`connection-state ${error ? "is-error" : hasLoaded ? "is-live" : "is-connecting"}`} role="status" aria-live="polite">
            <span className="connection-dot" />
            {connectionLabel}
          </span>
          <span className="last-updated">Updated {formatUpdatedAt(lastUpdated)}</span>
        </div>
      </header>

      {error && (
        <div className="error-banner" role="alert">
          <strong>Unable to refresh dashboard data.</strong> {error}
          {hasLoaded && " Showing the last successfully retrieved values."}
        </div>
      )}

      <section className="page-intro">
        <div>
          <p className="eyebrow">OVERVIEW</p>
          <h1>Energy overview</h1>
          <p className="page-description">Monitor regional consumption, demand forecasts and grid events.</p>
        </div>
        <div className="refresh-note">Auto-refresh · {POLL_MS / 1000}s</div>
      </section>

      <section className="kpi-grid" aria-label="Grid summary" aria-busy={!hasLoaded}>
        <article className="kpi-card">
          <span className="kpi-label">Current consumption</span>
          <strong className="kpi-value">{hasLoaded ? totalConsumption.toLocaleString(undefined, { maximumFractionDigits: 1 }) : "—"}</strong>
          <span className="kpi-footnote">kWh across reporting regions</span>
        </article>
        <article className="kpi-card">
          <span className="kpi-label">Reporting regions</span>
          <strong className="kpi-value">{hasLoaded ? regionTotals.length : "—"}</strong>
          <span className="kpi-footnote">Regions with available readings</span>
        </article>
        <article className="kpi-card">
          <span className="kpi-label">Recent alerts</span>
          <strong className="kpi-value">{hasLoaded ? alerts.length : "—"}</strong>
          <span className="kpi-footnote">Latest events returned by the API</span>
        </article>
        <article className="kpi-card">
          <span className="kpi-label">Forecast model</span>
          <strong className="kpi-value kpi-value-status">{forecast?.model_status || (hasLoaded ? "Unavailable" : "Loading")}</strong>
          <span className="kpi-footnote">Demand forecast · {REGION}</span>
        </article>
      </section>

      <section className="section-block">
        <div className="section-heading">
          <div>
            <h2>Regional activity</h2>
            <p>Latest consumption totals and alert status by region.</p>
          </div>
        </div>
        <RegionPulseStrip regionTotals={regionTotals} alerts={alerts} />
      </section>

      <section className="dashboard-grid" aria-label="Operational details">
        <article className="panel chart-panel">
          <div className="panel-heading">
            <div>
              <h2>Consumption and demand forecast</h2>
              <p>Central region · recent readings and forecast horizon</p>
            </div>
            <span className="panel-tag">CENTRAL</span>
          </div>
          <div className="chart-content">
            <LoadChart timeseries={timeseries} forecast={forecast} />
          </div>
        </article>

        <article className="panel alerts-panel">
          <div className="panel-heading">
            <div>
              <h2>Grid alerts</h2>
              <p>Recent anomalies reported by the monitoring service</p>
            </div>
            <span className="count-badge">{hasLoaded ? alerts.length : "—"}</span>
          </div>
          <AlertsFeed alerts={alerts} />
        </article>

        <article className="panel copilot-panel">
          <div className="panel-heading">
            <div>
              <h2>Grid assistant</h2>
              <p>Ask questions about the current readings and forecast.</p>
            </div>
          </div>
          <CopilotChat region={REGION} />
        </article>
      </section>

      <footer className="app-footer">
        <span>Grid Operations</span>
        <span>Monitoring interface · Data refreshes automatically</span>
      </footer>
    </main>
  );
}
