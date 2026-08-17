import { useState } from "react";
import { api } from "../api";

export default function CopilotChat({ region }) {
  const [messages, setMessages] = useState([
    {
      role: "assistant",
      text: "Ask me about current load, active alerts, or the demand forecast — I only answer from live grid data.",
    },
  ]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);

  async function send() {
    const question = input.trim();
    if (!question || loading) return;

    setMessages((prev) => [...prev, { role: "user", text: question }]);
    setInput("");
    setLoading(true);

    try {
      const res = await api.copilotChat(question, region);
      setMessages((prev) => [...prev, { role: "assistant", text: res.answer }]);
    } catch (err) {
      setMessages((prev) => [...prev, { role: "assistant", text: `⚠ ${err.message}` }]);
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      <div className="copilot-messages">
        {messages.map((m, i) => (
          <div key={i} className={m.role === "user" ? "copilot-msg-user" : "copilot-msg-assistant"}>
            {m.text}
          </div>
        ))}
        {loading && <div className="copilot-msg-assistant">analyzing grid data…</div>}
      </div>
      <div className="copilot-input-row">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && send()}
          placeholder="e.g. Which region is closest to peak load?"
        />
        <button onClick={send} disabled={loading}>
          Ask
        </button>
      </div>
    </>
  );
}
