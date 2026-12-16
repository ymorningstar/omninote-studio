import { useEffect, useState, type FormEvent } from "react";
import type { Answer, Exam, Mindmap, Podcast, SlideDeck, Source, Studio, TableMeta } from "./types";

const COPY = {
  en: {
    tagline: "Ask your sources. See the SQL. Keep the citation.",
    pin: "Studio PIN",
    enter: "Unlock studio",
    sources: "Sources",
    load: "Load demo sources",
    upload: "Upload PDF / CSV / XLSX / text",
    ask: "Ask a question",
    askHint: "Numeric questions run real SQL in DuckDB. Everything else is quoted from the index.",
    studio: "Studio",
    podcast: "Podcast",
    exam: "Exam lab",
    mindmap: "Mind map",
    slides: "Slides",
    generate: "Generate draft",
    sql: "Executed SQL",
    citations: "Grounded in",
    empty: "No sources yet. Load the demo or upload a file.",
    placeholder: "total revenue by region",
    rtl: "العربية",
    logout: "Lock",
    vault: "BYOK vault",
    provider: "65 providers",
  },
  ar: {
    tagline: "اسأل مصادرك. شاهد الاستعلام. احتفظ بالاقتباس.",
    pin: "رمز الاستوديو",
    enter: "افتح الاستوديو",
    sources: "المصادر",
    load: "حمّل المصادر التجريبية",
    upload: "ارفع PDF أو CSV أو XLSX أو نصًا",
    ask: "اسأل سؤالًا",
    askHint: "الأسئلة الرقمية تنفّذ SQL حقيقيًا في DuckDB. وما عداها يُقتبس من الفهرس.",
    studio: "الاستوديو",
    podcast: "بودكاست",
    exam: "مختبر الاختبار",
    mindmap: "خريطة ذهنية",
    slides: "شرائح",
    generate: "أنشئ مسودة",
    sql: "الاستعلام المنفّذ",
    citations: "مستند إلى",
    empty: "لا توجد مصادر بعد. حمّل التجربة أو ارفع ملفًا.",
    placeholder: "إجمالي الإيرادات حسب المنطقة",
    rtl: "English",
    logout: "إغلاق",
    vault: "خزانة المفاتيح",
    provider: "٦٥ مزودًا",
  },
};

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { "content-type": "application/json", ...(init?.headers ?? {}) },
  });
  const data = (await response.json()) as T & { detail?: string };
  if (!response.ok) throw new Error(data.detail ?? `HTTP ${response.status}`);
  return data;
}

function SqlView({ answer }: { answer: Extract<Answer, { kind: "sql" }> }) {
  const valueColumn = answer.columns[answer.columns.length - 1] ?? "";
  const values = answer.rows.map((row) => Number(row[row.length - 1] ?? 0));
  const max = Math.max(...values, 1);
  const chart = answer.rows.length > 1 && answer.group;
  return (
    <div className="sql-view">
      <div className="sql-head">
        <span className="pill">DuckDB · real SQL</span>
        <span>{answer.explanation}</span>
      </div>
      <pre>{answer.sql}</pre>
      <div className={chart ? "sql-content with-chart" : "sql-content"}>
        <table>
          <thead><tr>{answer.columns.map((column) => <th key={column}>{column}</th>)}</tr></thead>
          <tbody>
            {answer.rows.map((row, index) => (
              <tr key={index}>{row.map((cell, cellIndex) => <td key={cellIndex}>{String(cell)}</td>)}</tr>
            ))}
          </tbody>
        </table>
        {chart && (
          <div className="bars">
            {answer.rows.map((row, index) => (
              <div className="bar-row" key={index}>
                <span>{String(row[0])}</span>
                <div className="bar-track"><i style={{ width: `${Math.max(3, (values[index]! / max) * 100)}%` }} /></div>
                <em>{Number(row[row.length - 1]).toLocaleString()}</em>
              </div>
            ))}
            <small>{valueColumn} · computed by DuckDB, not a language model</small>
          </div>
        )}
      </div>
    </div>
  );
}

function StudioView({ studio }: { studio: Studio }) {
  if (studio.kind === "podcast") {
    const podcast = studio as Podcast;
    return (
      <div className="artifact">
        <div className="artifact-head"><span className="pill">2 speakers · {podcast.note}</span></div>
        {podcast.lines.map((line, index) => (
          <div className="dialogue" key={index}>
            <strong>{line.speaker}</strong>
            <p>{line.text}</p>
            {line.citation && <cite>{line.citation}</cite>}
          </div>
        ))}
      </div>
    );
  }
  if (studio.kind === "exam") {
    const exam = studio as Exam;
    return (
      <div className="artifact">
        {exam.questions.map((question, index) => (
          <article className="exam-card" key={index}>
            <span className="pill">Q{index + 1} · {question.type}</span>
            <h3>{question.question}</h3>
            {question.options && <ul>{question.options.map((option) => <li key={option}>{option}</li>)}</ul>}
            <details><summary>Answer &amp; rubric</summary><p><strong>{question.answer}</strong></p><p>{question.rubric}</p></details>
            <cite>{question.citation}</cite>
          </article>
        ))}
      </div>
    );
  }
  if (studio.kind === "mindmap") {
    const map = studio as Mindmap;
    const sources = map.nodes.filter((node) => node.kind === "source");
    return (
      <div className="mindmap">
        <div className="mind-root">{map.nodes[0]?.label}</div>
        <div className="mind-branches">
          {sources.map((source) => (
            <div className="mind-branch" key={source.id}>
              <strong>{source.label}</strong>
              {map.edges.filter((edge) => edge.from === source.id).map((edge) => {
                const leaf = map.nodes.find((node) => node.id === edge.to);
                return <span key={edge.to}>{leaf?.label}</span>;
              })}
            </div>
          ))}
        </div>
      </div>
    );
  }
  const deck = studio as SlideDeck;
  return (
    <div className="artifact slides-preview">
      {deck.slides.map((slide, index) => (
        <article className="slide" key={index}>
          <small>{String(index + 1).padStart(2, "0")}</small>
          <h3>{slide.title}</h3>
          <p>{slide.bullets[0]}</p>
          <cite>{slide.citation}</cite>
        </article>
      ))}
    </div>
  );
}

function App() {
  const [lang, setLang] = useState<"en" | "ar">("en");
  const [authed, setAuthed] = useState<boolean | null>(null);
  const [pin, setPin] = useState("");
  const [sources, setSources] = useState<Source[]>([]);
  const [tables, setTables] = useState<TableMeta[]>([]);
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [studio, setStudio] = useState<Studio | null>(null);
  const [kind, setKind] = useState("podcast");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [providersOpen, setProvidersOpen] = useState(false);
  const [providers, setProviders] = useState<Array<{id:string;name:string;category:string;configured:boolean}>>([]);
  const [providerId, setProviderId] = useState("openai");
  const [apiKey, setApiKey] = useState("");
  const [models, setModels] = useState<string[]>([]);
  const [providerNote, setProviderNote] = useState("");
  const copy = COPY[lang];

  useEffect(() => {
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    document.documentElement.lang = lang;
  }, [lang]);

  useEffect(() => {
    api<{ authenticated: boolean }>("/api/auth/session")
      .then((data) => setAuthed(data.authenticated))
      .catch(() => setAuthed(false));
  }, []);

  async function refreshSources() {
    const data = await api<{ sources: Source[]; tables: TableMeta[] }>("/api/sources");
    setSources(data.sources);
    setTables(data.tables);
  }

  useEffect(() => {
    if (authed) void refreshSources().catch((cause: Error) => setError(cause.message));
  }, [authed]);

  async function login(event: FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      await api("/api/auth/login", { method: "POST", body: JSON.stringify({ pin }) });
      setAuthed(true);
    } catch (cause) {
      setError((cause as Error).message);
    }
  }

  async function loadDemo() {
    setBusy(true);
    setError(null);
    try {
      await api("/api/demo/load", { method: "POST", body: "{}" });
      await refreshSources();
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function upload(file: File | undefined) {
    if (!file) return;
    const body = new FormData();
    body.append("file", file);
    const response = await fetch("/api/sources/upload", { method: "POST", body });
    if (!response.ok) {
      const data = (await response.json()) as { detail?: string };
      setError(data.detail ?? "upload failed");
      return;
    }
    await refreshSources();
  }

  async function ask(value?: string) {
    const query = (value ?? question).trim();
    if (!query) return;
    setQuestion(query);
    setBusy(true);
    setError(null);
    setAnswer(null);
    try {
      setAnswer(await api<Answer>("/api/ask", { method: "POST", body: JSON.stringify({ question: query }) }));
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function openProviders() { setProvidersOpen(true); setProviderNote(""); try { const data=await api<{providers:Array<{id:string;name:string;category:string;configured:boolean}>}>("/api/providers"); setProviders(data.providers); } catch(cause){setProviderNote((cause as Error).message)} }
  async function saveKey() { if(!apiKey.trim()){setProviderNote("Paste a provider API key first.");return} try{ await api(`/api/providers/${providerId}/key`,{method:"POST",body:JSON.stringify({api_key:apiKey.trim()})}); setApiKey(""); setProviderNote("Key encrypted in the local AES-GCM vault."); await openProviders(); }catch(cause){setProviderNote((cause as Error).message)} }
  async function discoverModels() { setProviderNote("Querying the provider…"); try{ const data=await api<{models:string[];source:string;error?:string}>(`/api/providers/${providerId}/discover`); setModels(data.models); setProviderNote(`Source: ${data.source}${data.error?` · ${data.error}`:""}. Manual model entry is always allowed.`); }catch(cause){setProviderNote((cause as Error).message)} }
  async function generate() {
    setBusy(true);
    setError(null);
    try {
      setStudio(await api<Studio>("/api/studio", {
        method: "POST",
        body: JSON.stringify({ kind, source_ids: null, persona: "curious", depth: "engineer" }),
      }));
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (authed === null) return <div className="loading">Loading studio…</div>;

  if (!authed) {
    return (
      <div className="login">
        <div className="login-card">
          <div className="wordmark"><span>ON</span> Omni<em>Note</em></div>
          <p className="eyebrow">Local · LAN · source-grounded</p>
          <h1>{copy.tagline}</h1>
          <form onSubmit={login}>
            <label>{copy.pin}<input type="password" value={pin} onChange={(event) => setPin(event.target.value)} autoFocus /></label>
            <button className="primary" type="submit">{copy.enter}</button>
          </form>
          {error && <p className="error">{error}</p>}
          <p className="fineprint">PIN and vault passphrase are configured on the server. Keys stay encrypted.</p>
        </div>
      </div>
    );
  }

  return (
    <div className="app">
      <header className="topbar">
        <div className="wordmark"><span>ON</span> Omni<em>Note</em> <small>Studio</small></div>
        <div className="top-actions">
          <span className="vault-chip">{copy.vault} · {copy.provider}</span>
          <button className="ghost" onClick={() => void openProviders()}>Providers</button>
          <button className="ghost" onClick={() => setLang(lang === "en" ? "ar" : "en")}>{copy.rtl}</button>
          <button className="ghost" onClick={() => void api("/api/auth/logout", { method: "POST", body: "{}" }).then(() => setAuthed(false))}>{copy.logout}</button>
        </div>
      </header>

      {error && <div className="error-banner">{error}</div>}

      <div className="shell">
        <aside className="sidebar">
          <div className="sidebar-head"><h2>{copy.sources}</h2><span>{sources.length}</span></div>
          <div className="source-list">
            {sources.map((source) => (
              <div className="source" key={source.id}>
                <span className={`source-kind ${source.kind}`}>{source.kind}</span>
                <strong>{source.title}</strong>
                <small>{source.chunks} chunks</small>
              </div>
            ))}
            {sources.length === 0 && <p className="muted">{copy.empty}</p>}
          </div>
          {tables.length > 0 && (
            <div className="tables">
              <span className="eyebrow">DuckDB</span>
              {tables.map((table) => <small key={table.name}>{table.name} · {table.rows} rows</small>)}
            </div>
          )}
          <button className="secondary" onClick={() => void loadDemo()} disabled={busy}>{copy.load}</button>
          <label className="upload">
            {copy.upload}
            <input type="file" accept=".pdf,.csv,.xlsx,.txt,.md,.html,.docx" hidden onChange={(event) => void upload(event.target.files?.[0])} />
          </label>
        </aside>

        <main className="main">
          <section className="ask-panel">
            <p className="eyebrow">Grounded Q&amp;A</p>
            <h1>{copy.ask}</h1>
            <p className="lede">{copy.askHint}</p>
            <div className="ask-row">
              <input
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                onKeyDown={(event) => { if (event.key === "Enter") void ask(); }}
                placeholder={copy.placeholder}
              />
              <button className="primary" onClick={() => void ask()} disabled={busy}>{busy ? "…" : "Ask"}</button>
            </div>
            <div className="chips">
              <button onClick={() => void ask("total revenue by region")}>total revenue by region</button>
              <button onClick={() => void ask("average revenue by region")}>average revenue by region</button>
              <button onClick={() => void ask("How many boardings at the bakery stop in March 2026?")}>semantic passage search</button>
            </div>
            {answer?.kind === "sql" && <SqlView answer={answer} />}
            {answer?.kind === "answer" && (
              <div className="rag-answer">
                <p>{answer.answer}</p>
                <div className="cite-row">{answer.citations.map((citation) => <span key={citation}>{citation}</span>)}</div>
                <div className="hits">
                  {answer.hits.map((hit) => (
                    <article key={hit.chunk_id}>
                      <header><strong>{hit.title}</strong><em>{hit.citation}</em></header>
                      <p>{hit.text.slice(0, 320)}</p>
                      <small>lexical {hit.lexical.toFixed(2)} · semantic {hit.semantic.toFixed(2)}</small>
                    </article>
                  ))}
                </div>
              </div>
            )}
          </section>

          <section className="studio-panel">
            <div className="studio-head">
              <div><p className="eyebrow">{copy.studio}</p><h2>Grounded artifacts, not vibes.</h2></div>
              <div className="studio-tabs">
                {(["podcast", "exam", "mindmap", "slides"] as const).map((item) => (
                  <button key={item} className={kind === item ? "active" : ""} onClick={() => { setKind(item); setStudio(null); }}>
                    {copy[item]}
                  </button>
                ))}
              </div>
            </div>
            <button className="secondary generate" onClick={() => void generate()} disabled={busy || sources.length === 0}>
              {busy ? "Working…" : `${copy.generate} · ${kind}`}
            </button>
            {studio && <StudioView studio={studio} />}
            {!studio && <p className="muted artifact-hint">Every artifact quotes its source span. The podcast is an extractive draft; no voice model is called without a provider key.</p>}
          </section>
        </main>
      </div>
      {providersOpen && (
        <div className="provider-backdrop" onClick={() => setProvidersOpen(false)}>
          <div className="provider-modal" onClick={(event) => event.stopPropagation()}>
            <div className="provider-head"><div><p className="eyebrow">BYOK · 65 providers</p><h2>Provider vault</h2></div><button className="close" onClick={() => setProvidersOpen(false)}>×</button></div>
            <p className="muted">Keys are encrypted with AES-256-GCM under the local vault passphrase. They never enter SQLite, logs, or responses.</p>
            <label className="provider-label">Provider<select value={providerId} onChange={(e) => { setProviderId(e.target.value); setModels([]); }}>{providers.map((provider) => <option key={provider.id} value={provider.id}>{provider.name}{provider.configured ? " ✓" : ""} · {provider.category}</option>)}</select></label>
            <div className="provider-key"><input type="password" value={apiKey} onChange={(e) => setApiKey(e.target.value)} placeholder="API key (write-only)"/><button className="secondary" onClick={() => void saveKey()}>Save encrypted</button></div>
            <div className="provider-actions"><button className="secondary" onClick={() => void discoverModels()}>Discover models</button><span className="muted">{providerNote}</span></div>
            {models.length > 0 && <div className="model-list">{models.map((model) => <button key={model} onClick={() => void navigator.clipboard?.writeText(model)} title="Copy model id">{model}</button>)}</div>}
          </div>
        </div>
      )}
    </div>
  );
}

export default App;
