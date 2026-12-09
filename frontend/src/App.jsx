import { useEffect, useState } from "react";
import { api, getToken, setToken, APP_NAME } from "./api";
import Auth from "./Auth.jsx";
import Chat from "./Chat.jsx";
import Support from "./Support.jsx";
import Admin from "./Admin.jsx";

export default function App() {
  const [user, setUser] = useState(null);
  const [ready, setReady] = useState(false);
  const [view, setView] = useState("chat");
  const [prefill, setPrefill] = useState(null);

  useEffect(() => {
    const expired = () => setUser(null);
    window.addEventListener("auth-expired", expired);
    if (getToken()) api("/auth/me").then(setUser).catch(() => {}).finally(() => setReady(true));
    else setReady(true);
    return () => window.removeEventListener("auth-expired", expired);
  }, []);

  if (!ready) return null;
  if (!user) return <Auth onAuth={(u) => { setUser(u); setView(u.role === "admin" ? "admin" : "chat"); }} />;

  const logout = () => { setToken(null); setUser(null); setView("chat"); };
  const escalate = (p) => { setPrefill(p); setView("support"); };
  const tabs = [["chat", "Ask a question"], ["support", "Departments and escalation"], ...(user.role === "admin" ? [["admin", "Admin"]] : [])];

  return (
    <div className="shell">
      <nav className="rail" aria-label="Main">
        <div className="brand"><span className="mark" aria-hidden="true" />{APP_NAME}</div>
        <ul>{tabs.map(([id, label]) => (
          <li key={id}><button className={view === id ? "active" : ""} aria-current={view === id ? "page" : undefined} onClick={() => setView(id)}>{label}</button></li>
        ))}</ul>
        <div className="who">
          <strong>{user.name}</strong>
          <span className="muted small">{user.role === "admin" ? "Administrator" : user.email}</span>
          <button className="btn ghost" onClick={logout}>Sign out</button>
        </div>
      </nav>
      <main className="stage">
        {view === "chat" && <Chat onEscalate={escalate} />}
        {view === "support" && <Support prefill={prefill} clearPrefill={() => setPrefill(null)} />}
        {view === "admin" && user.role === "admin" && <Admin />}
      </main>
    </div>
  );
}
