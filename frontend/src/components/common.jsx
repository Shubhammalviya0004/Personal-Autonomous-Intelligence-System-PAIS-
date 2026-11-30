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
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
const Markdown = ({ children }) => (
  <div className="markdown">
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      components={{
        a: ({ children, href }) => (
          <a href={href} target="_blank" rel="noreferrer">
            {children}
          </a>
        ),
      }}
    >
      {children || ""}
    </ReactMarkdown>
  </div>
);
const Empty = ({ icon: Icon = FolderOpen, title, children }) => (
  <div className="empty">
    <Icon size={28} />
    <h3>{title}</h3>
    <p>{children}</p>
  </div>
);
const Badge = ({ children }) => (
  <span className={"badge " + String(children).replaceAll(" ", "_")}>
    {String(children).replaceAll("_", " ")}
  </span>
);

function Brand() {
  return (
    <div className="brand">
      <div className="brand-icon">
        <BrainCircuit size={24} />
      </div>
      <strong>
        pais<span> / </span>
      </strong>
      <span className="brand-caption">personal intelligence</span>
    </div>
  );
}

function Message({ role, content }) {
  return (
    <article className={"message " + role}>
      <div className={"message-avatar " + role}>
        {role === "user" ? "You" : <BrainCircuit size={20} />}
      </div>
      <div>
        <span className="message-author">
          {role === "user" ? "You" : "PAIS"}
        </span>
        <Markdown>{content}</Markdown>
      </div>
    </article>
  );
}
function EventList({ events }) {
  return (
    <div className="event-list">
      {events.map((e, i) => (
        <div key={i}>
          <span className="timeline-dot" />
          <div>
            <strong>{e.agent || e.tool || e.event.replaceAll("_", " ")}</strong>
            <p>{e.message || e.status || e.event.replaceAll("_", " ")}</p>
          </div>
        </div>
      ))}
    </div>
  );
}
function PageTitle({ eyebrow, title, children, action }) {
  return (
    <div className="page-title">
      <div>
        <span className="eyebrow">{eyebrow}</span>
        <h1>{title}</h1>
        <p>{children}</p>
      </div>
      {action}
    </div>
  );
}
function Stat({ label, value, icon: Icon }) {
  return (
    <div className="stat">
      <Icon size={19} />
      <strong>{value}</strong>
      <span>{label}</span>
    </div>
  );
}

export { Brand, Markdown, Empty, Badge, Message, PageTitle, EventList, Stat };
