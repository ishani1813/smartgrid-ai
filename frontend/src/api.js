const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "";

async function getJson(path) {
  const res = await fetch(`${BASE_URL}${path}`);
  if (!res.ok) throw new Error(`GET ${path} failed: ${res.status}`);
  return res.json();
}

async function getArray(path) {
  const data = await getJson(path);
  if (!Array.isArray(data)) {
    throw new Error(`Unexpected response from ${path}: expected an array.`);
  }
  return data;
}

export const api = {
  liveReadings: (limit = 100) => getArray(`/api/readings/live?limit=${limit}`),
  regionSummary: () => getArray("/api/readings/summary"),
  timeseries: (minutes = 60) => getArray(`/api/readings/timeseries?minutes=${minutes}`),
  forecast: (region = "central") =>
    getJson(`/api/forecast?region=${encodeURIComponent(region)}`),
  alerts: (limit = 30) => getArray(`/api/alerts?limit=${limit}`),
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
    if (!data || typeof data !== "object" || Array.isArray(data)) {
      throw new Error("Unexpected response from the grid assistant.");
    }
    return data;
  },
};
