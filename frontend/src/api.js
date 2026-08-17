const BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

async function getJson(path) {
  const res = await fetch(`${BASE_URL}${path}`);
  if (!res.ok) throw new Error(`GET ${path} failed: ${res.status}`);
  return res.json();
}

export const api = {
  liveReadings: (limit = 100) => getJson(`/api/readings/live?limit=${limit}`),
  regionSummary: () => getJson(`/api/readings/summary`),
  timeseries: (minutes = 60) => getJson(`/api/readings/timeseries?minutes=${minutes}`),
  forecast: (region = "central") => getJson(`/api/forecast?region=${region}`),
  alerts: (limit = 30) => getJson(`/api/alerts?limit=${limit}`),
  copilotChat: async (question, region) => {
    const res = await fetch(`${BASE_URL}/api/copilot/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, region }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `Copilot request failed: ${res.status}`);
    }
    return data;
  },
};
