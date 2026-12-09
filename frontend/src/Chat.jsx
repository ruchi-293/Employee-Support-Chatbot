import { useEffect, useRef, useState } from "react";
import { api, fmtDate } from "./api";

const STARTERS = [
  ["HR", "How many paid leaves do I get each year?"],
  ["IT Support", "I forgot my password. How do I reset it?"],
  ["Finance and Payroll", "How do I submit a travel expense claim?"],
  ["Employee Onboarding", "What documents do I need on my first day?"],
  ["Training and Development", "How does the promotion policy work?"],
  ["General Company Information", "How do I get a visitor pass for a guest?"],
];
const ESCALATABLE = ["not_found", "personal_data", "confidential"];

function inline(s) {
  return s.split(/(\*\*[^*]+\*\*|\[\d+\])/g).map((p, i) =>
    p.startsWith("**") ? <strong key={i}>{p.slice(2, -2)}</strong>
      : /^\[\d+\]$/.test(p) ? <sup key={i} className="cite">{p.slice(1, -1)}</sup> : p);
}
function Rich({ text }) {  // tiny, XSS-safe renderer: paragraphs, bullets, bold, [n] citations
  const out = []; let list = [];
  const flush = () => { if (list.length) { out.push(<ul key={out.length}>{list.map((l, i) => <li key={i}>{inline(l)}</li>)}</ul>); list = []; } };
  text.split("\n").forEach((line) => {
    const m = line.match(/^\s*[-*•]\s+(.*)/);
    if (m) list.push(m[1]); else { flush(); if (line.trim()) out.push(<p key={out.length}>{inline(line)}</p>); }
  });
  flush();
  return <>{out}</>;
}

function Answer({ m, question, onRate, onEscalate }) {
  const [open, setOpen] = useState(null);
  const canEscalate = m.escalate ?? ESCALATABLE.includes(m.answer_type);
  return (
    <article className="msg bot">
      <div className="bubble">
        {m.department && <span className="chip">{m.department}</span>}
        <Rich text={m.content} />
        {m.answer_type === "low_confidence" && <p className="note">I'm not fully sure about this one. Please confirm with the department if it matters.</p>}
      </div>
      {m.sources?.length > 0 && (
        <div className="rail-sources">
          <p className="rail-title">Sources</p>
          {m.sources.map((s) => (
            <div key={s.ref}>
              <button className="src" aria-expanded={open === s.ref} onClick={() => setOpen(open === s.ref ? null : s.ref)}>
                <span className="num">{s.ref}</span>{s.document}{s.page ? `, page ${s.page}` : ""}
              </button>
              {open === s.ref && <blockquote>{s.snippet}…</blockquote>}
            </div>
          ))}
        </div>
      )}
      {m.contact && (
        <dl className="contact">
          <div><dt>Email</dt><dd>{m.contact.email}</dd></div>
          <div><dt>Portal</dt><dd>{m.contact.portal}</dd></div>
          <div><dt>Hours</dt><dd>{m.contact.hours}</dd></div>
        </dl>
      )}
      <div className="actions">
        {m.answer_type !== "smalltalk" && typeof m.id === "number" && (<>
          <button className={"pill" + (m.rating === 1 ? " on" : "")} aria-pressed={m.rating === 1} onClick={() => onRate(m, 1)}>Helpful</button>
          <button className={"pill" + (m.rating === -1 ? " on" : "")} aria-pressed={m.rating === -1} onClick={() => onRate(m, -1)}>Not helpful</button>
        </>)}
        {canEscalate && <button className="pill strong" onClick={() => onEscalate({
          department: m.department || "HR", subject: question.slice(0, 120),
          description: `I asked the assistant: "${question}"\nI need help from the team with this.`, conversation_id: m.conversation_id })}>
          Escalate to {m.department || "HR"}</button>}
      </div>
    </article>
  );
}

export default function Chat({ onEscalate }) {
  const [convs, setConvs] = useState([]);
  const [cid, setCid] = useState(null);
  const [msgs, setMsgs] = useState([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [drawer, setDrawer] = useState(false);
  const end = useRef(null);

  const loadConvs = () => api("/chat/history").then(setConvs).catch((e) => setError(e.message));
  useEffect(() => { loadConvs(); }, []);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [msgs, busy]);

  async function open(id) {
    setError("");
    try { const c = await api(`/chat/history/${id}`); setCid(id); setMsgs(c.messages.map((m) => ({ ...m, conversation_id: id }))); setDrawer(false); }
    catch (e) { setError(e.message); }
  }
  const fresh = () => { setCid(null); setMsgs([]); setDrawer(false); setError(""); };

  async function send(q) {
    const message = (q ?? text).trim();
    if (!message || busy) return;
    setText(""); setError(""); setBusy(true);
    setMsgs((m) => [...m, { id: `tmp-${Date.now()}`, role: "user", content: message }]);
    try {
      const r = await api("/chat", { method: "POST", body: { message, conversation_id: cid } });
      setCid(r.conversation_id);
      setMsgs((m) => [...m, { id: r.message_id, role: "assistant", content: r.answer, answer_type: r.answer_type, department: r.department,
        sources: r.sources, contact: r.department_contact, escalate: r.escalation_suggested, conversation_id: r.conversation_id }]);
      loadConvs();
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  }

  async function rate(m, rating) {
    try { await api("/chat/feedback", { method: "POST", body: { message_id: m.id, rating } }); setMsgs((ms) => ms.map((x) => (x.id === m.id ? { ...x, rating } : x))); }
    catch (e) { setError(e.message); }
  }

  return (
    <div className="chat">
      <aside className={"convs" + (drawer ? " open" : "")} aria-label="Previous conversations">
        <button className="btn primary wide" onClick={fresh}>New conversation</button>
        <ul>{convs.map((c) => (
          <li key={c.id}><button className={c.id === cid ? "active" : ""} onClick={() => open(c.id)}>
            <span>{c.title}</span><small>{fmtDate(c.updated_at)}</small></button></li>
        ))}</ul>
        {!convs.length && <p className="muted small">Your past conversations will appear here.</p>}
      </aside>

      <section className="thread">
        <header className="thread-head">
          <button className="btn ghost narrow-only" onClick={() => setDrawer(!drawer)} aria-expanded={drawer}>History</button>
          <h1>Ask the support assistant</h1>
        </header>
        <div className="scroll" aria-live="polite">
          {!msgs.length && (
            <div className="empty">
              <h2>What do you need help with?</h2>
              <p className="muted">Pick a common question or type your own below.</p>
              <ul className="starters">{STARTERS.map(([d, q]) => (
                <li key={q}><button onClick={() => send(q)}><span>{q}</span><small>{d}</small></button></li>))}</ul>
            </div>
          )}
          {msgs.map((m, i) => m.role === "user"
            ? <article key={m.id} className="msg me"><div className="bubble">{m.content}</div></article>
            : <Answer key={m.id} m={m} question={msgs[i - 1]?.content || ""} onRate={rate} onEscalate={onEscalate} />)}
          {busy && <p className="typing">Searching company documents…</p>}
          {error && <p className="error" role="alert">{error}</p>}
          <div ref={end} />
        </div>
        <form className="composer" onSubmit={(e) => { e.preventDefault(); send(); }}>
          <label className="sr" htmlFor="q">Your question</label>
          <textarea id="q" rows={1} maxLength={2000} value={text} placeholder="Ask about leave, IT, payroll, onboarding, training…"
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} />
          <button className="btn primary" disabled={busy || !text.trim()}>Send</button>
        </form>
      </section>
    </div>
  );
}
