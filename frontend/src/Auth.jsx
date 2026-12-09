import { useState } from "react";
import { api, setToken, APP_NAME } from "./api";

export default function Auth({ onAuth }) {
  const [mode, setMode] = useState("login");
  const [f, setF] = useState({ name: "", email: "", password: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  async function submit(e) {
    e.preventDefault();
    setError(""); setBusy(true);
    try {
      if (mode === "register") await api("/auth/register", { method: "POST", body: f });
      const r = await api("/auth/login", { method: "POST", body: { email: f.email, password: f.password } });
      setToken(r.access_token);
      onAuth(r.user);
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  }

  return (
    <div className="auth">
      <section className="auth-side">
        <div className="brand"><span className="mark" aria-hidden="true" />{APP_NAME}</div>
        <h1>Answers from your company's own documents.</h1>
        <p>Ask about leave, IT, payroll, onboarding or training. Every answer shows the document it came from.</p>
      </section>
      <section className="auth-form">
        <form onSubmit={submit}>
          <h2>{mode === "login" ? "Sign in" : "Create your account"}</h2>
          {mode === "register" && (<label>Full name<input required minLength={2} value={f.name} onChange={set("name")} autoComplete="name" /></label>)}
          <label>Work email<input type="email" required value={f.email} onChange={set("email")} autoComplete="email" /></label>
          <label>Password<input type="password" required minLength={mode === "register" ? 8 : 1} value={f.password} onChange={set("password")}
            autoComplete={mode === "login" ? "current-password" : "new-password"} />
            {mode === "register" && <span className="hint">At least 8 characters, with letters and digits.</span>}
          </label>
          {error && <p className="error" role="alert">{error}</p>}
          <button className="btn primary wide" disabled={busy}>{busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}</button>
          <p className="switch">
            {mode === "login" ? "New here?" : "Already registered?"}{" "}
            <button type="button" className="link" onClick={() => { setMode(mode === "login" ? "register" : "login"); setError(""); }}>
              {mode === "login" ? "Create an account" : "Sign in"}
            </button>
          </p>
        </form>
      </section>
    </div>
  );
}
