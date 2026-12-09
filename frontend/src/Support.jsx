import { useEffect, useState } from "react";
import { api, fmtDate } from "./api";

export default function Support({ prefill, clearPrefill }) {
  const [depts, setDepts] = useState([]);
  const [mine, setMine] = useState([]);
  const [form, setForm] = useState({ department: "HR", subject: "", description: "" });
  const [msg, setMsg] = useState({ ok: "", err: "" });
  const load = () => api("/support/escalations").then(setMine).catch(() => {});

  useEffect(() => { api("/support/departments").then(setDepts).catch((e) => setMsg({ err: e.message })); load(); }, []);
  useEffect(() => { if (prefill) setForm((f) => ({ ...f, ...prefill })); }, [prefill]);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  async function submit(e) {
    e.preventDefault();
    setMsg({ ok: "", err: "" });
    try {
      await api("/support/escalate", { method: "POST", body: { ...form, conversation_id: form.conversation_id || null } });
      setMsg({ ok: "Escalation sent. The team will follow up with you.", err: "" });
      setForm({ department: form.department, subject: "", description: "" });
      clearPrefill(); load();
    } catch (err) { setMsg({ ok: "", err: err.message }); }
  }

  return (
    <div className="page">
      <h1>Departments and escalation</h1>
      <div className="grid">{depts.map((d) => (
        <section className="card" key={d.department}>
          <h2>{d.department}</h2>
          <p className="muted">{d.covers}</p>
          <dl className="contact stack">
            <div><dt>Email</dt><dd>{d.email}</dd></div><div><dt>Chat</dt><dd>{d.channel}</dd></div>
            <div><dt>Portal</dt><dd>{d.portal}</dd></div><div><dt>Hours</dt><dd>{d.hours}</dd></div>
          </dl>
        </section>))}
      </div>

      <div className="two">
        <form className="card form" onSubmit={submit}>
          <h2>Ask a person</h2>
          <label>Department
            <select value={form.department} onChange={set("department")}>{depts.map((d) => <option key={d.department}>{d.department}</option>)}</select></label>
          <label>Subject<input required minLength={3} maxLength={200} value={form.subject} onChange={set("subject")} /></label>
          <label>What do you need?<textarea required minLength={10} maxLength={4000} rows={5} value={form.description} onChange={set("description")} /></label>
          {msg.err && <p className="error" role="alert">{msg.err}</p>}
          {msg.ok && <p className="ok" role="status">{msg.ok}</p>}
          <button className="btn primary">Send to {form.department}</button>
        </form>
        <section className="card">
          <h2>Your escalations</h2>
          {!mine.length && <p className="muted">Nothing sent yet.</p>}
          <ul className="plain">{mine.map((e) => (
            <li key={e.id}><strong>{e.subject}</strong><span className="muted small">{e.department}, {fmtDate(e.created_at)}</span>
              <span className={"status " + e.status}>{e.status.replace("_", " ")}</span>
              {e.admin_note && <p className="small">{e.admin_note}</p>}</li>))}</ul>
        </section>
      </div>
    </div>
  );
}
