import { useCallback, useEffect, useRef, useState } from "react";
import { api, fmtDate } from "./api";

const TABS = [["overview", "Overview"], ["documents", "Documents"], ["unanswered", "Unanswered"], ["feedback", "Feedback"], ["escalations", "Escalations"]];
const kb = (n) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);
const REASONS = { not_found: "Not in documents", low_confidence: "Low confidence", out_of_scope: "Out of scope", negative_feedback: "Marked not helpful" };

function useLoad(path) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(() => api(path).then((d) => { setData(d); setError(""); }).catch((e) => setError(e.message)), [path]);
  useEffect(() => { load(); }, [load]);
  return { data, error, reload: load };
}

function Overview() {
  const { data: a, error } = useLoad("/admin/analytics?days=30");
  if (error) return <p className="error" role="alert">{error}</p>;
  if (!a) return <p className="muted">Loading…</p>;
  const t = a.totals, max = Math.max(1, ...a.by_department.map((d) => d.questions));
  const tiles = [["Questions", t.questions], ["Answered", t.answered], ["Unanswered", t.unanswered], ["Flagged low confidence", t.low_confidence],
    ["Helpful", t.helpful], ["Not helpful", t.not_helpful], ["Open escalations", t.open_escalations], ["Documents", t.documents]];
  return (<>
    <p className="muted">Last {a.window_days} days</p>
    <div className="tiles">{tiles.map(([k, v]) => <div className="tile" key={k}><strong>{v}</strong><span>{k}</span></div>)}</div>
    <div className="two">
      <section className="card"><h2>Questions by department</h2>
        <ul className="bars">{a.by_department.map((d) => (
          <li key={d.department}><div className="bar-label"><span>{d.department}</span>
            <span className="muted small">{d.questions} asked, {d.unanswered} unanswered, {d.helpful} up, {d.not_helpful} down</span></div>
            <div className="bar" role="img" aria-label={`${d.questions} questions`}><i style={{ width: `${(d.questions / max) * 100}%` }} /></div></li>))}</ul>
      </section>
      <section className="card"><h2>Frequently asked</h2>
        {!a.top_questions.length && <p className="muted">No questions yet.</p>}
        <ol className="plain">{a.top_questions.map((q) => (
          <li key={q.question}><span>{q.question}</span><span className="muted small">{q.department || "General"}, asked {q.count}×</span></li>))}</ol>
      </section>
    </div>
  </>);
}

function Documents() {
  const { data, error, reload } = useLoad("/admin/documents");
  const [msg, setMsg] = useState({ ok: "", err: "" });
  const [busy, setBusy] = useState(false);
  const fileRef = useRef(null);
  const replaceRef = useRef(null);
  const [replaceId, setReplaceId] = useState(null);

  async function send(file, path, method) {
    if (!file) return;
    setBusy(true); setMsg({ ok: "", err: "" });
    const form = new FormData(); form.append("file", file);
    try { const d = await api(path, { method, form }); setMsg({ ok: `${d.name} indexed (${d.chunk_count} chunks).`, err: "" }); reload(); }
    catch (e) { setMsg({ ok: "", err: e.message }); } finally { setBusy(false); if (fileRef.current) fileRef.current.value = ""; if (replaceRef.current) replaceRef.current.value = ""; }
  }
  async function remove(d) {
    if (!window.confirm(`Delete "${d.name}"? Its content will be removed from the knowledge base.`)) return;
    try { await api(`/admin/documents/${d.id}`, { method: "DELETE" }); setMsg({ ok: `${d.name} deleted.`, err: "" }); reload(); }
    catch (e) { setMsg({ ok: "", err: e.message }); }
  }
  return (<>
    <div className="card upload">
      <div><h2>Add a document</h2><p className="muted">PDF, DOCX, TXT or CSV, up to 20 MB. It is indexed automatically.</p></div>
      <input ref={fileRef} type="file" accept=".pdf,.docx,.txt,.csv" aria-label="Choose a document" />
      <button className="btn primary" disabled={busy} onClick={() => send(fileRef.current?.files[0], "/admin/documents/upload", "POST")}>{busy ? "Indexing…" : "Upload document"}</button>
    </div>
    <input ref={replaceRef} type="file" hidden accept=".pdf,.docx,.txt,.csv" onChange={(e) => send(e.target.files[0], `/admin/documents/${replaceId}`, "PUT")} />
    {msg.err && <p className="error" role="alert">{msg.err}</p>}{msg.ok && <p className="ok" role="status">{msg.ok}</p>}{error && <p className="error">{error}</p>}
    {data && (<>
      <p className="muted">{data.documents.length} documents, {data.vectors_indexed} searchable chunks</p>
      <div className="table-wrap"><table>
        <thead><tr><th>Document</th><th>Type</th><th>Chunks</th><th>Size</th><th>Uploaded</th><th><span className="sr">Actions</span></th></tr></thead>
        <tbody>{data.documents.map((d) => (<tr key={d.id}>
          <td>{d.name}</td><td>{d.type}</td><td>{d.chunk_count}</td><td>{kb(d.size_bytes)}</td><td>{fmtDate(d.uploaded_at)}<br /><span className="muted small">{d.uploaded_by}</span></td>
          <td className="row-actions"><button className="pill" onClick={() => { setReplaceId(d.id); setTimeout(() => replaceRef.current?.click(), 0); }}>Replace</button>
            <button className="pill danger" onClick={() => remove(d)}>Delete</button></td></tr>))}
          {!data.documents.length && <tr><td colSpan="6" className="muted">No documents yet. Upload your first policy above.</td></tr>}
        </tbody></table></div>
    </>)}
  </>);
}

function Unanswered() {
  const [status, setStatus] = useState("open");
  const { data, error, reload } = useLoad(`/admin/unanswered-questions?status=${status}`);
  const toggle = async (u) => { await api(`/admin/unanswered-questions/${u.id}`, { method: "PATCH", body: { status: u.status === "open" ? "resolved" : "open" } }); reload(); };
  return (<>
    <label className="inline">Show <select value={status} onChange={(e) => setStatus(e.target.value)}><option value="open">Open</option><option value="resolved">Resolved</option></select></label>
    {error && <p className="error">{error}</p>}
    <div className="table-wrap"><table><thead><tr><th>Question</th><th>Department</th><th>Why flagged</th><th>Confidence</th><th>Asked</th><th /></tr></thead>
      <tbody>{(data || []).map((u) => (<tr key={u.id}><td>{u.question}</td><td>{u.department || "-"}</td><td>{REASONS[u.reason] || u.reason}</td>
        <td>{u.confidence != null ? u.confidence.toFixed(2) : "-"}</td><td>{fmtDate(u.created_at)}</td>
        <td><button className="pill" onClick={() => toggle(u)}>{u.status === "open" ? "Mark resolved" : "Reopen"}</button></td></tr>))}
        {data && !data.length && <tr><td colSpan="6" className="muted">Nothing here. Every question was answered.</td></tr>}</tbody></table></div>
  </>);
}

function Feedback() {
  const [rating, setRating] = useState("");
  const { data, error } = useLoad(`/admin/feedback${rating ? `?rating=${rating}` : ""}`);
  return (<>
    <label className="inline">Show <select value={rating} onChange={(e) => setRating(e.target.value)}><option value="">All feedback</option><option value="-1">Not helpful</option><option value="1">Helpful</option></select></label>
    {error && <p className="error">{error}</p>}
    <ul className="plain cards">{(data || []).map((f) => (<li className="card" key={f.id}>
      <span className={"status " + (f.rating === 1 ? "resolved" : "open")}>{f.rating === 1 ? "Helpful" : "Not helpful"}</span>
      <strong>{f.question}</strong><p className="muted clamp">{f.answer}</p>{f.comment && <p>“{f.comment}”</p>}
      <span className="muted small">{f.department || "General"}, {fmtDate(f.created_at)}</span></li>))}
      {data && !data.length && <li className="muted">No feedback yet.</li>}</ul>
  </>);
}

function Escalations() {
  const { data, error, reload } = useLoad("/admin/escalations");
  const setStatus = async (e, status) => { await api(`/admin/escalations/${e.id}`, { method: "PATCH", body: { status } }); reload(); };
  return (<>
    {error && <p className="error">{error}</p>}
    <ul className="plain cards">{(data || []).map((e) => (<li className="card" key={e.id}>
      <strong>{e.subject}</strong><span className="muted small">{e.department}, from {e.employee} ({e.employee_email}), {fmtDate(e.created_at)}</span>
      <p>{e.description}</p>
      <label className="inline">Status <select value={e.status} onChange={(ev) => setStatus(e, ev.target.value)}>
        <option value="open">Open</option><option value="in_progress">In progress</option><option value="resolved">Resolved</option></select></label></li>))}
      {data && !data.length && <li className="muted">No escalations.</li>}</ul>
  </>);
}

export default function Admin() {
  const [tab, setTab] = useState("overview");
  const View = { overview: Overview, documents: Documents, unanswered: Unanswered, feedback: Feedback, escalations: Escalations }[tab];
  return (
    <div className="page">
      <h1>Admin</h1>
      <div className="tabs" role="tablist">{TABS.map(([id, label]) => (
        <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? "active" : ""} onClick={() => setTab(id)}>{label}</button>))}</div>
      <View />
    </div>
  );
}
