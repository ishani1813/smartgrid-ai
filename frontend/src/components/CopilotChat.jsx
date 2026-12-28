import { useState } from "react";
import { api } from "../api";

export default function CopilotChat({ region }) {
  const [messages, setMessages] = useState([
    {
      role: "assistant",
      text: "Ask about current load, active alerts, or the demand forecast. Answers use the available grid data.",
    },
  ]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);

  async function send() {
    const question = input.trim();
    if (!question || loading) return;

    setMessages((previous) => [...previous, { role: "user", text: question }]);
    setInput("");
    setLoading(true);

    try {
      const response = await api.copilotChat(question, region);
      setMessages((previous) => [
        ...previous,
        { role: "assistant", text: response.answer || "The assistant returned an empty response." },
      ]);
    } catch (error) {
      setMessages((previous) => [
        ...previous,
        { role: "assistant", text: `Request failed: ${error.message || "Unable to reach the assistant."}` },
      ]);
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      <div className="copilot-messages" role="log" aria-live="polite" aria-relevant="additions">
        {messages.map((message, index) => (
          <div
            key={index}
            className={message.role === "user" ? "copilot-msg-user" : "copilot-msg-assistant"}
          >
            {message.text}
          </div>
        ))}
        {loading && <div className="copilot-msg-assistant" role="status">Checking grid data…</div>}
      </div>
      <form
        className="copilot-input-row"
        onSubmit={(event) => {
          event.preventDefault();
          send();
        }}
      >
        <input
          value={input}
          onChange={(event) => setInput(event.target.value)}
          placeholder="Ask about load, alerts or forecast"
          aria-label="Ask the grid assistant"
          disabled={loading}
        />
        <button type="submit" disabled={loading || !input.trim()}>
          {loading ? "Asking…" : "Ask"}
        </button>
      </form>
    </>
  );
}
