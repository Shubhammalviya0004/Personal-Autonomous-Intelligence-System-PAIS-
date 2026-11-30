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
export default function DevelopmentPage({ projects, watch, refresh, fail }) {
  const [selected, setSelected] = useState(null),
    [file, setFile] = useState(null),
    [objective, setObjective] = useState(""),
    [busy, setBusy] = useState(false),
    [creating, setCreating] = useState(false);
  async function inspect(id) {
    try {
      setSelected(await api("/projects/" + id));
      setFile(null);
    } catch (e) {
      fail(e.message);
    }
  }
  async function create(e) {
    e.preventDefault();
    try {
      const record = await api("/projects", {
        method: "POST",
        body: Object.fromEntries(new FormData(e.target)),
      });
      await refresh();
      await inspect(record.id);
      setCreating(false);
    } catch (e) {
      fail(e.message);
    }
  }
  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    try {
      const result = await api("/projects/" + selected.id + "/tasks", {
        method: "POST",
        body: { objective, idempotency_key: key() },
      });
      await watch(result.task_id);
      await inspect(selected.id);
      await refresh();
    } catch (err) {
      fail(err.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <PageTitle
        eyebrow="BUILD WITH INTENTION"
        title="From an idea to working code."
        action={
          <button className="primary" onClick={() => setCreating(true)}>
            <Plus size={17} />
            New project
          </button>
        }
      >
        Isolated project workspaces, reviewable changes, and tests in a
        restricted sandbox.
      </PageTitle>
      <div className="project-grid">
        {projects.map((p) => (
          <button
            className={
              "project-card " + (selected?.id === p.id ? "selected" : "")
            }
            key={p.id}
            onClick={() => inspect(p.id)}
          >
            <FolderOpen size={24} />
            <h3>{p.name}</h3>
            <p>{p.description || "Open workspace"}</p>
            <span>{date(p.created_at)}</span>
          </button>
        ))}
      </div>
      {!projects.length && (
        <section className="panel">
          <Empty icon={Code2} title="A home for your next build">
            Create a project, then give PAIS a development objective. File
            changes and test execution require your approval.
          </Empty>
        </section>
      )}
      {selected && (
        <>
          <section className="panel">
            <div className="panel-heading">
              <h2>{selected.name}</h2>
              <button
                className="secondary"
                onClick={() => inspect(selected.id)}
              >
                Refresh files
              </button>
            </div>
            <form onSubmit={submit}>
              <textarea
                value={objective}
                onChange={(e) => setObjective(e.target.value)}
                aria-label="Development objective"
                placeholder="e.g. Create a FastAPI CRUD app with SQLite and tests"
                rows={3}
                minLength={3}
                required
              />
              <div className="form-footer">
                <span className="muted text-small">
                  Proposed changes appear in Agent activity for approval.
                </span>
                <button className="primary" disabled={busy}>
                  {busy ? (
                    <LoaderCircle className="spin" size={16} />
                  ) : (
                    <Code2 size={16} />
                  )}
                  Start task
                </button>
              </div>
            </form>
          </section>
          <div className="two-column">
            <section className="panel">
              <div className="panel-heading">
                <h2>Project explorer</h2>
              </div>
              {selected.files.length ? (
                selected.files.map((f) => (
                  <button
                    className="file-item"
                    key={f.path}
                    onClick={async () => {
                      try {
                        setFile({
                          path: f.path,
                          ...(await api(
                            "/projects/" +
                              selected.id +
                              "/file?path=" +
                              encodeURIComponent(f.path),
                          )),
                        });
                      } catch (e) {
                        fail(e.message);
                      }
                    }}
                  >
                    <FileCode2 size={17} />
                    {f.path}
                    <span>{f.size} B</span>
                  </button>
                ))
              ) : (
                <Empty icon={FolderOpen} title="Ready for a first file">
                  Approved file changes will appear here.
                </Empty>
              )}
            </section>
            <section className="panel">
              <div className="panel-heading">
                <h2>{file?.path || "Code and changes"}</h2>
              </div>
              {file ? (
                <pre>{file.content}</pre>
              ) : selected.changes.length ? (
                selected.changes.map((c) => (
                  <div key={c.id}>
                    <h3>{c.path}</h3>
                    <pre className="diff">{c.diff}</pre>
                  </div>
                ))
              ) : (
                <Empty icon={FileCode2} title="Every change has a trace">
                  Inspect files and unified diffs after approving a proposed
                  change.
                </Empty>
              )}
            </section>
          </div>
        </>
      )}
      {creating && (
        <div className="modal-backdrop">
          <section
            className="modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="project-dialog"
          >
            <div className="panel-heading">
              <h2 id="project-dialog">New project</h2>
              <button
                className="icon-button"
                aria-label="Close project editor"
                onClick={() => setCreating(false)}
              >
                <X size={18} />
              </button>
            </div>
            <form onSubmit={create}>
              <label>
                Name
                <input name="name" maxLength={160} required />
              </label>
              <label>
                Description
                <textarea name="description" maxLength={4000} rows={3} />
              </label>
              <button className="primary wide">Create workspace</button>
            </form>
          </section>
        </div>
      )}
    </>
  );
}
