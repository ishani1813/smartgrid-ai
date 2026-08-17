import { useEffect, useState } from "react";
import { api } from "./api";
import RegionPulseStrip from "./components/RegionPulseStrip.jsx";
import LoadChart from "./components/LoadChart.jsx";
import AlertsFeed from "./components/AlertsFeed.jsx";
import CopilotChat from "./components/CopilotChat.jsx";

const REGION = "central";
const POLL_MS = 5000;

export default function App() {
  const [timeseries, setTimeseries] = useState([]);
  const [regionTotals, setRegionTotals] = useState([]);
  const [forecast, setForecast] = useState(null);
  const [alerts, setAlerts] = useState([]);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;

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
        setError(null);
      } catch (err) {
        if (!cancelled) setError(err.message);
      }
    }

    poll();
    const interval = setInterval(poll, POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, []);

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="app-title">
          <span className="dot" />
          SmartGrid AI — Grid Operations
        </div>
        <div className="app-subtitle">
          {error ? `⚠ ${error}` : `live · polling every ${POLL_MS / 1000}s`}
        </div>
      </header>

      <RegionPulseStrip regionTotals={regionTotals} alerts={alerts} />

      <div className="dashboard-grid">
        <div className="panel chart-panel">
          <div className="panel-title">
            <span>Consumption &amp; 24H Demand Forecast — {REGION}</span>
            <span className="badge">{forecast?.model_status || "loading"}</span>
          </div>
          <LoadChart timeseries={timeseries} forecast={forecast} />
        </div>

        <div className="panel alerts-panel">
          <div className="panel-title">
            <span>Active Alerts</span>
            <span className="badge">{alerts.length}</span>
          </div>
          <AlertsFeed alerts={alerts} />
        </div>

        <div className="panel copilot-panel">
          <div className="panel-title">
            <span>Energy Analyst Copilot</span>
            <span className="badge">LLM</span>
          </div>
          <CopilotChat region={REGION} />
        </div>
      </div>
    </div>
  );
}
