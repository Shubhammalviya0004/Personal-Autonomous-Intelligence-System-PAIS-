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
export default function SettingsPage({ config, usage, refresh, fail }) {
  const [schedules, setSchedules] = useState([]);
  async function load() {
    try {
      setSchedules(await api("/schedules"));
    } catch (e) {
      fail(e.message);
    }
  }
  useEffect(() => {
    load();
  }, []);
  if (!config) return <Empty title="Loading configuration" />;
  return (
    <>
      <PageTitle
        eyebrow="THE WAY YOU WORK"
        title="Your intelligence. Your rules."
      >
        Manage memory and recurring work. Provider and security policies are
        configured on the backend.
      </PageTitle>
      <div className="two-column">
        <section className="panel">
          <div className="panel-heading">
            <Cpu size={20} />
            <h2>Model & execution</h2>
          </div>
          <dl className="settings-list">
            <dt>Provider connection</dt>
            <dd>
              <Badge>
                {config.provider_configured ? "configured" : "key required"}
              </Badge>
            </dd>
            <dt>Default model</dt>
            <dd>{config.flash_model}</dd>
            <dt>Reasoning model</dt>
            <dd>{config.pro_model}</dd>
            <dt>Pro routing</dt>
            <dd>{config.allow_pro ? "Enabled" : "Disabled"}</dd>
            <dt>Task token limit</dt>
            <dd>{config.task_token_budget.toLocaleString()}</dd>
            <dt>Maximum agent rounds</dt>
            <dd>{config.max_agent_rounds}</dd>
          </dl>
          <p className="settings-note">
            Set PAIS_DEEPSEEK_API_KEY in the backend .env file and restart.
            Provider credentials are never returned to the browser.
          </p>
        </section>
        <section className="panel">
          <div className="panel-heading">
            <Wallet size={20} />
            <h2>API budget</h2>
          </div>
          <div className="budget-number">
            ${(usage?.estimated_cost || 0).toFixed(4)}
            <span>estimated USD · recent requests</span>
          </div>
          <dl className="settings-list">
            <dt>Application daily cap</dt>
            <dd>${config.daily_budget_usd.toFixed(2)}</dd>
            <dt>Application monthly cap</dt>
            <dd>${config.monthly_budget_usd.toFixed(2)}</dd>
            <dt>Provider-reported tokens</dt>
            <dd>{(usage?.provider_reported_tokens || 0).toLocaleString()}</dd>
          </dl>
          <p className="settings-note">
            Costs use configured rates. Reported token usage is separate from
            provider billing. Ambiguous requests retain conservative
            reservations.
          </p>
        </section>
        <section className="panel">
          <div className="panel-heading">
            <BrainCircuit size={20} />
            <h2>Memory & privacy</h2>
          </div>
          <div className="toggle-row">
            <div>
              <strong>Learn explicit preferences</strong>
              <p>
                Remember clearly stated preferences from completed
                conversations.
              </p>
            </div>
            <button
              className={"toggle " + (config.memory_enabled ? "on" : "")}
              role="switch"
              aria-checked={config.memory_enabled}
              aria-label="Learn explicit preferences"
              onClick={async () => {
                try {
                  await api("/auth/me", {
                    method: "PATCH",
                    body: { memory_enabled: !config.memory_enabled },
                  });
                  refresh();
                } catch (e) {
                  fail(e.message);
                }
              }}
            >
              <span />
            </button>
          </div>
          <dl className="settings-list">
            <dt>Semantic retrieval</dt>
            <dd>{config.semantic_enabled ? "Enabled" : "Disabled"}</dd>
            <dt>Knowledge graph</dt>
            <dd>{config.graph_configured ? "Configured" : "Not configured"}</dd>
          </dl>
          <button
            className="secondary"
            onClick={async () => {
              try {
                await api("/memories/reconcile", { method: "POST" });
                refresh();
              } catch (e) {
                fail(e.message);
              }
            }}
          >
            <Network size={16} />
            Queue memory reconciliation
          </button>
          <p className="settings-note">
            Review, correct, confirm, and delete individual memories in Digital
            twin.
          </p>
        </section>
        <section className="panel">
          <div className="panel-heading">
            <ShieldCheck size={20} />
            <h2>Permissions</h2>
          </div>
          <p>{config.execution_policy}</p>
          <ul className="policy-list">
            <li>Tools are restricted by agent capability.</li>
            <li>Generated code executes only inside Docker.</li>
            <li>Project files stay within owned workspaces.</li>
            <li>Reflection creates proposals for review.</li>
          </ul>
          <p className="settings-note">
            Application policies and budget limits are controlled by backend
            environment configuration.
          </p>
        </section>
      </div>
      <section className="panel">
        <div className="panel-heading">
          <Clock3 size={20} />
          <h2>Approved recurring work</h2>
        </div>
        {schedules.map((s) => (
          <div className="schedule" key={s.id}>
            <div>
              <strong>{s.objective}</strong>
              <p>
                Every {s.interval_minutes} minutes · Next {date(s.next_run_at)}
              </p>
            </div>
            <button
              className="icon-button"
              aria-label="Delete schedule"
              onClick={async () => {
                try {
                  await api("/schedules/" + s.id, { method: "DELETE" });
                  load();
                } catch (e) {
                  fail(e.message);
                }
              }}
            >
              <Trash2 size={16} />
            </button>
          </div>
        ))}
        <form
          className="schedule-form"
          onSubmit={async (e) => {
            e.preventDefault();
            const form = Object.fromEntries(new FormData(e.target));
            try {
              await api("/schedules", {
                method: "POST",
                body: {
                  ...form,
                  interval_minutes: Number(form.interval_minutes),
                },
              });
              e.target.reset();
              load();
            } catch (err) {
              fail(err.message);
            }
          }}
        >
          <label>
            Objective
            <input
              name="objective"
              placeholder="e.g. Remind me to review project goals"
              minLength={3}
              maxLength={2000}
              required
            />
          </label>
          <label>
            Every (minutes)
            <input
              name="interval_minutes"
              type="number"
              min={15}
              max={525600}
              defaultValue={1440}
              required
            />
          </label>
          <button className="primary">Authorize schedule</button>
        </form>
        <p className="settings-note">
          Scheduled tasks use the same token and cost limits. Sensitive tools
          still require individual approval.
        </p>
      </section>
    </>
  );
}
