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
import { key, date } from "../utils";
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
export default function MemoryPage({ memories, projects, refresh, fail }) {
  const [filter, setFilter] = useState("all"),
    [query, setQuery] = useState(""),
    [editing, setEditing] = useState(null),
    [results, setResults] = useState(null),
    [twin, setTwin] = useState(null);
  useEffect(() => {
    api("/twin")
      .then(setTwin)
      .catch((e) => fail(e.message));
  }, [memories.length]);
  async function save(event) {
    event.preventDefault();
    const form = Object.fromEntries(new FormData(event.target));
    try {
      await api(editing.id ? "/memories/" + editing.id : "/memories", {
        method: editing.id ? "PATCH" : "POST",
        body: editing.id ? { content: form.content } : form,
      });
      setEditing(null);
      setResults(null);
      await refresh();
    } catch (e) {
      fail(e.message);
    }
  }
  const categories = ["all", ...new Set(memories.map((m) => m.memory_type))];
  const visible = (results || memories).filter(
    (m) => filter === "all" || m.memory_type === filter,
  );
  return (
    <>
      <PageTitle
        eyebrow="KNOWLEDGE WITH CONTEXT"
        title="A clearer picture of you."
        action={
          <button className="primary" onClick={() => setEditing({})}>
            <Plus size={17} />
            Add memory
          </button>
        }
      >
        A living record of what you share, with the evidence behind every
        memory.
      </PageTitle>
      <div className="stat-grid">
        <Stat
          label="Personal memories"
          value={memories.length}
          icon={BrainCircuit}
        />
        <Stat
          label="Preferences"
          value={memories.filter((m) => m.memory_type === "preference").length}
          icon={Sparkles}
        />
        <Stat
          label="Known projects"
          value={projects.length}
          icon={FolderOpen}
        />
        <Stat
          label="Need confirmation"
          value={
            memories.filter(
              (m) => m.verification_status === "pending_confirmation",
            ).length
          }
          icon={ShieldCheck}
        />
      </div>
      <section className="panel">
        <div className="memory-toolbar">
          <div className="filter-tabs">
            {categories.map((c) => (
              <button
                key={c}
                className={filter === c ? "selected" : ""}
                onClick={() => setFilter(c)}
              >
                {c === "all" ? "All memories" : c}
              </button>
            ))}
          </div>
          <form
            className="search-box"
            onSubmit={async (e) => {
              e.preventDefault();
              try {
                setResults(
                  query.trim()
                    ? await api("/memories/search", {
                        method: "POST",
                        body: { query },
                      })
                    : null,
                );
              } catch (e) {
                fail(e.message);
              }
            }}
          >
            <Search size={16} />
            <input
              aria-label="Search memories"
              placeholder="Search your knowledge"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                if (!e.target.value) setResults(null);
              }}
            />
          </form>
        </div>
        {!visible.length ? (
          <Empty icon={BrainCircuit} title="Your context starts with you">
            Share an explicit preference in a conversation or add a memory. You
            can inspect, correct, and delete it here.
          </Empty>
        ) : (
          <div className="memory-grid">
            {visible.map((m) => (
              <article className="memory-card" key={m.id}>
                <div className="memory-card-top">
                  <Badge>{m.memory_type}</Badge>
                  <div className="button-row">
                    <button
                      className="icon-button"
                      aria-label="Edit memory"
                      onClick={() => setEditing(m)}
                    >
                      <Pencil size={14} />
                    </button>
                    <button
                      className="icon-button"
                      aria-label="Delete memory"
                      onClick={async () => {
                        try {
                          await api("/memories/" + m.id, { method: "DELETE" });
                          setResults(null);
                          refresh();
                        } catch (e) {
                          fail(e.message);
                        }
                      }}
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>
                <p>{m.content}</p>
                <div className="memory-meta">
                  <span>{m.scope}</span>
                  <span>{Math.round(m.confidence * 100)}% confidence</span>
                </div>
                <small className="muted">
                  Source: {m.source_type} · {m.source_id.slice(0, 16)}
                  <br />
                  {date(m.created_at)}
                </small>
                <div className="memory-verification">
                  <Badge>{m.verification_status}</Badge>
                  {m.verification_status === "pending_confirmation" && (
                    <button
                      className="text-button"
                      onClick={async () => {
                        try {
                          await api("/memories/" + m.id + "/confirm", {
                            method: "POST",
                          });
                          refresh();
                        } catch (e) {
                          fail(e.message);
                        }
                      }}
                    >
                      Confirm
                    </button>
                  )}
                </div>
              </article>
            ))}
          </div>
        )}
      </section>
      <section className="panel">
        <div className="panel-heading">
          <h2>Knowledge connections</h2>
          <span className="muted text-small">From recorded evidence</span>
        </div>
        {twin?.entities?.length ? (
          <div className="knowledge-view">
            <svg
              viewBox="0 0 800 300"
              role="img"
              aria-label="Your recorded knowledge connections"
            >
              <circle cx="400" cy="150" r="34" className="graph-center" />
              <text x="400" y="155" textAnchor="middle">
                You
              </text>
              {twin.entities.slice(0, 10).map((e, i, all) => {
                const angle = (i / all.length) * Math.PI * 2;
                const x = 400 + Math.cos(angle) * 275,
                  y = 150 + Math.sin(angle) * 100;
                return (
                  <g key={e.id}>
                    <line x1="400" y1="150" x2={x} y2={y} />
                    <rect
                      x={x - 74}
                      y={y - 18}
                      width="148"
                      height="36"
                      rx="8"
                    />
                    <text x={x} y={y + 5} textAnchor="middle">
                      {e.name.slice(0, 20)}
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>
        ) : (
          <Empty icon={Network} title="Connect what matters">
            Connections appear as preferences and facts are recorded.
          </Empty>
        )}
      </section>
      {editing && (
        <div className="modal-backdrop">
          <section
            className="modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="memory-dialog"
          >
            <div className="panel-heading">
              <h2 id="memory-dialog">
                {editing.id ? "Correct memory" : "Add a memory"}
              </h2>
              <button
                className="icon-button"
                aria-label="Close memory editor"
                onClick={() => setEditing(null)}
              >
                <X size={19} />
              </button>
            </div>
            <form onSubmit={save}>
              <label>
                Content
                <textarea
                  name="content"
                  defaultValue={editing.content}
                  maxLength={4000}
                  rows={5}
                  required
                />
              </label>
              {!editing.id && (
                <>
                  <label>
                    Category
                    <select name="memory_type">
                      {[
                        "semantic",
                        "preference",
                        "episodic",
                        "procedural",
                        "reflective",
                        "goal",
                        "profile",
                      ].map((t) => (
                        <option key={t}>{t}</option>
                      ))}
                    </select>
                  </label>
                  <label>
                    Scope
                    <input
                      name="scope"
                      defaultValue="global"
                      maxLength={160}
                      required
                    />
                  </label>
                  <label>
                    Subject
                    <input
                      name="subject"
                      placeholder="e.g. backend framework"
                      maxLength={120}
                    />
                  </label>
                </>
              )}
              <button className="primary wide">Save memory</button>
            </form>
          </section>
        </div>
      )}
    </>
  );
}
