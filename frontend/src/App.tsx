import {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type { Edge, Node } from "@xyflow/react";
import { createClient, type Session } from "@supabase/supabase-js";
import "@xyflow/react/dist/style.css";
const ExecutionGraph = lazy(() => import("./ExecutionGraph"));
const RevenueChart = lazy(() =>
  import("./Charts").then((m) => ({ default: m.RevenueChart })),
);
const ForecastChart = lazy(() =>
  import("./Charts").then((m) => ({ default: m.ForecastChart })),
);

type Config = {
  execution_backend?: string;
  execution_type: string;
  environment: string;
  database_profile: string;
  supabase_url: string;
  supabase_publishable_key: string;
  fault_injection_enabled: boolean;
  guest_runs_enabled?: boolean;
  guest_session_active?: boolean;
  limitations: string[];
};
type Dataset = {
  dataset_version: string;
  profile: string;
  end_date: string;
  row_counts: Record<string, number>;
};
type PlannedTask = {
  task_id: string;
  capability: string;
  dependencies?: string[];
};
type Event = {
  sequence: number;
  event_type: string;
  emitted_at: string;
  payload: {
    task_id?: string;
    attempt?: number;
    status?: string;
    code?: string;
    plan?: { tasks: PlannedTask[] };
    [key: string]: unknown;
  };
};
type Revenue = {
  kind: string;
  current: number;
  previous: number;
  delta: number;
  change_pct: number | null;
  monthly: { date: string; revenue: number }[];
  contributions: {
    country: string;
    category: string;
    current: number;
    previous: number;
    delta: number;
  }[];
  findings: string[];
  limitations: string[];
  lineage: { query: string; row_count: number }[];
};
type Forecast = {
  selected_model: string;
  horizon: number;
  forecast: {
    date: string;
    prediction: number;
    lower80: number;
    upper80: number;
  }[];
  test_metrics: Record<string, number | null>;
  validation_mae: Record<string, number>;
  limitations: string[];
};
type Customers = {
  selected_model: string;
  eligible_customers: number;
  test_metrics: Record<string, number | null>;
  risk_leaders?: {
    customer_id: string;
    country_code: string;
    inactivity_probability: number;
  }[];
  top_customers: {
    customer_id: string;
    country_code: string;
    recency: number;
    frequency: number;
    monetary: number;
    inactivity_probability: number;
    priority: number;
  }[];
  limitations: string[];
};
type Run = {
  is_example?: boolean;
  title?: string;
  events?: Event[];
  run_id: string;
  question: string;
  status: string;
  execution_type: string;
  error_code?: string;
  created_at: string;
  result?: {
    database_profile?: string;
    results: {
      revenue?: Revenue;
      forecast?: Forecast;
      customers?: Customers;
      research?: Research;
    };
    report?: {
      claims: { task_id: string; text: string; citation_chunk_ids: string[] }[];
      limitations: string[];
    } | null;
    judge?: { decision: string; explanation: string } | null;
    review?: { decision: string; code: string; explanation: string };
    failures: Record<string, string>;
    limitations?: string[];
    plan: { tasks: PlannedTask[] };
  };
};
type Research = {
  retrieval: string;
  citations: {
    chunk_id: string;
    document_id: string;
    version: number;
    title: string;
    text: string;
    checksum: string;
    rerank_score: number;
  }[];
  limitations: string[];
};
const money = (n: number) =>
  new Intl.NumberFormat("en-AE", { maximumFractionDigits: 0 }).format(n);
const active = (status: string) => ["queued", "running"].includes(status);
const greetingOnly = /^(?:(?:hi|hello|hey)(?: there| aegis(?:ai)?)?|good (?:morning|afternoon|evening))[.!?,\s]*$/i;
const helpQuestions = [
  /^(?:help(?: me)?|(?:can you )?help me get started|can you guide me|getting started|what can i ask(?: here)?|what can (?:you|i) do(?: here| with (?:this(?: app)?|aegisai))?)[.!?\s]*$/i,
  /^(?:how (?:can|do|should) i|how to) (?:get started|(?:use|test|try) (?:this|the app|aegisai|the demo|this (?:app|site|tool|platform|demo)))[.!?\s]*$/i,
  /^how does (?:this|this app|this tool|aegisai) work[.!?\s]*$/i,
  /^(?:do i need (?:an account|to sign (?:in|up)|to upload (?:data|files))|can i use (?:this|the app) without (?:signing in|an account))[.!?\s]*$/i,
  /^what (?:is|does) (?:this|this app|aegisai)(?: do)?[.!?\s]*$/i,
  /^what (?:(?:kind|type|kinds|types) of )?(?:data|questions|prompts) (?:is available|are available|(?:can|should) i (?:ask|try|use|test)|do you have)(?: here| in (?:this app|the database))?[.!?\s]*$/i,
];

type View = "workspace" | "guide" | "recorded-demo" | "history" | "data" | "evaluation";

function currentView(): View {
  const hash = window.location.hash.slice(1);
  if (hash === "guide" || hash === "recorded-demo" || hash === "history" || hash === "data" || hash === "evaluation") return hash;
  return "workspace";
}

function Loading({ children }: { children?: string }) {
  return (
    <span className="loading-status" role="status" aria-label={children}>
      <span className="spinner" aria-hidden="true" />
      {children}
    </span>
  );
}

export default function App() {
  const [config, setConfig] = useState<Config | null>(null);
  const [dataset, setDataset] = useState<Dataset | null>(null);
  const [history, setHistory] = useState<Run[]>([]);
  const [recorded, setRecorded] = useState<Run[]>([]);
  const [chatRun, setRun] = useState<Run | null>(null);
  const [runId, setRunId] = useState<string | null>(null);
  const [streamEpoch, setStreamEpoch] = useState(0);
  const [chatEvents, setEvents] = useState<Event[]>([]);
  const [question, setQuestion] = useState("");
  const [fault, setFault] = useState("none");
  const [view, setView] = useState(currentView);
  const [tab, setTab] = useState("findings");
  const [busy, setBusy] = useState(false);
  const [guideBusy, setGuideBusy] = useState(false);
  const [guideReply, setGuideReply] = useState("");
  const [guideError, setGuideError] = useState("");
  const [guideQuestion, setGuideQuestion] = useState("");
  const [onboarding, setOnboarding] = useState<{ reply?: string; error?: string }>({});
  const [guideRetry, setGuideRetry] = useState(0);
  const [demoRun, setDemoRun] = useState<Run | null>(null);
  const [selectedDemo, setSelectedDemo] = useState<string | null>(null);
  const [demoError, setDemoError] = useState("");
  const [demoRetry, setDemoRetry] = useState(0);
  const demoId = selectedDemo ?? recorded[0]?.run_id;
  const isDemo = view === "recorded-demo";
  const run = isDemo ? (demoRun?.run_id === demoId ? demoRun : null) : chatRun;
  const events = isDemo ? run?.events ?? [] : chatEvents;
  const [runAction, setRunAction] = useState("");
  const [authBusy, setAuthBusy] = useState(false);
  const [error, setError] = useState("");
  const [connection, setConnection] = useState("Connecting");
  const [theme, setTheme] = useState(
    () => localStorage.getItem("aegis-theme") || "dark",
  );
  const [session, setSession] = useState<Session | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loginOpen, setLoginOpen] = useState(false);
  const guestMode = Boolean(config?.guest_runs_enabled && !session);
  const isGreeting = greetingOnly.test(question.trim());
  const helpQuestion = question.trim().replace(/^(?:hi|hello|hey)[,!]?\s+/i, "");
  const sendsToGuide = isGreeting || helpQuestions.some((pattern) => pattern.test(helpQuestion));
  const queryRef = useRef<HTMLTextAreaElement>(null);
  const guideExchangeRef = useRef<HTMLElement>(null);
  const navigate = (next: View) => {
    const hash = next === "workspace" ? "" : "#" + next;
    if (window.location.hash !== hash) {
      window.history.pushState(null, "", window.location.pathname + window.location.search + hash);
    }
    setView(next);
    if (next === "recorded-demo") setTab("findings");
    window.scrollTo(0, 0);
  };
  const backToChat = () => {
    navigate("workspace");
    window.requestAnimationFrame(() => queryRef.current?.focus());
  };
  useEffect(() => {
    const syncView = () => setView(currentView());
    window.addEventListener("hashchange", syncView);
    window.addEventListener("popstate", syncView);
    return () => {
      window.removeEventListener("hashchange", syncView);
      window.removeEventListener("popstate", syncView);
    };
  }, []);
  useEffect(() => {
    if (view === "workspace" && guideBusy) {
      guideExchangeRef.current?.scrollIntoView({ block: "nearest" });
    }
  }, [view, guideBusy]);
  const client = useMemo(
    () =>
      config?.supabase_url && config.supabase_publishable_key
        ? createClient(config.supabase_url, config.supabase_publishable_key)
        : null,
    [config],
  );
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("aegis-theme", theme);
  }, [theme]);
  useEffect(() => {
    fetch("/api/config")
      .then((r) => {
        if (!r.ok)
          throw Error(
            "Backend unavailable. Check the deployment configuration, then retry.",
          );
        return r.json();
      })
      .then(setConfig)
      .catch((e) => {
        setError(e.message);
        setConnection("Offline");
      });
  }, []);
  useEffect(() => {
    if (!client) return;
    void client.auth.getSession().then(({ data }) => setSession(data.session));
    const { data } = client.auth.onAuthStateChange((_event, next) =>
      setSession(next),
    );
    return () => data.subscription.unsubscribe();
  }, [client]);
  const headers = useCallback(
    (): Record<string, string> =>
      session ? { Authorization: `Bearer ${session.access_token}` } : {},
    [session],
  );
  const request = useCallback(
    async <T,>(url: string, options: RequestInit = {}): Promise<T> => {
      const response = await fetch(url, {
        ...options,
        headers: {
          ...headers(),
          "Content-Type": "application/json",
          ...options.headers,
        },
      });
      const body = await response.json();
      if (!response.ok)
        throw Error(
          typeof body.detail === "string"
            ? body.detail
            : "Request could not be completed",
        );
      return body as T;
    },
    [headers],
  );
  const refresh = useCallback(async () => {
    setConnection("Connecting");
    try {
      const [data, past] = await Promise.all([
        request<Dataset>("/api/dataset"),
        request<Run[]>("/api/runs"),
      ]);
      setDataset(data);
      setHistory(past);
      setConnection("Connected");
    } catch (e) {
      setError((e as Error).message);
      setConnection("Setup required");
    }
  }, [request]);
  useEffect(() => {
    if (
      config &&
      (config.environment === "development" || session || config.guest_session_active)
    )
      void refresh();
  }, [config, session, refresh]);

  useEffect(() => {
    if (!config || config.environment !== "production" || session || config.guest_session_active) return;
    if (!guestMode) {
      setConnection("Sign-in required");
      return;
    }
    setConnection("Connecting");
    const abort = new AbortController();
    void request<Dataset>("/api/dataset", {
      signal: abort.signal,
    })
      .then((data) => {
        if (!abort.signal.aborted) {
          setDataset(data);
          setConnection("Guest access");
        }
      })
      .catch(() => {
        if (!abort.signal.aborted) setConnection("Dataset unavailable");
      });
    return () => abort.abort();
  }, [config, guestMode, request, session]);

  useEffect(() => {
    if (!runId) return;
    const abort = new AbortController();
    let cursor = 0;
    setEvents([]);
    setError("");
    const watch = async () => {
      let retries = 0;
      while (!abort.signal.aborted && retries < 4) {
        try {
          const detail = await request<Run>(`/api/runs/${runId}`, {
            signal: abort.signal,
          });
          if (abort.signal.aborted) return;
          setRun(detail);
          const response = await fetch(
            `/api/runs/${runId}/events?after=${cursor}`,
            { headers: headers(), signal: abort.signal },
          );
          if (!response.ok || !response.body)
            throw Error("Execution stream unavailable");
          const reader = response.body.getReader();
          const decoder = new TextDecoder();
          let buffer = "";
          while (true) {
            const { value, done } = await reader.read();
            if (abort.signal.aborted) return;
            if (done) break;
            buffer += decoder.decode(value, { stream: true });
            const blocks = buffer.split("\n\n");
            buffer = blocks.pop() || "";
            for (const block of blocks) {
              const line = block
                .split("\n")
                .find((v) => v.startsWith("data: "));
              if (!line) continue;
              const event: Event = JSON.parse(line.slice(6));
              if (event.sequence <= cursor) continue;
              cursor = event.sequence;
              setEvents((previous) =>
                abort.signal.aborted ? previous : [...previous, event],
              );
              if (event.event_type === "run_finished") {
                const final = await request<Run>(`/api/runs/${runId}`, {
                  signal: abort.signal,
                });
                if (abort.signal.aborted) return;
                setRun(final);
                void refresh();
              }
            }
          }
          const final = await request<Run>(`/api/runs/${runId}`, {
            signal: abort.signal,
          });
          if (abort.signal.aborted) return;
          setRun(final);
          if (!active(final.status)) return;
          // A bounded serverless stream closes normally and is reopened with
          // the durable cursor. Only consecutive failures spend retry budget.
          retries = 0;
        } catch (e) {
          if (abort.signal.aborted) return;
          retries++;
          if (retries >= 4) {
            setError(
              "Stream disconnected. Select this analysis from history to reconnect.",
            );
            return;
          }
        }
        await new Promise((resolve) =>
          setTimeout(resolve, 500 * Math.max(1, retries)),
        );
      }
    };
    void watch();
    return () => abort.abort();
  }, [runId, headers, request, refresh, streamEpoch]);

  const askGuide = async (mode: "greeting" | "guide", message = "") => {
    if (!config || guideBusy) return;
    if (config.environment === "production" && !session && !guestMode) {
      setLoginOpen(true);
      return;
    }
    setGuideQuestion(message);
    setGuideBusy(true);
    setGuideError("");
    setGuideReply("");
    try {
      const response = await request<{ reply: string }>("/api/guide", {
        method: "POST",
        body: JSON.stringify({ mode, question: message }),
      });
      setGuideReply(response.reply);
      setQuestion((draft) => draft.trim() === message ? "" : draft);
    } catch (e) {
      setGuideError((e as Error).message);
    } finally {
      setGuideBusy(false);
    }
  };
  const submit = async () => {
    if (sendsToGuide && question.trim()) {
      await askGuide(isGreeting ? "greeting" : "guide", question.trim());
      return;
    }
    if (!config || question.trim().length < 10 || running) return;
    if (config.environment === "production" && !session && !guestMode) {
      setLoginOpen(true);
      return;
    }
    setBusy(true);
    setError("");
    try {
      const created = await request<{ run_id: string; execution_type: string }>(
        "/api/runs",
        { method: "POST", body: JSON.stringify({ question, fault }) },
      );
      setRun({
        run_id: created.run_id,
        question,
        status: "queued",
        execution_type: created.execution_type,
        created_at: new Date().toISOString(),
      });
      setRunId(created.run_id);
      setQuestion((draft) => draft === question ? "" : draft);
      setTab("findings");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const download = async (format: string) => {
    if (!run || runAction) return;
    setRunAction(format);
    try {
      const response = await fetch(
        `/api/${run.is_example ? "examples" : "runs"}/${run.run_id}/report?format=${format}`,
        { headers: headers() },
      );
      if (!response.ok) throw Error("Report is not available yet");
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = `aegis-${run.is_example ? "recorded-" : ""}${run.run_id}.${format}`;
      link.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setRunAction("");
    }
  };
  const updateRun = async (action: "cancel" | "resume") => {
    if (!runId || runAction) return;
    setRunAction(action);
    try {
      await request(`/api/runs/${runId}/${action}`, { method: "POST" });
      if (action === "resume") {
        setRun((previous) => previous?.run_id === runId ? { ...previous, status: "queued" } : previous);
        setStreamEpoch((value) => value + 1);
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setRunAction("");
    }
  };
  const choose = (id: string) => {
    if (runId !== id) setRun(null);
    setRunId(id);
    setStreamEpoch((value) => value + 1);
    navigate("workspace");
    setTab("findings");
  };
  useEffect(() => {
    if (view !== "guide" || !config) return;
    const abort = new AbortController();
    setOnboarding({});
    request<{ reply: string }>("/api/guide", {
      method: "POST",
      body: JSON.stringify({ mode: "guide" }),
      signal: abort.signal,
    }).then(
      (data) => { if (!abort.signal.aborted) setOnboarding({ reply: data.reply }); },
      (e: Error) => { if (!abort.signal.aborted) setOnboarding({ error: e.message }); },
    );
    return () => abort.abort();
  }, [view, config, request, guideRetry]);

  useEffect(() => {
    if (!isDemo || demoId) return;
    const abort = new AbortController();
    setDemoError("");
    request<{ runs: Run[] }>("/api/examples", { signal: abort.signal }).then(
      (data) => {
        if (abort.signal.aborted) return;
        if (data.runs.length) setRecorded(data.runs);
        else setDemoError("No recorded demo is available.");
      },
      (e: Error) => { if (!abort.signal.aborted) setDemoError(e.message); },
    );
    return () => abort.abort();
  }, [isDemo, demoId, request, demoRetry]);

  useEffect(() => {
    if (!isDemo || !demoId) return;
    const abort = new AbortController();
    setDemoError("");
    request<Run>("/api/examples/" + demoId, { signal: abort.signal }).then(
      (data) => { if (!abort.signal.aborted) setDemoRun(data); },
      (e: Error) => { if (!abort.signal.aborted) setDemoError(e.message); },
    );
    return () => abort.abort();
  }, [isDemo, demoId, request, demoRetry]);
  const results = run?.result?.results;
  const running = busy || Boolean(chatRun && active(chatRun.status));
  const latestActivity = events.at(-1);
  const plannedTasks =
    run?.result?.plan.tasks ||
    events.filter((e) => e.event_type === "run_started").at(-1)?.payload.plan
      ?.tasks;
  const taskIds = plannedTasks?.map((t) => t.task_id) || [
    ...new Set(
      events
        .map((e) => e.payload.task_id)
        .filter((id): id is string => Boolean(id)),
    ),
  ];
  const liveProvider = run?.execution_type === "real_provider";
  const acceptedTaskIds = new Set(Object.keys(results || {}));
  const plannerDone =
    Boolean(run?.result) || events.some((e) => e.event_type === "run_started");
  const nodes: Node[] = [
    {
      id: "planner",
      position: { x: 20, y: 90 },
      data: { label: `Planner · ${liveProvider ? "NVIDIA" : "mock"}` },
      className: plannerDone
        ? "graph-accepted"
        : run?.status === "failed"
          ? "graph-failed"
          : "graph-running",
    },
  ];
  const edges: Edge[] = [];
  taskIds.forEach((id, i) => {
    const last = events.filter((e) => e.payload.task_id === id).at(-1);
    const state =
      acceptedTaskIds.has(id) ||
      last?.event_type === "task_succeeded" ||
      last?.event_type === "task_reused"
        ? "accepted"
        : last?.event_type === "task_started"
          ? "running"
          : last?.event_type === "task_failed" || run?.result?.failures[id]
            ? "failed"
            : "pending";
    nodes.push({
      id,
      position: { x: 260, y: 20 + i * 80 },
      data: { label: `${id.charAt(0).toUpperCase() + id.slice(1)} · ${state}` },
      className: `graph-${state}`,
    });
    const dependencies =
      plannedTasks?.find((t) => t.task_id === id)?.dependencies || [];
    for (const source of dependencies.length ? dependencies : ["planner"]) {
      edges.push({
        id: `${source}-${id}`,
        source,
        target: id,
        animated: state === "running",
      });
    }
    edges.push({
      id: `${id}-j`,
      source: id,
      target: liveProvider ? "reporter" : "judge",
    });
  });
  if (liveProvider) {
    const customerTemplate =
      Object.keys(results || {}).length === 1 &&
      Boolean(results?.customers?.risk_leaders?.length);
    const reportDone =
      Boolean(run?.result?.report) ||
      Boolean(run?.result?.review) ||
      events.some(
        (e) =>
          e.event_type === "report_draft_reused" ||
          (e.event_type === "provider_role_completed" &&
            e.payload.role === "reporting"),
      );
    nodes.push({
      id: "reporter",
      position: { x: 500, y: 90 },
      data: {
        label: `Report · ${customerTemplate ? "Evidence template" : "NVIDIA"} · ${reportDone ? "ready" : "pending"}`,
      },
      className: reportDone ? "graph-accepted" : "",
    });
    edges.push({ id: "reporter-judge", source: "reporter", target: "judge" });
  }
  nodes.push({
    id: "judge",
    position: { x: liveProvider ? 740 : 510, y: 90 },
    data: {
      label: `${liveProvider ? "NVIDIA judge + checks" : "Validation"} · ${run?.result ? run.status : "pending"}`,
    },
    className:
      run?.status === "failed"
        ? "graph-failed"
        : run?.result
          ? "graph-accepted"
          : "",
  });

  return (
    <div className={view === "workspace" ? "shell chat-shell" : "shell"}>
      <aside className="sidebar">
        <a
          className="brand"
          href="#"
          onClick={(e) => {
            e.preventDefault();
            navigate("workspace");
          }}
          aria-label="AegisAI workspace"
        >
          <span className="brand-mark">A</span>
          <span>
            Aegis<span className="brand-ai">AI</span>
            <small>DECISION INTELLIGENCE</small>
          </span>
        </a>
        <div className="workspace-tag">
          <span className="live-dot" /> NOVAMART{" "}
          <span className="tiny-badge">SYNTHETIC</span>
        </div>
        <p className="nav-label">WORKSPACE</p>
        <nav aria-label="Main navigation">
          {[
            ["workspace", "◈", "Analysis studio"],
            ["history", "◷", "Run history"],
            ["data", "▦", "Data catalog"],
            ["evaluation", "⌁", "Evaluation"],
          ].map(([key, icon, text]) => (
            <button
              className={view === key ? "nav-item selected" : "nav-item"}
              aria-current={view === key ? "page" : undefined}
              key={key}
              onClick={() => navigate(key as View)}
            >
              <span aria-hidden="true">{icon}</span>
              {text}
              {key === "history" && <small>{history.length}</small>}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="environment">
            <span className="live-dot" />
            {connection === "Connecting" ? <Loading>Connecting</Loading> : connection}
            <small>
              {config?.execution_type === "mock"
                ? "MOCK ORCHESTRATION"
                : "PROVIDER MODE"}
            </small>
          </div>
          <a
            href="https://github.com/marvisrego/Autonomous-Decision-Intelligence-Platform"
            target="_blank"
            rel="noreferrer"
          >
            Project repository ↗
          </a>
          <p>Fictional business. Real computation.</p>
        </div>
      </aside>
      <main className={view === "workspace" ? "chat-main" : undefined}>
        <header className="topbar">
          <div className="breadcrumbs">
            NovaMart <span>/</span>{" "}
            {view === "workspace"
              ? "Analysis studio"
              : view === "data"
                ? "Data catalog"
                : view === "history"
                  ? "Run history"
                  : view === "guide" ? "Getting started" : isDemo ? "Recorded demo" : "Evaluation"}
          </div>
          <div className="top-actions">
            <span className="local-label">
              {config?.environment === "development"
                ? "LOCAL DEVELOPMENT"
                : "DEMO ENVIRONMENT"}
            </span>
            <button
              className="icon-button"
              aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
              onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
            >
              {theme === "dark" ? "☀" : "☾"}
            </button>
            {client && (session || !config?.guest_runs_enabled) && (
              <button
                className="small-button"
                disabled={authBusy}
                onClick={() => {
                  if (!session) {
                    setLoginOpen(true);
                    return;
                  }
                  setAuthBusy(true);
                  void client.auth.signOut().then(({ error }) => {
                    if (error) {
                      setError(error.message);
                      return;
                    }
                    setHistory([]);
                    setRun(null);
                    setRunId(null);
                    setEvents([]);
                    navigate("workspace");
                    setTab("findings");
                  }).catch((e) => setError((e as Error).message)).finally(() => setAuthBusy(false));
                }}
              >
                {session ? (authBusy ? <Loading>Signing out…</Loading> : "Sign out") : "Sign in"}
              </button>
            )}
          </div>
        </header>
        <div className={view === "workspace" ? "content chat-content" : "content"}>
          {error && (
            <div className="error-banner" role="alert">
              <span>{error}</span>
              <button
                onClick={() => {
                  setError("");
                  void refresh();
                }}
              >
                Retry connection
              </button>
            </div>
          )}
          {view === "guide" && (
            <section className="standalone-view">
              <h1>Getting started</h1>
              <p className="muted">Explore NovaMart's synthetic retail data without uploading anything.</p>
              <div className="guide-reply" aria-live="polite">
                {onboarding.reply ? <p>{onboarding.reply}</p> : onboarding.error ? (
                  <>
                    <p role="alert">{onboarding.error}</p>
                    <button className="small-button" onClick={() => setGuideRetry((n) => n + 1)}>Retry guide</button>
                  </>
                ) : <Loading>Preparing your guide…</Loading>}
              </div>
              <button className="primary-button" onClick={backToChat}>Back to chat</button>
            </section>
          )}
          {(view === "workspace" || isDemo) && (
            <>
              <div className={isDemo ? "standalone-view demo-view" : "chat-transcript"}>
                {isDemo ? (
                  <>
                    <button className="small-button" onClick={backToChat}>Back to chat</button>
                    <h1>Recorded demo</h1>
                    <p className="muted">Explore a previous workflow without starting a new run.</p>
                    {recorded.length > 1 && (
                      <select aria-label="Recorded workflow" value={demoId} onChange={(e) => {
                        setSelectedDemo(e.target.value);
                        setTab("findings");
                      }}>
                        {recorded.map((item) => <option key={item.run_id} value={item.run_id}>{item.title || item.question}</option>)}
                      </select>
                    )}
                    {demoError ? (
                      <div className="error-banner" role="alert">
                        {demoError}
                        <button onClick={() => setDemoRetry((n) => n + 1)}>Retry demo</button>
                      </div>
                    ) : !run && <div className="empty"><Loading>Opening recorded demo…</Loading></div>}
                  </>
                ) : (
                  <>
                    <div className="workspace-tools">
                      <button className="small-button" onClick={() => navigate("guide")}>Help me get started</button>
                      <button className="small-button" onClick={() => navigate("recorded-demo")}>Watch recorded demo</button>
                    </div>
                    {!chatRun && !runId && !guideQuestion && (
                      <section className="chat-welcome">
                        <h1>What would you like to explore?</h1>
                        <p className="muted">Ask about NovaMart's synthetic retail data, or get help finding your first question.</p>
                      </section>
                    )}
                    {runId && !run && !error && <div className="empty"><Loading>Loading analysis…</Loading></div>}
                  </>
                )}
                {run && (
                <section className="analysis" aria-live="polite">
                  <div className="section-heading">
                    <div>
                      <span className="eyebrow">
                        EXECUTION / {run.run_id.slice(0, 8)}
                      </span>
                      <h2>{run.question}</h2>
                    </div>
                    <div className="analysis-actions">
                      <span className={`status ${run.status}`}>
                        {run.status}
                      </span>
                      {!run.is_example && !guestMode && (run.status === "interrupted" ||
                        (run.status === "failed" &&
                          !run.result?.review &&
                          run.result?.failures.workflow &&
                          !run.result.failures.workflow.includes("LIMIT"))) && (
                        <button
                          className="small-button"
                          disabled={Boolean(runAction)}
                          onClick={() => void updateRun("resume")}
                        >
                          {runAction === "resume" ? <Loading>Resuming…</Loading> : "Resume checkpoint"}
                        </button>
                      )}
                      {active(run.status) ? (
                        <button
                          className="small-button"
                          disabled={Boolean(runAction)}
                          onClick={() => void updateRun("cancel")}
                        >
                          {runAction === "cancel" ? <Loading>Cancelling…</Loading> : "Cancel"}
                        </button>
                      ) : (
                        ["html", "csv", "json"].map((f) => (
                          <button
                            className="small-button"
                            key={f}
                            disabled={Boolean(runAction)}
                            onClick={() => void download(f)}
                          >
                            {runAction === f ? <Loading>Downloading…</Loading> : `↓ ${f.toUpperCase()}`}
                          </button>
                        ))
                      )}
                    </div>
                  </div>
                  <div
                    className={`execution-notice ${run.is_example ? "recorded-notice" : ""}`}
                  >
                    <span className="live-dot" />
                    <strong className="execution-label">
                      {run.is_example
                        ? "RECORDED EXAMPLE"
                        : `${run.execution_type.toUpperCase()} ORCHESTRATION`}
                    </strong>{" "}
                    <span>
                      {run.is_example
                        ? "Actual prior NVIDIA execution on synthetic data. Viewing this example starts no new model runs."
                        : liveProvider
                          ? "Live NVIDIA roles, validated PostgreSQL analysis and hybrid knowledge retrieval."
                          : "Actual PostgreSQL queries and numerical computation. No live LLM calls."}
                      {(run.is_example
                        ? run.result?.database_profile
                        : config?.database_profile) === "cloud"
                        ? " Sources: Supabase + Qdrant."
                        : " Sources: local PostgreSQL."}
                    </span>
                  </div>
                  {active(run.status) && (
                    <div className="current-activity">
                      <Loading>{latestActivity ? "Analysis in progress" : "Waiting for execution…"}</Loading>
                      {latestActivity && (
                        <span>
                          {latestActivity.event_type.replaceAll("_", " ")}
                          {latestActivity.payload.task_id ? " · " + latestActivity.payload.task_id : ""}
                          {typeof latestActivity.payload.role === "string" ? " · " + latestActivity.payload.role : ""}
                        </span>
                      )}
                    </div>
                  )}
                  <div className="tabs" role="tablist">
                    {[
                      ["findings", "Findings"],
                      ["graph", "Execution graph"],
                      ["evidence", "SQL & evidence"],
                      ["events", "Event log"],
                    ].map(([key, name]) => (
                      <button
                        role="tab"
                        aria-selected={tab === key}
                        key={key}
                        className={tab === key ? "active" : ""}
                        onClick={() => setTab(key)}
                      >
                        {name}
                        {key === "events" && <small>{events.length}</small>}
                      </button>
                    ))}
                  </div>
                  {tab === "graph" && (
                    <div className="graph">
                      <Suspense
                        fallback={<Loading>Loading graph…</Loading>}
                      >
                        <ExecutionGraph nodes={nodes} edges={edges} />
                      </Suspense>
                    </div>
                  )}
                  {tab === "events" && (
                    <div className="event-log">
                      {events.length ? (
                        events.map((e) => (
                          <div key={e.sequence}>
                            <span className="event-seq">
                              {String(e.sequence).padStart(2, "0")}
                            </span>
                            <time>
                              {new Date(e.emitted_at).toLocaleTimeString()}
                            </time>
                            <strong>{e.event_type.replaceAll("_", " ")}</strong>
                            <span>
                              {e.payload.task_id || ""}
                              {e.payload.attempt
                                ? ` / attempt ${e.payload.attempt}`
                                : ""}
                              {e.payload.code ? ` / ${e.payload.code}` : ""}
                            </span>
                          </div>
                        ))
                      ) : (
                        <p className="muted">
                          {active(run.status) ? <Loading>Waiting for execution events…</Loading> : "No events were recorded."}
                        </p>
                      )}
                    </div>
                  )}
                  {tab === "evidence" && (
                    <div className="evidence">
                      {results?.revenue?.lineage.map((l, i) => (
                        <details key={i} open={i === 0}>
                          <summary>
                            Revenue source query {i + 1} · {l.row_count} result
                            rows
                          </summary>
                          <pre>{l.query}</pre>
                        </details>
                      ))}
                      <details>
                        <summary>
                          Complete accepted evidence and methodology
                        </summary>
                        <pre>
                          {JSON.stringify(
                            run.result || { status: run.status },
                            null,
                            2,
                          )}
                        </pre>
                      </details>
                    </div>
                  )}
                  {tab === "findings" && (
                    <>
                      {run.result?.report && (
                        <div className="result-panel findings">
                          <div className="chart-heading">
                            <h3>Validated analyst briefing</h3>
                            <span>
                              NVIDIA · {run.result.judge?.decision || "PENDING"}
                            </span>
                          </div>
                          {run.result.report.claims.map((claim, i) => (
                            <p key={i}>
                              <span>{String(i + 1).padStart(2, "0")}</span>
                              {claim.text} <small>{claim.task_id}</small>
                            </p>
                          ))}
                          <p className="method-note">
                            {run.result.report.limitations.join(" ")}
                          </p>
                        </div>
                      )}
                      {run.result?.judge?.decision === "EVIDENCE_ONLY" && (
                        <div className="execution-notice" role="status">
                          <strong>Verified tool results.</strong>{" "}
                          {run.error_code === "PROVIDER_DEADLINE_EXCEEDED"
                            ? "The model timed out before the briefing could be validated."
                            : "The automated briefing did not pass validation."}{" "}
                          You can still inspect and download the checked
                          evidence below. No unreviewed briefing was published.
                        </div>
                      )}
                      {!run.result && (
                        <div className="pending">
                          {active(run.status) && <span className="spinner" aria-hidden="true" />}
                          <h3>
                            {active(run.status)
                              ? "Following the evidence…"
                              : "This analysis did not produce a report."}
                          </h3>
                          <p>
                            {active(run.status)
                              ? "Open the execution graph or event log to inspect actual progress."
                              : run.error_code === "CLARIFICATION_REQUIRED"
                                ? guestMode
                                  ? "Ask about revenue, customer inactivity, or an internal metric or policy definition."
                                  : "Ask for revenue diagnostics, a 30/60/90-day forecast, customer inactivity, or an internal metric or policy definition."
                                : run.error_code === "GUEST_FORECAST_UNAVAILABLE"
                                  ? "Guest runs don’t fit forecasts. Open the recorded forecast, or ask a question without a forecast."
                                : run.error_code ||
                                  "No accepted outputs are available."}
                          </p>
                        </div>
                      )}
                      {results?.revenue && (
                        <RevenuePanel data={results.revenue} />
                      )}
                      {results?.forecast && (
                        <ForecastPanel data={results.forecast} />
                      )}
                      {results?.customers && (
                        <CustomerPanel data={results.customers} />
                      )}
                      {results?.research && (
                        <ResearchPanel data={results.research} />
                      )}
                      {run.result && (
                        <div className="limitations">
                          <h3>Scope & limitations</h3>
                          {[
                            ...(run.result.limitations ?? []),
                            ...Object.entries(run.result.failures).map(
                              ([k, v]) => `${k}: ${v}`,
                            ),
                          ].map((l, i) => (
                            <p key={i}>{l}</p>
                          ))}
                        </div>
                      )}
                    </>
                  )}
                </section>
              )}
                {!isDemo && guideQuestion && (
                  <section ref={guideExchangeRef} className="chat-exchange" aria-label="Guide conversation">
                    <p className="chat-question">{guideQuestion}</p>
                    <div className="guide-reply" aria-live="polite">
                      <strong>AegisAI</strong>
                      {guideBusy ? <p><Loading>Preparing a reply…</Loading></p> : <p>{guideError || guideReply}</p>}
                    </div>
                  </section>
                )}
              </div>
              {!isDemo && (
              <section
                className="composer"
                aria-label="Ask a business question"
              >
                <div className="composer-label">
                  <span>◈</span> WHAT WOULD YOU LIKE TO UNDERSTAND?
                </div>
                <textarea
                  ref={queryRef}
                  aria-label="Business question"
                  placeholder="Ask about the data or run an analysis…"
                  value={question}
                  maxLength={2000}
                  onChange={(e) => setQuestion(e.target.value)}
                  onKeyDown={(e) => {
                    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
                      e.preventDefault();
                      void submit();
                    }
                  }}
                />
                <div className="composer-footer">
                  <span className="context-chip">
                    ▦ NovaMart retail ·{" "}
                    {dataset
                      ? `${money(dataset.row_counts.orders)} orders`
                      : connection === "Connecting" ? <Loading>Loading data…</Loading> : "Data not connected"}
                  </span>
                  <div className="run-controls">
                    {config?.fault_injection_enabled && !guestMode && !sendsToGuide && (
                      <select
                        aria-label="Controlled fault"
                        value={fault}
                        onChange={(e) => setFault(e.target.value)}
                      >
                        <option value="none">No injected fault</option>
                        <option value="analytics_once">
                          Analytics timeout once
                        </option>
                        <option value="analytics_permanent">
                          Analytics permanent failure
                        </option>
                        <option value="optional_research">
                          Optional knowledge failure
                        </option>
                      </select>
                    )}
                    <span className="shortcut">Ctrl ↵</span>
                    <button
                      className="primary-button"
                      disabled={!config || (sendsToGuide ? !question.trim() || guideBusy : question.trim().length < 10 || running)}
                      onClick={() => void submit()}
                    >
                      {sendsToGuide ? (guideBusy ? <Loading>Sending…</Loading> : "Send to guide") : running ? <Loading>Analysis running…</Loading> : "Run analysis"}{" "}
                      <span>↗</span>
                    </button>
                  </div>
                </div>
                {guestMode && (
                  <p className="guest-note">
                    No sign-in required. Live forecasts aren’t available to guests;
                    see a forecast in the recorded demo.
                  </p>
                )}
              </section>
              )}
            </>
          )}
          {view === "history" && (
            <section>
              <div className="eyebrow">EXECUTION ARCHIVE</div>
              <h1>Your analyses</h1>
              <p className="muted">
                Durable run records from the connected database.
              </p>
              <div className="history-list">
                {connection === "Connecting" && !history.length ? (
                  <div className="empty"><Loading>Loading run history…</Loading></div>
                ) : history.length ? (
                  history.map((r) => (
                    <button
                      key={r.run_id}
                      data-run-id={r.run_id}
                      onClick={() => choose(r.run_id)}
                    >
                      <span className={`status ${r.status}`}>{r.status}</span>
                      <strong>{r.question}</strong>
                      <small>
                        {new Date(r.created_at).toLocaleString()} ·{" "}
                        {r.execution_type}
                      </small>
                      <span>↗</span>
                    </button>
                  ))
                ) : (
                  <div className="empty">
                    No analyses yet. Start with a question in the analysis
                    studio.
                  </div>
                )}
              </div>
            </section>
          )}
          {view === "data" && (
            <section>
              <div className="eyebrow">SOURCE OF TRUTH</div>
              <h1>NovaMart data catalog</h1>
              <p className="muted">
                Synthetic retail operations across the UAE, Saudi Arabia and UK.
              </p>
              <div className="catalog-meta">
                <span className="tiny-badge">
                  {dataset?.profile.toUpperCase() || (connection === "Connecting" ? <Loading>Loading data…</Loading> : "NOT CONNECTED")}
                </span>
                <span>History through {dataset?.end_date || "—"}</span>
                <code>{dataset?.dataset_version}</code>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Business relation</th>
                      <th>Records</th>
                      <th>Source</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(dataset?.row_counts || {}).map(
                      ([name, count]) => (
                        <tr key={name}>
                          <td>
                            <code>{name}</code>
                          </td>
                          <td>{money(count)}</td>
                          <td>
                            <span className="source-label">
                              PostgreSQL · synthetic
                            </span>
                          </td>
                        </tr>
                      ),
                    )}
                  </tbody>
                </table>
              </div>
            </section>
          )}
          {view === "evaluation" && (
            <section>
              <div className="eyebrow">MEASURE, THEN CLAIM</div>
              <h1>Evaluation</h1>
              <div className="empty evaluation-empty">
                <span className="evaluation-symbol">⌁</span>
                <h2>No architecture benchmark has been published yet.</h2>
                <p>
                  Individual completed analyses show actual held-out model
                  metrics. Five-architecture comparison results will appear
                  after reproducible benchmark execution.
                </p>
                <button
                  className="small-button"
                  onClick={() => navigate("history")}
                >
                  Inspect completed analyses ↗
                </button>
              </div>
            </section>
          )}
          {view !== "workspace" && <footer>
            <span>AEGISAI / NOVAMART</span>
            <span>
              Synthetic data · Transparent methods · Validated evidence
            </span>
            <span>DEV 0.1</span>
          </footer>}
        </div>
      </main>
      {loginOpen && (
        <div className="modal-backdrop">
          <form
            className="login-dialog"
            onSubmit={(e) => {
              e.preventDefault();
              if (!client || authBusy) return;
              setAuthBusy(true);
              void client.auth
                .signInWithPassword({ email, password })
                .then(({ error }) => {
                  if (error) setError(error.message);
                  else {
                    setLoginOpen(false);
                    setPassword("");
                  }
                }).catch((e) => setError((e as Error).message)).finally(() => setAuthBusy(false));
            }}
          >
            <h2>Sign in to AegisAI</h2>
            <p>Use your approved demonstration account.</p>
            <label>
              Email
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                autoComplete="email"
              />
            </label>
            <label>
              Password
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                autoComplete="current-password"
              />
            </label>
            <div>
              <button
                className="small-button"
                type="button"
                disabled={authBusy}
                onClick={() => {
                  setLoginOpen(false);
                  setPassword("");
                }}
              >
                Cancel
              </button>
              <button className="primary-button" type="submit" disabled={authBusy}>
                {authBusy ? <Loading>Signing in…</Loading> : "Sign in ↗"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}

function ResearchPanel({ data }: { data: Research }) {
  return (
    <section className="result-panel evidence" aria-label="Retrieved knowledge">
      <div className="chart-heading">
        <h3>Knowledge & source citations</h3>
        <span>DENSE + BM25 · RRF · RERANKED</span>
      </div>
      <p className="method-note">
        Source text is resolved from canonical Supabase documents and checked
        against its stored checksum.
      </p>
      {data.citations.map((citation) => (
        <details key={citation.chunk_id}>
          <summary>
            {citation.title} · version {citation.version}
          </summary>
          <p>{citation.text}</p>
          <p className="method-note">
            Chunk: {citation.chunk_id} · Reranking score:{" "}
            {citation.rerank_score.toFixed(3)}
          </p>
        </details>
      ))}
      <p className="method-note">{data.limitations.join(" ")}</p>
    </section>
  );
}

function RevenuePanel({ data }: { data: Revenue }) {
  return (
    <div className="result-panel">
      <div className="metric-grid">
        <div>
          <small>NET MERCHANDISE SALES / LAST 90 DAYS</small>
          <strong>
            <span>AED</span> {money(data.current)}
          </strong>
        </div>
        <div>
          <small>PREVIOUS 90 DAYS</small>
          <strong>
            <span>AED</span> {money(data.previous)}
          </strong>
        </div>
        <div>
          <small>PERIOD CHANGE</small>
          <strong className={data.delta < 0 ? "negative" : "positive"}>
            {data.change_pct?.toFixed(1) ?? "—"}
            <span>%</span>
          </strong>
        </div>
      </div>
      <div className="chart-heading">
        <h3>Revenue over time</h3>
        <span>MONTHLY / AED / SYNTHETIC</span>
      </div>
      <div className="chart">
        <Suspense fallback={<Loading>Loading chart…</Loading>}>
          <RevenueChart data={data.monthly} />
        </Suspense>
      </div>
      <div className="findings">
        <h3>Where the change occurred</h3>
        {data.findings.map((f, i) => (
          <p key={f}>
            <span>0{i + 1}</span>
            {f}
          </p>
        ))}
      </div>
      <details>
        <summary>Country and category contributions</summary>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Country</th>
                <th>Category</th>
                <th>Current AED</th>
                <th>Previous AED</th>
                <th>Change AED</th>
              </tr>
            </thead>
            <tbody>
              {data.contributions.map((r) => (
                <tr key={r.country + r.category}>
                  <td>{r.country}</td>
                  <td>{r.category}</td>
                  <td>{money(r.current)}</td>
                  <td>{money(r.previous)}</td>
                  <td className={r.delta < 0 ? "negative" : "positive"}>
                    {money(r.delta)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
      <p className="method-note">{data.limitations.join(" ")}</p>
    </div>
  );
}
function ForecastPanel({ data }: { data: Forecast }) {
  return (
    <div className="result-panel">
      <div className="chart-heading">
        <h3>{data.horizon}-day revenue outlook</h3>
        <span>
          SELECTED: {data.selected_model.replaceAll("_", " ").toUpperCase()}
        </span>
      </div>
      <p className="method-note">
        Selected using three earlier validation folds. Test metrics use a
        separate held-out period.
      </p>
      <div className="chart">
        <Suspense fallback={<Loading>Loading chart…</Loading>}>
          <ForecastChart data={data.forecast} />
        </Suspense>
      </div>
      <div className="compact-metrics">
        {Object.entries(data.test_metrics).map(([k, v]) => (
          <div key={k}>
            <small>{k.toUpperCase()}</small>
            <strong>{v === null ? "Unavailable" : v.toFixed(3)}</strong>
          </div>
        ))}
      </div>
      <p className="method-note">{data.limitations.join(" ")}</p>
    </div>
  );
}
function CustomerPanel({ data }: { data: Customers }) {
  return (
    <div className="result-panel">
      <div className="chart-heading">
        <h3>Customer inactivity & retention</h3>
        <span>{data.eligible_customers} ELIGIBLE CUSTOMERS</span>
      </div>
      <p className="method-note">
        Selected model: {data.selected_model.replaceAll("_", " ")}. Scoring uses
        historical observations only.
      </p>
      <div className="compact-metrics">
        {Object.entries(data.test_metrics).map(([k, v]) => (
          <div key={k}>
            <small>{k.replaceAll("_", " ").toUpperCase()}</small>
            <strong>
              {v === null ? "Unavailable" : Number.isInteger(v) ? v : v.toFixed(3)}
            </strong>
          </div>
        ))}
      </div>
      {Boolean(data.risk_leaders?.length) && (
        <p className="method-note">
          Highest predicted risk:{" "}
          {data.risk_leaders
            ?.map(
              (row) =>
                `${row.country_code} ${row.customer_id.slice(0, 8)} (${(row.inactivity_probability * 100).toFixed(1)}%)`,
            )
            .join(", ")}
        </p>
      )}
      <p className="method-note">
        The table is ranked by retention priority (risk × past purchase value).
      </p>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Synthetic customer</th>
              <th>Country</th>
              <th>Recency</th>
              <th>Orders</th>
              <th>Past AED value</th>
              <th>90-day inactivity risk</th>
            </tr>
          </thead>
          <tbody>
            {data.top_customers.map((c) => (
              <tr key={c.customer_id}>
                <td>
                  <code>{c.customer_id.slice(0, 8)}</code>
                </td>
                <td>{c.country_code}</td>
                <td>{c.recency.toFixed(0)} days</td>
                <td>{c.frequency}</td>
                <td>{money(c.monetary)}</td>
                <td>{(c.inactivity_probability * 100).toFixed(1)}%</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="method-note">{data.limitations.join(" ")}</p>
    </div>
  );
}
