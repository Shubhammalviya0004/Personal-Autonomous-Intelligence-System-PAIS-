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
export default function ActivityPage({
  tasks,
  approvals,
  events,
  decide,
  stop,
  watch,
}) {
  const [detail, setDetail] = useState(null);
  return (
    <>
      <PageTitle
        eyebrow="VISIBLE, CONTROLLED EXECUTION"
        title="A clear view of the work."
      >
        Follow tasks, inspect tool activity, and decide what happens next.
      </PageTitle>
      <div className="stat-grid">
        <Stat label="Total tasks" value={tasks.length} icon={Activity} />
        <Stat
          label="Completed"
          value={tasks.filter((t) => t.status === "completed").length}
          icon={Check}
        />
        <Stat
          label="Awaiting your approval"
          value={approvals.length}
          icon={ShieldCheck}
        />
        <Stat
          label="Reported task tokens"
          value={tasks.reduce((n, t) => n + t.tokens_used, 0).toLocaleString()}
          icon={Cpu}
        />
      </div>
      {approvals.length > 0 && (
        <section className="panel approval-panel">
          <div className="panel-heading">
            <ShieldCheck size={20} />
            <h2>Your approval is needed</h2>
          </div>
          {approvals.map((a) => (
            <div className="approval" key={a.id}>
              <div>
                <strong>{a.tool.replaceAll("_", " ")}</strong>
                <span className="muted text-small">
                  {" "}
                  · Expires {date(a.expires_at)}
                </span>
                <pre>{JSON.stringify(a.arguments, null, 2)}</pre>
                <small className="muted">
                  Approval applies to these exact arguments.
                </small>
              </div>
              <div className="button-row">
                <button
                  className="secondary"
                  onClick={() => decide(a.id, "reject")}
                >
                  <X size={15} />
                  Reject
                </button>
                <button
                  className="primary"
                  onClick={() => decide(a.id, "approve")}
                >
                  <Check size={15} />
                  Approve
                </button>
              </div>
            </div>
          ))}
        </section>
      )}
      <div className="two-column">
        <section className="panel">
          <div className="panel-heading">
            <h2>Task history</h2>
            <span className="muted text-small">Most recent first</span>
          </div>
          {!tasks.length ? (
            <Empty icon={Activity} title="Nothing running yet">
              Start a conversation or research question to see the work unfold.
            </Empty>
          ) : (
            <div className="task-list">
              {tasks.map((t) => (
                <div className="task-card" key={t.id}>
                  <button
                    className="task-description"
                    onClick={async () => setDetail(await api("/tasks/" + t.id))}
                  >
                    <strong>{t.objective}</strong>
                    <span>
                      {date(t.created_at)} · {t.kind} · {t.tokens_used} tokens
                    </span>
                  </button>
                  <Badge>{t.status}</Badge>
                  {["running", "queued", "awaiting_approval"].includes(
                    t.status,
                  ) && (
                    <button
                      className="icon-button"
                      title="Cancel task"
                      onClick={() => stop(t.id)}
                    >
                      <Square size={15} />
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
        <section className="panel">
          <div className="panel-heading">
            <h2>Execution activity</h2>
          </div>
          {events.length ? (
            <EventList events={events} />
          ) : (
            <Empty icon={Network} title="A trace of every step">
              Activity from your next task will appear here.
            </Empty>
          )}
        </section>
      </div>
      {detail && (
        <section className="panel">
          <div className="panel-heading">
            <h2>Task details</h2>
            <button className="icon-button" onClick={() => setDetail(null)}>
              <X size={18} />
            </button>
          </div>
          <Badge>{detail.status}</Badge>
          <Markdown>{detail.result || detail.objective}</Markdown>
          <details>
            <summary>Plans, agents, and tools</summary>
            <pre>
              {JSON.stringify(
                {
                  steps: detail.steps,
                  agents: detail.agent_runs,
                  tools: detail.tool_executions,
                },
                null,
                2,
              )}
            </pre>
          </details>
          <button className="secondary" onClick={() => watch(detail.id)}>
            Read execution events
          </button>
        </section>
      )}
    </>
  );
}
