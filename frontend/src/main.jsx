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
import { createRoot } from "react-dom/client";
import {
  api,
  request,
  setToken,
  restoreSession,
  readEvents,
} from "./services/api";
import { key, date } from "./utils";
import {
  Brand,
  Markdown,
  Empty,
  Badge,
  Message,
  PageTitle,
  EventList,
  Stat,
} from "./components/common";
import "./styles.css";
import SignIn from "./pages/SignIn";
import ActivityPage from "./pages/ActivityPage";
import MemoryPage from "./pages/MemoryPage";
import ResearchPage from "./pages/ResearchPage";
import DevelopmentPage from "./pages/DevelopmentPage";
import SettingsPage from "./pages/SettingsPage";
const tabs = [
  { id: "chat", name: "Workspace", icon: MessageSquare },
  { id: "activity", name: "Agent activity", icon: Activity },
  { id: "memory", name: "Digital twin", icon: BrainCircuit },
  { id: "research", name: "Research lab", icon: FlaskConical },
  { id: "development", name: "Development", icon: Code2 },
  { id: "settings", name: "Settings", icon: Settings2 },
];
function App() {
  const [user, setUser] = useState(null),
    [restoring, setRestoring] = useState(true),
    [tab, setTab] = useState("chat");
  const [theme, setTheme] = useState(
      localStorage.getItem("pais-theme") || "dark",
    ),
    [collapsed, setCollapsed] = useState(false);
  const [conversations, setConversations] = useState([]),
    [conversation, setConversation] = useState(null),
    [search, setSearch] = useState("");
  const [tasks, setTasks] = useState([]),
    [memories, setMemories] = useState([]),
    [projects, setProjects] = useState([]),
    [approvals, setApprovals] = useState([]);
  const [usage, setUsage] = useState(null),
    [config, setConfig] = useState(null),
    [health, setHealth] = useState(null);
  const [activeTask, setActiveTask] = useState(null),
    [events, setEvents] = useState([]),
    [busy, setBusy] = useState(false),
    [live, setLive] = useState(""),
    [error, setError] = useState("");
  const [input, setInput] = useState(""),
    [pendingUser, setPendingUser] = useState(""),
    [reasoning, setReasoning] = useState(false);
  const upload = useRef(),
    end = useRef();
  useEffect(() => {
    restoreSession()
      .then((result) => setUser(result.user))
      .catch(() => {})
      .finally(() => setRestoring(false));
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("pais-theme", theme);
  }, [theme]);
  async function refresh() {
    if (!user) return;
    try {
      const data = await Promise.all(
        [
          "/conversations",
          "/tasks",
          "/memories",
          "/projects",
          "/approvals",
          "/usage",
          "/settings",
          "/system/health",
        ].map((p) => api(p)),
      );
      setConversations(data[0]);
      setTasks(data[1]);
      setMemories(data[2]);
      setProjects(data[3]);
      setApprovals(data[4]);
      setUsage(data[5]);
      setConfig(data[6]);
      setHealth(data[7]);
    } catch (e) {
      setError(e.message);
    }
  }
  useEffect(() => {
    if (user) {
      refresh();
      const timer = setInterval(refresh, 8000);
      return () => clearInterval(timer);
    }
  }, [user?.id]);
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth" });
  }, [live, pendingUser, conversation?.messages?.length]);
  async function openConversation(id) {
    try {
      setConversation(await api("/conversations/" + id));
      setTab("chat");
      setPendingUser("");
      setLive("");
    } catch (e) {
      setError(e.message);
    }
  }
  function newConversation() {
    if (busy) return;
    setConversation(null);
    setTab("chat");
    setLive("");
    setPendingUser("");
    setInput("");
  }
  function onEvent(event, data) {
    setEvents((previous) => [
      ...previous.slice(-99),
      { event, ...data, at: new Date().toISOString() },
    ]);
    if (event === "token") setLive((previous) => previous + data.text);
    if (event === "task_started") setActiveTask(data.task_id);
    if (event === "error")
      setError(data.result || data.message || "Execution failed");
    if (event === "approval_required") refresh();
  }
  async function watch(taskId) {
    setActiveTask(taskId);
    setEvents([]);
    try {
      await readEvents(await request("/tasks/" + taskId + "/events"), onEvent);
    } catch (e) {
      setError(e.message);
    } finally {
      await refresh();
    }
  }
  async function send(event) {
    event?.preventDefault();
    if (!input.trim() || busy) return;
    const message = input.trim();
    setInput("");
    setError("");
    setBusy(true);
    setEvents([]);
    setLive("");
    setPendingUser(message);
    let selected = conversation;
    try {
      if (!selected) {
        selected = await api("/conversations", { method: "POST", body: {} });
        setConversation({ ...selected, messages: [] });
      }
      const response = await request("/chat/stream", {
        method: "POST",
        body: {
          conversation_id: selected.id,
          message,
          idempotency_key: key(),
          reasoning,
        },
      });
      setActiveTask(response.headers.get("X-Task-ID"));
      await readEvents(response, onEvent);
      setConversation(await api("/conversations/" + selected.id));
      setPendingUser("");
      setLive("");
      await refresh();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  async function stop() {
    if (activeTask) {
      try {
        await api("/tasks/" + activeTask + "/cancel", { method: "POST" });
        await refresh();
      } catch (e) {
        setError(e.message);
      }
    }
  }
  async function decide(id, decision) {
    try {
      const result = await api("/approvals/" + id + "/" + decision, {
        method: "POST",
      });
      await refresh();
      await watch(result.task_id);
      if (conversation)
        setConversation(await api("/conversations/" + conversation.id));
    } catch (e) {
      setError(e.message);
    }
  }
  async function uploadFile(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    try {
      const form = new FormData();
      form.append("file", file);
      await api("/uploads", { method: "POST", body: form });
      await refresh();
      setTab("memory");
    } catch (e) {
      setError(e.message);
    }
    event.target.value = "";
  }
  async function logout() {
    try {
      await api("/auth/logout", {
        method: "POST",
        headers: { "X-PAIS-CSRF": "1" },
      });
    } finally {
      setToken("");
      setUser(null);
      setConversation(null);
      setTasks([]);
      setEvents([]);
    }
  }
  if (restoring)
    return (
      <div className="loading">
        <BrainCircuit size={32} />
        <span>Opening your workspace</span>
      </div>
    );
  if (!user) return <SignIn onLogin={setUser} />;
  const pending = approvals.filter((a) => a.status === "pending");
  const running = tasks.filter((t) =>
    ["running", "queued", "awaiting_approval"].includes(t.status),
  );
  const current = tabs.find((t) => t.id === tab);
  return (
    <div className={"app-shell " + (collapsed ? "collapsed" : "")}>
      <aside className="sidebar">
        <div className="sidebar-top">
          <Brand />
          <button
            className="icon-button collapse"
            aria-label="Collapse sidebar"
            onClick={() => setCollapsed(!collapsed)}
          >
            <PanelLeftClose size={18} />
          </button>
        </div>
        <button className="new-chat" onClick={newConversation} disabled={busy}>
          <Plus size={18} />
          <span>New conversation</span>
          <kbd>+</kbd>
        </button>
        <span className="nav-label">YOUR SPACE</span>
        <nav>
          {tabs.map(({ id, name, icon: Icon }) => (
            <button
              key={id}
              title={name}
              className={tab === id ? "active" : ""}
              onClick={() => setTab(id)}
            >
              <Icon size={18} />
              <span>{name}</span>
              {id === "activity" && pending.length > 0 && (
                <b className="count">{pending.length}</b>
              )}
            </button>
          ))}
        </nav>
        <div className="history">
          <span className="nav-label">
            CONVERSATIONS <span>{conversations.length}</span>
          </span>
          <label className="search-box">
            <Search size={15} />
            <input
              aria-label="Search conversations"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search conversations"
            />
          </label>
          <div className="history-list">
            {conversations
              .filter((c) =>
                c.title.toLowerCase().includes(search.toLowerCase()),
              )
              .map((c) => (
                <div
                  key={c.id}
                  className={
                    "history-item " +
                    (conversation?.id === c.id ? "selected" : "")
                  }
                >
                  <button
                    disabled={busy}
                    onClick={() => openConversation(c.id)}
                  >
                    <MessageSquare size={14} />
                    <span>{c.title}</span>
                  </button>
                  <button
                    className="history-delete"
                    aria-label="Delete conversation"
                    onClick={async () => {
                      if (
                        confirm(
                          "Delete this conversation and its task history? Extracted memories can be managed in Digital twin.",
                        )
                      ) {
                        await api("/conversations/" + c.id, {
                          method: "DELETE",
                        }).catch((e) => setError(e.message));
                        if (conversation?.id === c.id) newConversation();
                        refresh();
                      }
                    }}
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
              ))}
            {!conversations.length && (
              <p className="history-empty">
                Your conversations will live here.
              </p>
            )}
          </div>
        </div>
        <div className="sidebar-bottom">
          <div className="local-card">
            <ShieldCheck size={18} />
            <div>
              <strong>Private by design</strong>
              <small>Approval before action</small>
            </div>
          </div>
          <div className="account">
            <div className="avatar">{user.email[0].toUpperCase()}</div>
            <div>
              <strong>{user.email.split("@")[0]}</strong>
              <small>Personal workspace</small>
            </div>
            <button
              className="icon-button"
              aria-label="Sign out"
              onClick={logout}
            >
              <LogOut size={16} />
            </button>
          </div>
        </div>
      </aside>
      <div className="main-shell">
        <header className="topbar">
          <div className="breadcrumb">
            <button
              className="icon-button mobile-menu"
              aria-label="Toggle navigation"
              onClick={() => setCollapsed(!collapsed)}
            >
              <PanelLeftOpen size={18} />
            </button>
            <span>Personal workspace</span>
            <span className="slash">/</span>
            <strong>{current.name}</strong>
          </div>
          <div className="topbar-tools">
            <span className="private-label">
              <ShieldCheck size={14} /> Private
            </span>
            <button
              className="icon-button"
              aria-label="Toggle color theme"
              onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
            >
              {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
            </button>
            <div className="avatar small">{user.email[0].toUpperCase()}</div>
          </div>
        </header>
        {error && (
          <div className="error-banner" role="alert">
            <span>{error}</span>
            <button
              className="icon-button"
              aria-label="Dismiss error"
              onClick={() => setError("")}
            >
              <X size={16} />
            </button>
          </div>
        )}
        {health && !health.llm_configured && (
          <div className="setup-banner">
            <Cpu size={16} />
            <span>
              Connect your DeepSeek key in the backend .env to enable AI
              generation. Your memory and projects are ready to use.
            </span>
            <button onClick={() => setTab("settings")}>View settings</button>
          </div>
        )}
        {tab === "chat" ? (
          <div className="chat-layout">
            <main className="chat-main">
              <div className="chat-toolbar">
                <div>
                  <span className="workspace-pill">
                    <Sparkles size={14} /> PAIS workspace
                  </span>
                  {conversation && (
                    <span className="conversation-title">
                      {conversation.title}
                    </span>
                  )}
                </div>
                <span className="muted text-small">
                  {config?.flash_model || "Default model"}
                </span>
              </div>
              <div className="message-scroll">
                {!conversation?.messages?.length && !pendingUser ? (
                  <div className="welcome">
                    <div className="welcome-mark">
                      <BrainCircuit size={34} />
                    </div>
                    <span className="eyebrow">A SPACE FOR WHAT COMES NEXT</span>
                    <h1>What’s on your mind?</h1>
                    <p>
                      Think it through. Connect the dots. Make something happen.
                      <br />
                      Your personal intelligence, with context that grows with
                      you.
                    </p>
                    <div className="suggestions">
                      {[
                        {
                          icon: BrainCircuit,
                          title: "Build your digital twin",
                          text: "Tell PAIS how you like to work",
                          prompt: "My preferred backend framework is FastAPI.",
                        },
                        {
                          icon: FlaskConical,
                          title: "Follow a research question",
                          text: "Turn curiosity into sourced evidence",
                          prompt:
                            "Research techniques for reducing memory usage during Python PDF generation.",
                        },
                        {
                          icon: Code2,
                          title: "Work through an idea",
                          text: "Plan, build, test, and review",
                          prompt:
                            "Help me plan a FastAPI CRUD application with tests.",
                        },
                      ].map(({ icon: Icon, title, text, prompt }) => (
                        <button key={title} onClick={() => setInput(prompt)}>
                          <Icon size={21} />
                          <strong>{title}</strong>
                          <span>{text}</span>
                        </button>
                      ))}
                    </div>
                    <div className="welcome-note">
                      <ShieldCheck size={15} /> You decide what’s remembered and
                      what gets executed.
                    </div>
                  </div>
                ) : (
                  <div className="messages">
                    {conversation?.messages?.map((m) => (
                      <Message key={m.id} role={m.role} content={m.content} />
                    ))}
                    {pendingUser && (
                      <Message role="user" content={pendingUser} />
                    )}{" "}
                    {live && <Message role="assistant" content={live} />}{" "}
                    {busy && !live && (
                      <div className="thinking">
                        <BrainCircuit size={18} />
                        <span>Working through your request</span>
                        <LoaderCircle className="spin" size={15} />
                      </div>
                    )}
                    <div ref={end} />
                  </div>
                )}
              </div>
              <div className="composer-wrap">
                <form className="composer" onSubmit={send}>
                  <textarea
                    aria-label="Message PAIS"
                    placeholder="Ask, explore, or start something…"
                    value={input}
                    onChange={(e) => setInput(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !e.shiftKey) {
                        e.preventDefault();
                        send();
                      }
                    }}
                    rows={2}
                  />
                  <div className="composer-controls">
                    <div>
                      <button
                        type="button"
                        className="icon-button"
                        title="Upload a text document"
                        onClick={() => upload.current?.click()}
                      >
                        <Paperclip size={18} />
                      </button>
                      <input
                        ref={upload}
                        type="file"
                        accept=".txt,.md,.csv,.py,.pdf"
                        hidden
                        onChange={uploadFile}
                      />
                      <button
                        type="button"
                        className={
                          "model-select " + (reasoning ? "selected" : "")
                        }
                        disabled={!config?.allow_pro}
                        onClick={() => setReasoning(!reasoning)}
                      >
                        <Sparkles size={14} />
                        {reasoning ? "Pro reasoning" : "Flash"}
                        <ChevronDown size={13} />
                      </button>
                    </div>
                    {busy ? (
                      <button
                        type="button"
                        className="send-button stop"
                        aria-label="Stop generation"
                        onClick={stop}
                      >
                        <Square size={16} />
                      </button>
                    ) : (
                      <button
                        className="send-button"
                        disabled={!input.trim()}
                        aria-label="Send message"
                      >
                        <Send size={18} />
                      </button>
                    )}
                  </div>
                </form>
                <p className="composer-note">
                  PAIS can make mistakes. Review sources and approve sensitive
                  actions.
                </p>
              </div>
            </main>
            <aside className="context-panel">
              <div className="context-heading">
                <Activity size={17} />
                <strong>In the loop</strong>
              </div>
              <div className="context-status">
                <span
                  className={running.length ? "status-dot busy" : "status-dot"}
                />
                {running.length
                  ? `${running.length} active task${running.length > 1 ? "s" : ""}`
                  : "Ready when you are"}
              </div>
              <div className="context-section">
                <span className="nav-label">WORKING CONTEXT</span>
                <div className="context-row">
                  <BrainCircuit size={16} />
                  <span>Personal memories</span>
                  <b>{memories.length}</b>
                </div>
                <div className="context-row">
                  <FolderOpen size={16} />
                  <span>Projects</span>
                  <b>{projects.length}</b>
                </div>
                <div className="context-row">
                  <ShieldCheck size={16} />
                  <span>Pending approvals</span>
                  <b>{pending.length}</b>
                </div>
              </div>
              <div className="context-section">
                <span className="nav-label">RECENT ACTIVITY</span>
                {events.length ? (
                  <EventList events={events.slice(-5)} />
                ) : (
                  <p className="muted text-small">
                    Agent and tool activity will appear here as you work.
                  </p>
                )}
              </div>
              <div className="context-footer">
                <Wallet size={17} />
                <div>
                  <span>Estimated API spend</span>
                  <strong>
                    ${(usage?.estimated_cost || 0).toFixed(4)}{" "}
                    <small>USD</small>
                  </strong>
                  <small>Configured application rates</small>
                </div>
              </div>
            </aside>
          </div>
        ) : (
          <main className="page-content">
            {tab === "activity" && (
              <ActivityPage
                tasks={tasks}
                approvals={pending}
                events={events}
                decide={decide}
                stop={async (id) => {
                  await api("/tasks/" + id + "/cancel", { method: "POST" });
                  refresh();
                }}
                watch={watch}
              />
            )}
            {tab === "memory" && (
              <MemoryPage
                memories={memories}
                projects={projects}
                refresh={refresh}
                fail={setError}
              />
            )}
            {tab === "research" && (
              <ResearchPage
                tasks={tasks}
                watch={watch}
                refresh={refresh}
                fail={setError}
              />
            )}
            {tab === "development" && (
              <DevelopmentPage
                projects={projects}
                watch={watch}
                refresh={refresh}
                fail={setError}
              />
            )}
            {tab === "settings" && (
              <SettingsPage
                config={config}
                usage={usage}
                refresh={refresh}
                fail={setError}
              />
            )}
          </main>
        )}
      </div>
    </div>
  );
}

createRoot(document.getElementById("root")).render(<App />);
