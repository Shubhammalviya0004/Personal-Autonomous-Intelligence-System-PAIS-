import React, { useState, useEffect, useRef } from "react";
import {
  Activity,
  BrainCircuit,
  MessageSquare,
  FlaskConical,
  Code2,
  Settings2,
  Plus,
  Search,
  Send,
  Square,
  Sun,
  Moon,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
  Paperclip,
  Check,
  X,
  Trash2,
  Pencil,
  ShieldCheck,
  Cpu,
  BookOpen,
  Clock3,
  Sparkles,
  FileCode2,
  FolderOpen,
  ExternalLink,
  ChevronDown,
  ChevronRight,
  LoaderCircle,
  Network,
  Wallet,
} from "lucide-react";
import {
  api,
  request,
  setToken,
  restoreSession,
  readEvents,
} from "../services/api";
import {
  Brand,
  Markdown,
  Empty,
  Badge,
  Message,
  PageTitle,
  EventList,
  Stat,
} from "../components/common";
export default function SignIn({ onLogin }) {
  const [register, setRegister] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    const form = new FormData(event.target);
    try {
      const data = await api("/auth/" + (register ? "register" : "login"), {
        method: "POST",
        body: Object.fromEntries(form),
      });
      setToken(data.access_token);
      onLogin(data.user);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="auth-screen">
      <div className="auth-art">
        <Brand />
        <div className="auth-statement">
          <span className="eyebrow">PERSONAL AUTONOMOUS INTELLIGENCE</span>
          <h1>
            A little more context.
            <br />A lot more possibility.
          </h1>
          <p>
            A private workspace for your ideas, knowledge, research, and the
            work that connects them.
          </p>
          <div className="orbit">
            <BrainCircuit size={62} />
            <span />
            <span />
            <span />
          </div>
        </div>
        <p className="muted">Your knowledge. Your workspace. Your control.</p>
      </div>
      <main className="auth-form">
        <div className="mini-logo">
          <BrainCircuit /> PAIS
        </div>
        <span className="eyebrow">YOUR PERSONAL WORKSPACE</span>
        <h2>{register ? "Make room for better thinking." : "Welcome back."}</h2>
        <p className="muted">
          {register
            ? "Create your account to start building your personal intelligence."
            : "Sign in to pick up where you left off."}
        </p>
        <form onSubmit={submit}>
          <label>
            Email address
            <input
              name="email"
              type="email"
              autoComplete="email"
              placeholder="you@example.com"
              required
            />
          </label>
          <label>
            Password
            <input
              name="password"
              type="password"
              autoComplete={register ? "new-password" : "current-password"}
              minLength={12}
              maxLength={128}
              placeholder="At least 12 characters"
              required
            />
          </label>
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          <button className="primary wide" disabled={busy}>
            {busy && <LoaderCircle className="spin" size={16} />}{" "}
            {register ? "Create account" : "Sign in"}
          </button>
        </form>
        <button
          className="text-button"
          onClick={() => {
            setRegister(!register);
            setError("");
          }}
        >
          {register
            ? "Already have an account? Sign in"
            : "New here? Create an account"}
        </button>
        <div className="privacy-note">
          <ShieldCheck size={18} />
          <p>
            Your data belongs to your account. Sensitive actions require your
            approval.
          </p>
        </div>
      </main>
    </div>
  );
}
