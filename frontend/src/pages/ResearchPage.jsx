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
export default function ResearchPage({ tasks, watch, refresh, fail }) {
  const [sessions, setSessions] = useState([]),
    [selected, setSelected] = useState(null),
    [papers, setPapers] = useState([]),
    [experiments, setExperiments] = useState([]),
    [objective, setObjective] = useState(""),
    [busy, setBusy] = useState(false);
  async function load() {
    try {
      setSessions(await api("/research"));
      setExperiments(await api("/experiments"));
    } catch (e) {
      fail(e.message);
    }
  }
  useEffect(() => {
    load();
  }, [tasks.map((t) => t.status).join(",")]);
  async function inspect(id) {
    try {
      const [session, sources] = await Promise.all([
        api("/research/" + id),
        api("/research/" + id + "/papers"),
      ]);
      setSelected(session);
      setPapers(sources);
    } catch (e) {
      fail(e.message);
    }
  }
  async function start(e) {
    e.preventDefault();
    setBusy(true);
    try {
      const result = await api("/research", {
        method: "POST",
        body: { objective, idempotency_key: key() },
      });
      await watch(result.task_id);
      await load();
      await refresh();
    } catch (e) {
      fail(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <PageTitle
        eyebrow="FROM CURIOSITY TO EVIDENCE"
        title="Make room for discovery."
      >
        Find real sources, compare evidence, and develop testable ideas.
      </PageTitle>
      <section className="panel research-input">
        <div className="panel-heading">
          <FlaskConical size={22} />
          <h2>What would you like to investigate?</h2>
        </div>
        <form onSubmit={start}>
          <textarea
            aria-label="Research objective"
            rows={3}
            value={objective}
            onChange={(e) => setObjective(e.target.value)}
            placeholder="e.g. Techniques for reducing memory usage during Python PDF generation"
            minLength={3}
            required
          />
          <div className="form-footer">
            <span className="muted text-small">
              Crossref · arXiv · OpenAlex · Abstract-level evidence
            </span>
            <button className="primary" disabled={busy}>
              {busy ? (
                <LoaderCircle size={16} className="spin" />
              ) : (
                <Search size={16} />
              )}
              Start research
            </button>
          </div>
        </form>
      </section>
      <div className="two-column research-columns">
        <section className="panel">
          <div className="panel-heading">
            <h2>Research notebook</h2>
            <span className="muted text-small">{sessions.length} sessions</span>
          </div>
          {sessions.length ? (
            sessions.map((s) => (
              <button
                className={
                  "notebook-item " + (selected?.id === s.id ? "selected" : "")
                }
                key={s.id}
                onClick={() => inspect(s.id)}
              >
                <BookOpen size={20} />
                <div>
                  <strong>{s.objective}</strong>
                  <span>{date(s.created_at)}</span>
                </div>
                <ChevronRight size={16} />
              </button>
            ))
          ) : (
            <Empty icon={BookOpen} title="An open notebook">
              Your research sessions and original source links will be preserved
              here.
            </Empty>
          )}
        </section>
        <section className="panel">
          {selected ? (
            <>
              <div className="panel-heading">
                <h2>Research report</h2>
                <button
                  className="icon-button"
                  aria-label="Refresh report"
                  onClick={() => inspect(selected.id)}
                >
                  <Activity size={17} />
                </button>
              </div>
              <Markdown>
                {selected.report ||
                  "Report is not available yet. Check task activity for progress or budget limits."}
              </Markdown>
              {selected.hypotheses?.length > 0 && (
                <>
                  <h3>Untested hypotheses</h3>
                  {selected.hypotheses.map((h) => (
                    <div className="hypothesis" key={h.id}>
                      <Badge>{h.status}</Badge>
                      <h3>{h.statement}</h3>
                      <p>{h.method}</p>
                      <small>Metric: {h.metric}</small>
                    </div>
                  ))}
                </>
              )}
              <h3>Sources</h3>
              {papers.map((p) => (
                <div className="paper" key={p.id}>
                  <Badge>{p.source}</Badge>
                  <a href={p.url} target="_blank" rel="noreferrer">
                    {p.title}
                    <ExternalLink size={13} />
                  </a>
                  <p>
                    {p.abstract || "No abstract available from this source."}
                  </p>
                  <small className="muted">
                    {p.identifier} · Retrieved {date(p.retrieved_at)}
                  </small>
                </div>
              ))}
            </>
          ) : (
            <Empty icon={FlaskConical} title="Evidence, before conclusions">
              Open a session to see its papers, hypotheses, and cited report.
            </Empty>
          )}
        </section>
      </div>
      <section className="panel">
        <div className="panel-heading">
          <h2>Experiments</h2>
          <span className="muted text-small">
            Executed only after your approval
          </span>
        </div>
        {!experiments.length ? (
          <Empty icon={Cpu} title="Ideas become experiments">
            Ask PAIS in the workspace to compare algorithms or run a controlled
            benchmark. Review the generated code before approving execution.
          </Empty>
        ) : (
          experiments.map((e) => (
            <div className="experiment" key={e.id}>
              <h3>{e.description}</h3>
              <span className="muted text-small">Requested seed: {e.seed}</span>
              {e.runs.map((r) => (
                <div key={r.id}>
                  <Badge>{r.status}</Badge>
                  <span className="muted text-small">
                    {" "}
                    · {r.duration_ms} ms · Exit {r.exit_code ?? "unavailable"}
                  </span>
                  <pre>{r.stdout || r.stderr}</pre>
                  {Object.keys(r.metrics).length > 0 && (
                    <pre>{JSON.stringify(r.metrics, null, 2)}</pre>
                  )}
                  {r.artifacts.map((a) => (
                    <button
                      className="secondary"
                      key={a.name}
                      onClick={async () => {
                        try {
                          const blob = await (
                            await request(
                              "/experiments/runs/" +
                                r.id +
                                "/artifacts/" +
                                a.name,
                            )
                          ).blob();
                          const url = URL.createObjectURL(blob);
                          const link = document.createElement("a");
                          link.href = url;
                          link.download = a.name;
                          link.click();
                          URL.revokeObjectURL(url);
                        } catch (err) {
                          fail(err.message);
                        }
                      }}
                    >
                      {a.name}
                    </button>
                  ))}
                </div>
              ))}
            </div>
          ))
        )}
      </section>
    </>
  );
}
