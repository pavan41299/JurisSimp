"use client";

import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";
import {
  CourtScene, Icon, Scene, ScalesArt, Toran, type IconName, type SceneName,
} from "./art";

type Job = {
  id: string; document_id: string; status: string; total_units: number | null;
  finished_units: number; error: string | null; title?: string;
};
type Doc = { id: string; title: string; kind: string; pages: number | null; job: Job | null };
type Unit = {
  ordinal: number; page: number | null; role: string; source: string; final: string;
  original_kept: boolean; grade: number | null; disposition: string; reasons: string[];
};
type Result = {
  job: Job; title: string; finished_at: string | null;
  original_grade: number | null; final_grade: number | null; originals_kept: number;
  manifest: Record<string, string>; units: Unit[];
  glossary: { term: string; meaning: string }[];
};
type Chapter = {
  title: string | null; text: string; original: boolean; first: number; last: number;
  source: string[];
};
type StoryData = {
  status: "NONE" | "QUEUED" | "RUNNING" | "READY" | "FAILED"; done: number;
  total: number | null; error: string | null; outdated: boolean; chapters: Chapter[];
  orders: { ordinal: number; page: number | null; text: string }[];
};
type Case = { id: number; case_id: string; title: string; date: string };
type Link = { act: string; section: string | null; subject: string; summary: string; how: string };
type Statute = {
  act: string; section: string; title: string; text: string; source: string;
  jurisdiction: string; new_law: Link[]; old_law: Link[];
  state_versions: { jurisdiction: string; title: string; text: string; source: string }[];
};

const TABS = ["Simplify", "Library", "My documents", "Statutes", "Dictionary"] as const;
type Tab = (typeof TABS)[number];
type Tone = "pink" | "blue" | "green" | "orange" | "violet" | "indigo";
const TAB_LOOK: Record<Tab, { tone: Tone; icon: IconName }> = {
  "Simplify": { tone: "pink", icon: "spark" },
  "Library": { tone: "blue", icon: "book" },
  "My documents": { tone: "green", icon: "folder" },
  "Statutes": { tone: "orange", icon: "scales" },
  "Dictionary": { tone: "indigo", icon: "bulb" },
};
const COMPONENTS: { id: string; name: string; tone: Tone; icon: IconName }[] = [
  { id: "FACT", name: "Facts", tone: "blue", icon: "file" },
  { id: "ISSUE", name: "Issues", tone: "violet", icon: "question" },
  { id: "REASONING", name: "Reasoning", tone: "green", icon: "bulb" },
  { id: "STATUTORY", name: "Laws", tone: "orange", icon: "book" },
  { id: "DEONTIC", name: "Duties and rights", tone: "pink", icon: "scales" },
  { id: "OPERATIVE", name: "Court's orders", tone: "indigo", icon: "gavel" },
];
const STATUS_TONE: Record<string, Tone> = {
  QUEUED: "blue", RUNNING: "blue", DONE: "green", FAILED: "pink", CANCELLED: "violet",
};
const SHELF: Tone[] = ["pink", "blue", "orange", "green", "violet"];
const STATUS: Record<string, string> = {
  QUEUED: "Waiting to start", RUNNING: "Simplifying", DONE: "Ready to read", FAILED: "Failed", CANCELLED: "Cancelled",
};

async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`/api/v1${path}`, options);
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    if (typeof detail === "string") throw new Error(detail);
    if (detail?.problems) throw new Error(`${detail.message} ${detail.problems.join(" ")}`);
    if (Array.isArray(detail)) throw new Error("Check that every field is filled in correctly.");
    throw new Error(`The request failed (${response.status}).`);
  }
  return data as T;
}

const post = <T,>(path: string, body?: unknown, headers: Record<string, string> = {}) =>
  api<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers },
    body: body === undefined ? undefined : JSON.stringify(body),
  });

const message = (error: unknown) =>
  error instanceof Error ? error.message : "Something went wrong.";

function Problem({ text }: { text: string }) {
  return text ? (
    <p role="alert"
      className="my-3 flex items-start gap-2 rounded-lg border-2 border-red-700 bg-red-50 p-3 text-red-900">
      <Icon name="alert" className="mt-0.5 size-5" />
      <span className="min-w-0 break-words">{text}</span>
    </p>
  ) : null;
}

function Loading({ text }: { text: string }) {
  return (
    <p className="flex items-center gap-3 py-4 font-semibold">
      <ScalesArt busy className="w-14" />{text}
    </p>
  );
}

/** The coloured strip at the top of each page. */
function Banner({ title, scene, children }: {
  title: string; scene: SceneName; children?: ReactNode;
}) {
  return (
    <div className="mb-6 flex items-center justify-between gap-6 rounded-tl-[3rem] rounded-br-[3rem] px-6 py-5 sm:px-10"
      style={{ backgroundColor: "var(--tint)" }}>
      <div className="min-w-0 max-w-2xl">
        <h2 className="text-3xl sm:text-4xl" style={{ color: "var(--deep)" }}>{title}</h2>
        {children && <p className="mt-2">{children}</p>}
      </div>
      <Scene name={scene} className="hidden w-52 shrink-0 sm:block" />
    </div>
  );
}

function Heading({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="mb-4">
      <h2 className="text-2xl break-words sm:text-3xl" style={{ color: "var(--deep)" }}>{title}</h2>
      {children && <p className="mt-2 max-w-3xl">{children}</p>}
    </div>
  );
}

function Simplify({ onStarted }: { onStarted: () => void }) {
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      let doc: Doc;
      if (file) {
        const form = new FormData();
        form.append("file", file);
        doc = await api<Doc>("/documents/pdf", { method: "POST", body: form });
      } else {
        doc = await post<Doc>("/documents/text", { title: title.trim() || "Pasted text", text });
      }
      await post<Job>("/jobs", { document_id: doc.id });
      onStarted();
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_19rem]">
    <form onSubmit={submit} className="card space-y-4">
      <Heading title="Simplify a judgment">
        Upload a PDF or paste the text. A full judgment can take 10 minutes or more on this
        computer. You can read and download the result as soon as it is ready.
      </Heading>
      <label className="block">
        <span className="font-medium">PDF</span>
        <span className="block text-sm text-stone-600">
          Up to 25 MB and 100 pages. Scanned pages are not supported yet.
        </span>
        <input type="file" accept="application/pdf" className="field mt-1"
          onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      </label>
      {!file && (
        <>
          <label className="block">
            <span className="font-medium">Title (optional)</span>
            <input className="field mt-1" maxLength={300} value={title}
              onChange={(e) => setTitle(e.target.value)} />
          </label>
          <label className="block">
            <span className="font-medium">Or paste the text</span>
            <textarea className="field mt-1 min-h-56" value={text}
              onChange={(e) => setText(e.target.value)} />
          </label>
        </>
      )}
      <Problem text={error} />
      <button className="btn btn-main" disabled={busy || (!file && !text.trim())}>
        <Icon name="spark" />{busy ? "Starting…" : "Simplify"}
      </button>
    </form>
    <aside aria-labelledby="steps">
      <h2 id="steps" className="mb-4 text-2xl">What happens next</h2>
      <ol className="space-y-5">
        {([
          ["blue", "file", "The judgment is split up", "Each sentence is sorted into one of six components."],
          ["pink", "spark", "Each part is simplified", "Legal details are checked. If a rewrite fails, the original wording stays."],
          ["violet", "check", "Ready to read", "Read it as a story, in full or by component, and download it."],
        ] as const).map(([tone, icon, name, text]) => (
          <li key={name} data-tone={tone} className="flex gap-4">
            <span className="grid size-12 shrink-0 place-items-center rounded-tl-2xl rounded-br-2xl text-white"
              style={{ backgroundColor: "var(--tone)" }}><Icon name={icon} className="size-6" /></span>
            <span><strong className="block">{name}</strong>{text}</span>
          </li>
        ))}
      </ol>
    </aside>
    </div>
  );
}

function Library({ onStarted }: { onStarted: () => void }) {
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState({ q: "", offset: 0, source: "pdf" });
  const [cases, setCases] = useState<Case[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let current = true;
    api<Case[]>(`/library?source=${search.source}&q=${encodeURIComponent(search.q)}` +
      `&offset=${search.offset}`)
      .then((rows) => { if (current) { setCases(rows); setError(""); } })
      .catch((e) => { if (current) { setCases([]); setError(message(e)); } });
    return () => { current = false; };
  }, [search]);

  async function start(id: number) {
    setBusy(true);
    setError("");
    try {
      const path = search.source === "pdf" ? "pdf-library" : "library";
      const doc = await post<Doc>(`/documents/${path}/${id}`);
      await post<Job>("/jobs", { document_id: doc.id });
      onStarted();
    } catch (e) {
      setError(message(e));
      setBusy(false);
    }
  }

  return (
    <section>
      <Banner title="Judgment library" scene="books">
        Supreme Court judgments. Search by case name, number or date. Citation search only
        works in the text collection. Some PDFs cannot be opened because they have scanned
        pages or are too long.
      </Banner>
      <form className="mb-4 flex flex-wrap items-end gap-2" onSubmit={(e) => {
        e.preventDefault();
        setSearch({ ...search, q: query, offset: 0 });
      }}>
        <label>
          Collection
          <select className="field mt-1" value={search.source} disabled={busy}
            onChange={(e) => {
              setCases(null);
              setSearch({ q: query, offset: 0, source: e.target.value });
            }}>
            <option value="pdf">PDFs, 1950 to 2024</option>
            <option value="text">Text, 1950 to 1993</option>
          </select>
        </label>
        <label className="min-w-0 flex-1 basis-64">
          Search
          <input className="field mt-1" value={query}
            onChange={(e) => setQuery(e.target.value)} />
        </label>
        <button className="btn btn-main" disabled={busy}>Search</button>
      </form>
      <Problem text={error} />
      {cases === null && <Loading text="Loading judgments…" />}
      {cases?.length === 0 && !error && <p>No judgments to show.</p>}
      <ul className="space-y-3">
        {cases?.map((c) => (
          // The colour comes from the ID, so a judgment always looks the same.
          <li key={c.id} data-tone={SHELF[c.id % SHELF.length]}
            className="card spine flex flex-wrap items-center justify-between gap-3">
            <div className="min-w-0 flex-1 basis-72">
              <p className="font-semibold break-words">{c.title}</p>
              <p className="text-sm">
                {[c.case_id, c.date].filter(Boolean).join(" | ")}
              </p>
            </div>
            <button className="btn" disabled={busy} onClick={() => start(c.id)}>
              Simplify<span className="sr-only"> {c.title}</span>
            </button>
          </li>
        ))}
      </ul>
      <div className="mt-4 flex gap-2">
        <button className="btn" disabled={search.offset === 0}
          onClick={() => setSearch({ ...search, offset: search.offset - 25 })}>Previous</button>
        <button className="btn" disabled={!cases || cases.length < 25}
          onClick={() => setSearch({ ...search, offset: search.offset + 25 })}>Next</button>
      </div>
    </section>
  );
}

function UnitText({ unit }: { unit: Unit }) {
  const component = COMPONENTS.find((c) => c.id === unit.role) ?? COMPONENTS[0];
  return (
    <>
      <p className="mb-3 flex flex-wrap items-center gap-2 text-sm">
        <span className="font-bold">Part {unit.ordinal + 1}</span>
        <span className="chip" data-tone={component.tone}>
          <Icon name={component.icon} className="size-4" />{component.name}
        </span>
        {unit.page && <span>Page {unit.page}</span>}
        {unit.original_kept && (
          <span className="rounded-full border-2 border-amber-700 bg-white px-3 text-amber-900">
            Original wording kept
          </span>
        )}
      </p>
      <div className="grid gap-4 md:grid-cols-2">
        <div>
          <h4 className="text-sm font-bold">Original</h4>
          <p className="break-words whitespace-pre-line">{unit.source}</p>
        </div>
        <div data-tone={component.tone} className="rounded-r-xl border-l-8 py-2 pr-3 pl-4"
          style={{ borderColor: "var(--tone)", backgroundColor: "var(--tint)" }}>
          <h4 className="text-sm font-bold">Plain English</h4>
          <p className="break-words whitespace-pre-line">{unit.final}</p>
        </div>
      </div>
    </>
  );
}

function Summary({ result }: { result: Result }) {
  return (
    <div className="card mb-4 text-sm">
      <p>
        Reading grade: {result.original_grade ?? "n/a"} originally, {result.final_grade ?? "n/a"} now.
        Original wording was kept in {result.originals_kept} of {result.units.length} parts.
        Reading grade does not measure legal accuracy.
      </p>
      <p className="mt-1">
        Model: {result.manifest.model}. Cue words: {result.manifest.cues}
        {result.manifest.cue_status === "PROVISIONAL" && " (provisional, not expert-reviewed)"}.
      </p>
    </div>
  );
}

function CheckNote({ unit }: { unit: Unit }) {
  if (unit.disposition === "NEEDS_REVIEW") return (
    <div className="mt-4 rounded-lg border-2 border-amber-700 bg-amber-50 p-3 text-sm text-amber-950">
      <p className="flex items-center gap-2 font-bold">
        <Icon name="alert" />Compare this part with the original
      </p>
      <ul className="mt-1 list-disc pl-5">
        {unit.reasons.map((r) => <li key={r} className="break-words">{r}</li>)}
      </ul>
    </div>
  );
  if (unit.disposition === "ORIGINAL_RETAINED") return (
    <p className="mt-4 text-sm">The app could not produce a rewrite that passed its checks.</p>
  );
  return null;
}

// Breaks only affect the layout. Every part stays in order, word for word.
function toParagraphs(units: Unit[]): Unit[][] {
  const paragraphs: Unit[][] = [];
  for (const unit of units) {
    const current = paragraphs[paragraphs.length - 1];
    // A numbered paragraph, sometimes just after a page number.
    const numbered = /^(?:\d{1,3}\s*\n\s*)?\(?\d{1,3}[.)]\s/.test(unit.source);
    if (!current || numbered || current.length >= 6) paragraphs.push([unit]);
    else current.push(unit);
  }
  return paragraphs;
}

function FullJudgment({ units }: { units: Unit[] }) {
  return (
    <article className="card sheet" aria-labelledby="full-judgment">
      <h3 id="full-judgment" className="text-2xl">Full simplified judgment</h3>
      <p className="mt-2 mb-6 max-w-3xl text-sm">
        All {units.length} parts in their original order.{" "}
        <span className="underline decoration-dotted underline-offset-4">Dotted underline</span>
        {" "}means the original wording was kept.
        {" "}<mark className="bg-amber-100 text-stone-900">Highlighted text</mark> was flagged by
        the automatic checks. Find its part number under By component to see why. Text that is
        not highlighted can still be wrong.
      </p>
      <div className="max-w-[68ch] space-y-5 text-lg leading-8">
        {toParagraphs(units).map((paragraph) => (
          <p key={paragraph[0].ordinal} className="break-words">
            {paragraph.map((u) => {
              const flagged = u.disposition === "NEEDS_REVIEW";
              const text = (
                <span data-part={u.ordinal} className={u.original_kept
                  ? "underline decoration-dotted underline-offset-4" : undefined}>
                  {u.final}
                </span>
              );
              return (
                <span key={u.ordinal}>
                  {u.original_kept && <span className="sr-only">Original wording: </span>}
                  {flagged ? (
                    <mark className="bg-amber-100 text-stone-900">
                      {text}<sup className="ml-0.5 text-xs">[Part {u.ordinal + 1}]</sup>
                    </mark>
                  ) : text}{" "}
                </span>
              );
            })}
          </p>
        ))}
      </div>
    </article>
  );
}

function ByComponent({ units }: { units: Unit[] }) {
  const [role, setRole] = useState("");
  return (
    <>
      <p className="mb-4 max-w-3xl text-sm">
        Components are chosen by rules that are not expert-reviewed, so some parts may be in the
        wrong one. Parts with no clear match are under Facts. To see the judgment in its original
        order, use Full judgment.
      </p>
      <div role="group" aria-label="Show a component" className="mb-8 flex flex-wrap gap-3">
        <button className={`btn ${role ? "" : "btn-main"}`} aria-pressed={!role}
          onClick={() => setRole("")}>All ({units.length})</button>
        {COMPONENTS.map(({ id, name, tone, icon }) => (
          <button key={id} data-tone={tone} aria-pressed={role === id}
            className={`btn ${role === id ? "btn-main" : ""}`} onClick={() => setRole(id)}>
            <Icon name={icon} />{name} ({units.filter((u) => u.role === id).length})
          </button>
        ))}
      </div>
      {COMPONENTS.filter(({ id }) => !role || role === id).map(({ id, name, tone, icon }) => {
        const group = units.filter((u) => u.role === id);
        return (
          <section key={id} data-component={id} data-tone={tone} className="panel mb-10"
            aria-labelledby={`c-${id}`}>
            <h3 id={`c-${id}`} className="mb-4 flex items-center gap-3 text-2xl"
              style={{ color: "var(--deep)" }}>
              <span className="grid size-11 shrink-0 place-items-center rounded-tl-2xl rounded-br-2xl text-white"
                style={{ backgroundColor: "var(--tone)" }}><Icon name={icon} className="size-6" /></span>
              <span>{name} ({group.length})</span>
            </h3>
            {group.length === 0 ? <p>No parts in this component.</p> : (
              <ol className="space-y-3">
                {group.map((u) => (
                  <li key={u.ordinal} className="card">
                    <UnitText unit={u} />
                    <CheckNote unit={u} />
                  </li>
                ))}
              </ol>
            )}
          </section>
        );
      })}
    </>
  );
}

function RatingPicker({ label, value, onChange, low, high }: {
  label: string; value: number | null; onChange: (n: number) => void; low: string; high: string;
}) {
  return (
    <fieldset>
      <legend className="font-bold">{label}</legend>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <span className="text-sm">{low}</span>
        {[1, 2, 3, 4, 5].map((n) => (
          <label key={n} className={`btn min-w-11 ${value === n ? "btn-main" : ""}`}>
            <input type="radio" className="sr-only" name={label} value={n}
              checked={value === n} onChange={() => onChange(n)} />
            {n}
          </label>
        ))}
        <span className="text-sm">{high}</span>
      </div>
    </fieldset>
  );
}

type Kind = "UNDERSTANDING" | "FAITHFULNESS";
const KINDS: Kind[] = ["UNDERSTANDING", "FAITHFULNESS"];
type Scores = Record<Kind, number | null>;
const NO_SCORES: Scores = { UNDERSTANDING: null, FAITHFULNESS: null };

function RateResult({ jobId }: { jobId: string }) {
  const [score, setScore] = useState<Scores>(NO_SCORES);
  const [saved, setSaved] = useState<Scores>(NO_SCORES);
  const [error, setError] = useState("");

  useEffect(() => {
    api<Record<Kind, { score: number | null }>>(`/jobs/${jobId}/rating`).then((r) => {
      const now = { UNDERSTANDING: r.UNDERSTANDING.score, FAITHFULNESS: r.FAITHFULNESS.score };
      setScore(now);
      setSaved(now);
    }).catch(() => {});
  }, [jobId]);

  const changed = KINDS.filter((k) => score[k] !== null && score[k] !== saved[k]);

  async function save() {
    setError("");
    const next = { ...saved };
    try {
      for (const kind of changed) {
        next[kind] = (await post<{ score: number }>(`/jobs/${jobId}/rating`,
          { kind, score: score[kind] })).score;
      }
    } catch (e) {
      setError(message(e));
    }
    setSaved(next);
  }

  return (
    <div data-tone="green" className="card mb-6 space-y-4">
      <RatingPicker label="How easy was this to understand?" value={score.UNDERSTANDING}
        onChange={(n) => setScore({ ...score, UNDERSTANDING: n })} low="Very hard" high="Very easy" />
      <RatingPicker label="How well did it keep the meaning of the original? (optional)"
        value={score.FAITHFULNESS} onChange={(n) => setScore({ ...score, FAITHFULNESS: n })}
        low="Poorly" high="Fully" />
      <div className="flex flex-wrap items-center gap-3">
        <button className="btn btn-main" disabled={changed.length === 0} onClick={save}>
          Save rating
        </button>
        <span role="status" className="text-sm">
          {saved.UNDERSTANDING !== null && `Your rating: ${saved.UNDERSTANDING} out of 5. `}
          {saved.FAITHFULNESS !== null && `Meaning kept: ${saved.FAITHFULNESS} out of 5. `}
          {(saved.UNDERSTANDING !== null || saved.FAITHFULNESS !== null) && "Thank you."}
        </span>
      </div>
      <Problem text={error} />
    </div>
  );
}

function LegalWords({ words }: { words: { term: string; meaning: string }[] }) {
  if (!words.length) return null;
  return (
    <details data-tone="indigo" className="card mb-6">
      <summary className="cursor-pointer text-lg font-bold">
        Legal words in this judgment ({words.length})
      </summary>
      <dl className="mt-3 grid gap-x-6 gap-y-3 sm:grid-cols-2">
        {words.map((w) => (
          <div key={w.term}>
            <dt className="font-bold" style={{ color: "var(--deep)" }}>{w.term}</dt>
            <dd>{w.meaning}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

function Dictionary() {
  const [query, setQuery] = useState("");
  const [terms, setTerms] = useState<{ term: string; meaning: string }[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let current = true;
    const timer = setTimeout(() => {
      api<{ terms: { term: string; meaning: string }[] }>(
        `/dictionary?q=${encodeURIComponent(query)}`)
        .then((d) => { if (current) { setTerms(d.terms); setError(""); } })
        .catch((e) => { if (current) setError(message(e)); });
    }, 200);
    return () => { current = false; clearTimeout(timer); };
  }, [query]);

  return (
    <section>
      <Banner title="Legal dictionary" scene="lawbook">
        Plain-English meanings of words often used in Indian judgments. A word can have a
        narrower meaning in a particular law.
      </Banner>
      <label className="mb-6 block max-w-xl">
        Find a word
        <input className="field mt-1" value={query} onChange={(e) => setQuery(e.target.value)} />
      </label>
      <Problem text={error} />
      {terms === null && !error && <Loading text="Loading the dictionary…" />}
      {terms?.length === 0 && <p>No words match your search.</p>}
      <dl className="grid gap-4 sm:grid-cols-2">
        {terms?.map((t, i) => (
          <div key={t.term} data-tone={SHELF[i % SHELF.length]} className="card spine">
            <dt className="font-display text-xl font-bold" style={{ color: "var(--deep)" }}>{t.term}</dt>
            <dd className="mt-1">{t.meaning}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

type SummaryData = {
  status: "NONE" | "QUEUED" | "RUNNING" | "READY" | "FAILED"; story_ready: boolean;
  error: string | null; outdated: boolean; paragraphs: string[]; checked: boolean;
};

function SummaryView({ jobId, onStory }: { jobId: string; onStory: () => void }) {
  const [data, setData] = useState<SummaryData | null>(null);
  const [error, setError] = useState("");
  const [asked, setAsked] = useState(false);
  const waiting = !data || data.status === "QUEUED" || data.status === "RUNNING"
    || (data.status === "NONE" && !data.story_ready);

  const load = useCallback(async () => {
    try {
      setData(await api<SummaryData>(`/jobs/${jobId}/summary`));
      setError("");
    } catch (e) {
      setError(message(e));
    }
  }, [jobId]);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(() => { if (!document.hidden) void load(); }, 5000);
    return () => clearInterval(timer);
  }, [waiting, load]);

  async function create() {
    setAsked(true);
    setError("");
    try {
      setData(await post<SummaryData>(`/jobs/${jobId}/summary`));
    } catch (e) {
      setError(message(e));
    }
  }

  // Older judgments have a SIMPLIFIED version but no summary yet: ask for one once.
  useEffect(() => {
    if (data?.status === "NONE" && data.story_ready && !asked) void create();
  });

  const writing = data?.status === "QUEUED" || data?.status === "RUNNING"
    || (data?.status === "NONE" && data.story_ready);
  return (
    <div data-tone="blue">
      <article className="card sheet" aria-labelledby="summary-title">
        <h3 id="summary-title" className="text-3xl" style={{ color: "var(--deep)" }}>
          Full summary
        </h3>
        <p className="mt-2 max-w-3xl text-lg">
          The whole judgment from beginning to end, in one easy read.
        </p>
        <Problem text={error} />
        {!data && !error && <Loading text="Opening the summary…" />}
        {data && data.status === "NONE" && !data.story_ready && (
          <div className="mt-6 flex flex-wrap items-center gap-4" aria-live="polite">
            <ScalesArt busy className="w-16" />
            <p className="min-w-0 flex-1 basis-64">
              The summary is written after the SIMPLIFIED version is finished. You can{" "}
              <button className="font-bold underline" onClick={onStory}>watch that here</button>.
            </p>
          </div>
        )}
        {writing && (
          <div className="mt-6 flex flex-wrap items-center gap-4" aria-live="polite">
            <ScalesArt busy className="w-16" />
            <p className="min-w-0 flex-1 basis-64">
              <strong>Writing the summary…</strong> This takes a few minutes on this computer.
              You can leave this page and come back.
            </p>
          </div>
        )}
        {data?.status === "FAILED" && (
          <div className="mt-6">
            <Problem text={data.error ?? "The summary could not be written."} />
            <button className="btn btn-main" onClick={create}><Icon name="spark" />Try again</button>
          </div>
        )}
        {data?.status === "READY" && (
          <>
            <div className="mt-6 max-w-[68ch] space-y-5 text-lg leading-8">
              {data.paragraphs.map((p, i) => (
                <p key={i} className={`break-words ${i === data.paragraphs.length - 1
                  && /^in the end/i.test(p) ? "rounded-r-xl border-l-8 py-2 pr-3 pl-4 font-semibold" : ""}`}
                  style={i === data.paragraphs.length - 1 && /^in the end/i.test(p)
                    ? { borderColor: "var(--tone)", backgroundColor: "var(--tint)" } : undefined}>
                  {p}
                </p>
              ))}
            </div>
            <p className="mt-6 flex max-w-3xl items-start gap-2 text-sm">
              <Icon name="bulb" className="mt-0.5 size-5 shrink-0" />
              <span className="min-w-0 break-words">
                Written by AI from the SIMPLIFIED version and the court&rsquo;s orders.
                {data.checked ? " Small details are left out." :
                  " Some details may not match the judgment exactly, so check names and numbers in the full judgment."}
              </span>
            </p>
            {data.outdated && (
              <button className="btn mt-4" onClick={create}>
                <Icon name="spark" />Write it again with the newest rules
              </button>
            )}
          </>
        )}
      </article>
    </div>
  );
}

function StoryView({ jobId }: { jobId: string }) {
  const [story, setStory] = useState<StoryData | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const writing = story?.status === "QUEUED" || story?.status === "RUNNING";

  const load = useCallback(async () => {
    try {
      setStory(await api<StoryData>(`/jobs/${jobId}/story`));
      setError("");
    } catch (e) {
      setError(message(e));
    }
  }, [jobId]);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (!writing) return;
    const timer = setInterval(() => { if (!document.hidden) void load(); }, 4000);
    return () => clearInterval(timer);
  }, [writing, load]);

  async function create() {
    setBusy(true);
    setError("");
    try {
      setStory(await post<StoryData>(`/jobs/${jobId}/story`));
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div data-tone="pink">
      <div className="card sheet mb-6">
        <h3 className="text-3xl" style={{ color: "var(--deep)" }}>SIMPLIFIED version</h3>
        <p className="mt-2 max-w-3xl text-lg">
          The whole judgment, told as a short story from beginning to end.
        </p>
        <p className="mt-3 flex max-w-3xl items-start gap-2 text-sm">
          <Icon name="bulb" className="mt-0.5 size-5 shrink-0" />
          <span className="min-w-0 break-words">
            Written by AI, so small details are left out. Open &ldquo;See the original
            text&rdquo; under any chapter to read the court&rsquo;s own words.
          </span>
        </p>
      </div>
      <Problem text={error} />
      {!story && !error && <Loading text="Opening the SIMPLIFIED version…" />}
      {story && story.status !== "READY" && (
        <div className="card" aria-live="polite">
          {writing ? (
            <div className="flex flex-wrap items-center gap-4">
              <ScalesArt busy className="w-20" />
              <div className="min-w-0 flex-1 basis-64">
                <p className="text-lg font-bold">
                  {story.status === "QUEUED" && story.done === 0
                    ? "Waiting to start. Judgments being simplified go first."
                    : `Writing chapter ${Math.min(story.done + 1, story.total ?? 1)} of ${story.total ?? "?"}…`}
                </p>
                {story.total ? (
                  <progress className="mt-2" aria-label="Chapters written"
                    value={story.done} max={story.total} />
                ) : null}
                <p className="mt-2 text-sm">
                  Each chapter takes about a minute. You can leave this page and come back.
                </p>
              </div>
            </div>
          ) : (
            <>
              {story.status === "FAILED"
                ? <Problem text={story.error ?? "The SIMPLIFIED version could not be finished."} />
                : <p className="mb-3">There is no SIMPLIFIED version of this judgment yet.</p>}
              <button className="btn btn-main" disabled={busy} onClick={create}>
                <Icon name="spark" />
                {story.status === "FAILED" ? "Try again" : "Create the SIMPLIFIED version"}
              </button>
            </>
          )}
        </div>
      )}
      {story?.status === "READY" && (
        <>
          {story.outdated && (
            <div className="card mb-6">
              <p className="mb-3">
                This was written with older rules. You can write it again with the current ones.
              </p>
              <button className="btn" disabled={busy} onClick={create}>
                <Icon name="spark" />Write it again
              </button>
            </div>
          )}
          <ol className="space-y-6">
            {story.chapters.map((c, i) => (
              <li key={c.first} className="card">
                <article aria-labelledby={`chapter-${i}`}>
                  <div className="mb-3 flex items-start gap-4">
                    <span className="font-display grid size-12 shrink-0 place-items-center rounded-tl-2xl rounded-br-2xl text-2xl font-bold text-white"
                      style={{ backgroundColor: "var(--tone)" }}>{i + 1}</span>
                    <div>
                      <h4 id={`chapter-${i}`} className="font-display text-2xl leading-tight font-bold">
                        {c.title ?? `Chapter ${i + 1}`}
                      </h4>
                      <p className="text-sm">
                        From part{c.first === c.last
                          ? ` ${c.first + 1}` : `s ${c.first + 1} to ${c.last + 1}`} of the judgment
                      </p>
                    </div>
                  </div>
                  {c.original && (
                    <p className="mb-3 text-sm italic">
                      This part is in the court&rsquo;s own words, because the AI could not retell it
                      accurately.
                    </p>
                  )}
                  <p className="max-w-[68ch] text-lg leading-8 break-words whitespace-pre-line">{c.text}</p>
                  {!c.original && (
                    <details className="mt-4">
                      <summary className="cursor-pointer font-bold">See the original text</summary>
                      <div className="mt-2 space-y-2 border-l-4 pl-4 text-sm break-words whitespace-pre-line"
                        style={{ borderColor: "var(--tint)" }}>
                        {c.source.map((s, k) => <p key={k}>{s}</p>)}
                      </div>
                    </details>
                  )}
                </article>
              </li>
            ))}
          </ol>
          <section data-tone="indigo" className="card mt-8" aria-labelledby="orders">
            <h4 id="orders" className="font-display flex items-center gap-3 text-2xl font-bold"
              style={{ color: "var(--deep)" }}>
              <Icon name="gavel" className="size-7" />What the court ordered, in its own words
            </h4>
            <p className="mt-2 max-w-3xl text-sm">
              The app picked these parts using rules, which can miss an order or include something
              that is not one. Check the full judgment.
            </p>
            {story.orders.length === 0
              ? <p className="mt-3">The rules did not find an order in this judgment.</p>
              : (
                <ul className="mt-3 space-y-3">
                  {story.orders.map((o) => (
                    <li key={o.ordinal} className="rounded-r-xl border-l-8 py-2 pr-3 pl-4 break-words"
                      style={{ borderColor: "var(--tone)", backgroundColor: "var(--tint)" }}>
                      <span className="block text-sm font-bold">
                        Part {o.ordinal + 1}{o.page ? `, page ${o.page}` : ""}
                      </span>
                      {o.text}
                    </li>
                  ))}
                </ul>
              )}
          </section>
        </>
      )}
    </div>
  );
}

function Reader({ jobId, onBack }: { jobId: string; onBack: () => void }) {
  const [result, setResult] = useState<Result | null>(null);
  const [view, setView] = useState<"summary" | "story" | "full" | "component">("summary");
  const [error, setError] = useState("");

  useEffect(() => {
    window.scrollTo(0, 0);
    api<Result>(`/jobs/${jobId}/result`)
      .then(setResult).catch((e) => setError(message(e)));
  }, [jobId]);

  return (
    <section className="panel">
      <button className="btn mb-5" onClick={onBack}>Back to my documents</button>
      <Problem text={error} />
      {!result && !error && <Loading text="Opening the judgment…" />}
      {result && (
        <>
          <Heading title={result.title}>
            Simplified by a computer. Nobody has checked it, so compare important parts with
            the original text.
          </Heading>
          <Summary result={result} />
          <LegalWords words={result.glossary} />
          <div className="mb-4 flex flex-wrap gap-2">
            {["pdf", "docx", "txt", "json"].map((f) => (
              <a key={f} className="btn" href={`/api/v1/jobs/${jobId}/export?format=${f}`}>
                Download {f.toUpperCase()}
              </a>
            ))}
          </div>
          <div role="group" aria-label="Choose a view" className="mb-6 flex flex-wrap gap-3">
            {([["summary", "Full summary", "file"], ["story", "SIMPLIFIED version", "spark"],
              ["full", "Full judgment", "book"],
              ["component", "By component", "folder"]] as const)
              .map(([id, name, icon]) => (
                <button key={id} aria-pressed={view === id} onClick={() => setView(id)}
                  className={`btn ${view === id ? "btn-main" : ""}`}>
                  <Icon name={icon} />{name}
                </button>
              ))}
          </div>
          <div key={view} className="panel">
            {view === "summary" && <SummaryView jobId={jobId} onStory={() => setView("story")} />}
            {view === "story" && <StoryView jobId={jobId} />}
            {view === "full" && <FullJudgment units={result.units} />}
            {view === "component" && <ByComponent units={result.units} />}
          </div>
          <div className="mt-10">
            <RateResult jobId={jobId} />
          </div>
        </>
      )}
    </section>
  );
}

function Documents() {
  const [docs, setDocs] = useState<Doc[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState("");
  const reading = open !== null;

  const load = useCallback(async () => {
    try {
      setDocs(await api<Doc[]>("/documents"));
      setLoadError("");  // clears once the app can be reached again
    } catch (e) {
      setLoadError(`Your documents could not be updated. ${message(e)}`);
    }
  }, []);

  // Pause updates while a judgment is open or this browser tab is hidden.
  useEffect(() => {
    if (reading) return;
    const refresh = () => { if (!document.hidden) void load(); };
    refresh();
    const timer = setInterval(refresh, 4000);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [load, reading]);

  async function act(action: () => Promise<unknown>) {
    setError("");
    try {
      await action();
    } catch (e) {
      setError(message(e));
    }
    await load();
  }

  if (open) return <Reader jobId={open} onBack={() => setOpen(null)} />;

  return (
    <section>
      <Banner title="My documents" scene="folders">
        These are linked to this browser. If you clear its cookies, you will lose access to them.
      </Banner>
      <Problem text={error} />
      <Problem text={loadError} />
      {docs === null && !loadError && <Loading text="Loading your documents…" />}
      {docs?.length === 0 && (
        <div className="card">
          <p className="font-semibold">You have no documents yet.</p>
          <p>Use Simplify to add a judgment, or choose one from the Library.</p>
        </div>
      )}
      <ul className="space-y-2">
        {docs?.map((d) => {
          const job = d.job;
          const active = job?.status === "QUEUED" || job?.status === "RUNNING";
          return (
            <li key={d.id} data-tone={STATUS_TONE[job?.status ?? ""] ?? "violet"}
              className="card folder">
              {active && <ScalesArt busy className="float-right ml-4 w-20" />}
              <p className="font-display text-xl leading-snug font-bold break-words">{d.title}</p>
              <p className="chip mt-2">
                {job ? STATUS[job.status] ?? job.status : "Not started"}
                {active && job?.total_units
                  ? `: ${job.finished_units} of ${job.total_units} parts done` : ""}
              </p>
              {active && job?.total_units ? (
                <progress className="mt-4" aria-label="Parts done"
                  value={job.finished_units} max={job.total_units} />
              ) : null}
              <Problem text={job?.error ?? ""} />
              <div className="mt-4 flex flex-wrap gap-3">
                {job?.status === "DONE" && (
                  <button className="btn btn-main" onClick={() => setOpen(job.id)}>Read</button>
                )}
                {job?.status === "FAILED" && (
                  <button className="btn" onClick={() => act(() => post(`/jobs/${job.id}/retry`))}>
                    Retry
                  </button>
                )}
                {active && job && (
                  <button className="btn" onClick={() => act(() => post(`/jobs/${job.id}/cancel`))}>
                    Cancel
                  </button>
                )}
                {(!job || job.status === "CANCELLED") && (
                  <button className="btn"
                    onClick={() => act(() => post("/jobs", { document_id: d.id }))}>Start</button>
                )}
                <button className="btn" onClick={() => {
                  if (window.confirm(`Delete "${d.title}" and its results? This cannot be undone.`)) {
                    void act(() => api(`/documents/${d.id}`, { method: "DELETE" }));
                  }
                }}>Delete</button>
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

type ActInfo = {
  act: string; name: string; short: string; year: number | null; about: string; sections: number;
};
type SectionItem = { section: string; title: string; state_only: string | null };
const ACT_TONES: Tone[] = ["pink", "blue", "orange", "green", "violet", "indigo"];

function StatuteDetail({ found }: { found: Statute }) {
  return (
    <article className="card sheet panel max-w-4xl" aria-live="polite">
      <h3 className="text-2xl">{found.act}, Section {found.section}: {found.title}</h3>
      <p className="my-3 inline-block rounded-full border-2 px-3 text-sm font-bold"
        style={{ borderColor: "var(--tone)", color: "var(--deep)" }}>
        {found.jurisdiction === "India" ? "National law" : `${found.jurisdiction} only`}
      </p>
      <p className="break-words whitespace-pre-line">{found.text}</p>
      <p className="mt-3 text-sm break-words">Source: {found.source}</p>
      {[["Became in the new law", found.new_law], ["Replaces in the old law", found.old_law]]
        .map(([heading, links]) => (links as Link[]).length > 0 && (
          <section key={heading as string} className="mt-6">
            <h4 className="font-display text-xl font-bold">{heading as string}</h4>
            <ul className="mt-2 space-y-3">
              {(links as Link[]).map((n, i) => (
                <li key={i} className="rounded-r-xl border-l-8 py-2 pr-3 pl-4"
                  style={{ borderColor: "var(--tone)", backgroundColor: "var(--tint)" }}>
                  <strong>{n.section ? `${n.act} ${n.section}` : `New in ${found.act}`}</strong>
                  {n.subject && `: ${n.subject}`}
                  {n.summary && <span className="mt-1 block text-sm">{n.summary}</span>}
                  <span className="mt-1 block text-xs">{n.how}</span>
                </li>
              ))}
            </ul>
          </section>
        ))}
      {found.new_law.length === 0 && found.old_law.length === 0 && (
        <p className="mt-6">No link to an older or newer law is listed for this section.</p>
      )}
      {found.state_versions.map((v) => (
        <section key={v.jurisdiction} className="mt-6 rounded-lg border-2 border-amber-700 bg-amber-50 p-4 text-amber-950">
          <h4 className="font-display text-xl font-bold">{v.jurisdiction} version</h4>
          <p className="font-semibold">{v.title}</p>
          <p className="mt-2 text-sm break-words whitespace-pre-line">{v.text}</p>
          <p className="mt-2 text-xs break-words">Source: {v.source}</p>
        </section>
      ))}
    </article>
  );
}

function scrollToId(id: string) {
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  requestAnimationFrame(() => document.getElementById(id)
    ?.scrollIntoView({ behavior: still ? "auto" : "smooth", block: "start" }));
}

function Statutes() {
  const [acts, setActs] = useState<ActInfo[] | null>(null);
  const [act, setAct] = useState<ActInfo | null>(null);
  const [sections, setSections] = useState<SectionItem[] | null>(null);
  const [section, setSection] = useState("");
  const [found, setFound] = useState<Statute | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<ActInfo[]>("/acts").then(setActs).catch((e) => setError(message(e)));
  }, []);

  async function chooseAct(next: ActInfo) {
    setError("");
    setAct(next);
    setSections(null);
    setSection("");
    setFound(null);
    try {
      setSections(await api<SectionItem[]>(`/acts/${encodeURIComponent(next.act)}/sections`));
      scrollToId("act-panel");
    } catch (e) {
      setError(message(e));
    }
  }

  async function chooseSection(next: string) {
    if (!act) return;
    setError("");
    setSection(next);
    setFound(null);
    if (!next) return;
    try {
      setFound(await api<Statute>(
        `/statutes?act=${encodeURIComponent(act.act)}&section=${encodeURIComponent(next)}`));
      scrollToId("section-detail");
    } catch (e) {
      setError(message(e));
    }
  }

  return (
    <section>
      <div className="mb-4">
        <h2 className="text-3xl">Acts and sections</h2>
        <p className="mt-1 max-w-4xl text-sm">
          The Acts are in the order they were passed, oldest first. Choose an Act, then pick a section to read it and see what it became in the new
          criminal laws. Most text comes from an unofficial website, so check India Code before
          relying on it.
        </p>
      </div>
      <Problem text={error} />
      {!acts && !error && <Loading text="Loading the Acts…" />}
      {acts && (
        <ul className="mb-8 grid grid-cols-3 gap-1.5 sm:gap-2.5 md:grid-cols-4 lg:grid-cols-6"
          aria-label="Acts">
          {acts.map((a, i) => (
            <li key={a.act} data-tone={ACT_TONES[i % ACT_TONES.length]}>
              <button type="button" aria-pressed={act?.act === a.act} onClick={() => chooseAct(a)}
                title={a.about}
                className={`act-box flex h-full w-full flex-col rounded-xl border-2 bg-white p-1.5 text-left sm:p-2.5 ${act?.act === a.act ? "act-box-on" : ""}`}>
                <span className="flex flex-wrap items-center justify-between gap-x-2">
                  <span className="font-display rounded-md px-1.5 text-xs font-bold text-white sm:text-sm"
                    style={{ backgroundColor: "var(--tone)" }}>{a.act}</span>
                  <span className="text-xs font-semibold">{a.sections}<span className="hidden sm:inline"> sections</span></span>
                </span>
                <span className="font-display mt-1 block text-xs leading-tight font-bold sm:text-sm"
                  style={{ color: "var(--deep)" }}>{a.short}{a.year ? `, ${a.year}` : ""}</span>
                <span className="mt-1 hidden text-xs leading-snug sm:line-clamp-2">{a.about}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {act && (
        <div id="act-panel" key={act.act} className="panel mb-8 scroll-mt-4">
          <div data-tone={ACT_TONES[(acts?.indexOf(act) ?? 0) % ACT_TONES.length]}
            className="card mb-6 max-w-4xl">
            <h3 className="text-2xl" style={{ color: "var(--deep)" }}>{act.name}</h3>
            <p className="mt-2">{act.about}</p>
            {!sections && <Loading text="Loading its sections…" />}
            {sections && (
              <label className="mt-4 block">
                <span className="font-bold">Choose a section ({sections.length})</span>
                <select className="field mt-1 w-full" value={section}
                  onChange={(e) => chooseSection(e.target.value)}>
                  <option value="">Select a section…</option>
                  {sections.map((x) => (
                    <option key={x.section} value={x.section}>
                      {`Section ${x.section}${x.title ? `: ${x.title}` : ""}${x.state_only ? ` (${x.state_only} only)` : ""}`}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <p className="mt-2 text-sm">
              These descriptions are a general guide written for this app, not legal advice.
            </p>
          </div>
          <div id="section-detail" className="scroll-mt-4">
            {found && <StatuteDetail found={found} />}
          </div>
        </div>
      )}
    </section>
  );
}

// Shown one at a time in the yellow bar. Quotes from the Constitution are exact;
// everything else is plain wording written for this app.
const QUOTES: { text: string; by: string; tip?: boolean }[] = [
  { text: "We simplify judgments so you can understand them. For your own case, read the original and talk to a lawyer.", by: "JurisSimplify", tip: true },
  { text: "Satyameva Jayate: truth alone triumphs.", by: "National motto of India" },
  { text: "The State shall not deny to any person equality before the law or the equal protection of the laws within the territory of India.", by: "Constitution of India, Article 14" },
  { text: "No person shall be deprived of his life or personal liberty except according to procedure established by law.", by: "Constitution of India, Article 21" },
  { text: "Can't afford a lawyer? You may get one free from your District Legal Services Authority. The NALSA helpline is 15100.", by: "Free legal aid", tip: true },
  { text: "If you are arrested, you have the right to be told why, and to talk to a lawyer of your choice.", by: "Constitution of India, Article 22, in plain words", tip: true },
  { text: "Justice, social, economic and political.", by: "Preamble to the Constitution of India" },
  { text: "Audi alteram partem: hear the other side. No one should be judged without a chance to speak.", by: "Rule of natural justice" },
  { text: "A simple version can miss details. Always check the court's own words before you act.", by: "JurisSimplify", tip: true },
  { text: "Justice delayed is justice denied.", by: "Legal saying" },
  { text: "Liberty, equality and fraternity, for every citizen.", by: "Preamble to the Constitution of India, in short", tip: true },
  { text: "Ignorance of the law is no excuse, so it helps to know your rights.", by: "Legal saying" },
];

function QuoteBar() {
  const [index, setIndex] = useState(0);
  const [paused, setPaused] = useState(false);
  const [held, setHeld] = useState(false);  // while the pointer or keyboard focus is on it
  const stopped = paused || held;

  useEffect(() => {
    if (stopped) return;
    const timer = setInterval(() => setIndex((i) => (i + 1) % QUOTES.length), 9000);
    return () => clearInterval(timer);
  }, [stopped]);

  const quote = QUOTES[index];
  return (
    <div className="mx-auto flex max-w-6xl items-center gap-3 px-4 py-2.5"
      onMouseEnter={() => setHeld(true)} onMouseLeave={() => setHeld(false)}
      onFocus={() => setHeld(true)} onBlur={() => setHeld(false)}>
      <Icon name="scales" className="hidden size-6 shrink-0 sm:block" />
      {/* Not announced on every change, so screen readers are not interrupted. */}
      <figure key={index} className="quote-in min-h-12 min-w-0 flex-1 sm:min-h-0">
        <blockquote className="font-semibold">{quote.tip ? quote.text : <>&ldquo;{quote.text}&rdquo;</>}</blockquote>
        <figcaption className="text-sm">{quote.by}</figcaption>
      </figure>
      <button type="button" className="quote-btn shrink-0"
        aria-label={paused ? "Play the quotes" : "Pause the quotes"}
        onClick={() => setPaused(!paused)}>
        {paused ? "Play" : "Pause"}
      </button>
    </div>
  );
}

export default function Home() {
  const [tab, setTab] = useState<Tab>("Simplify");
  const go = (next: Tab) => {
    setTab(next);
    window.scrollTo(0, 0);
  };
  const showDocuments = () => go("My documents");

  return (
    <div data-tone={TAB_LOOK[tab].tone}>
      <header>
        <div className="bg-sky">
          <Toran />
          <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-x-8 gap-y-4 px-4 pt-3 pb-5">
            <div className="flex items-center gap-3">
              <ScalesArt className="w-14" />
              <h1 className="text-4xl">JurisSimplify</h1>
            </div>
            <nav aria-label="Main" className="flex flex-wrap gap-2.5">
              {TABS.map((t) => (
                <button key={t} data-tone={TAB_LOOK[t].tone}
                  className={`btn ${t === tab ? "btn-main" : ""}`}
                  aria-current={t === tab ? "page" : undefined} onClick={() => go(t)}>
                  <Icon name={TAB_LOOK[t].icon} />{t}
                </button>
              ))}
            </nav>
          </div>
          {tab === "Simplify" && (
            <div className="mx-auto grid max-w-6xl items-end gap-4 px-4 md:grid-cols-[1fr_1.15fr]">
              <div className="pt-2 md:self-center md:pb-8">
                <p className="font-display text-5xl leading-none font-extrabold text-balance lg:text-6xl">
                  Understand what the court said
                </p>
                <p className="mt-4 max-w-md text-xl">
                  Indian court judgments in plain English, beside the original text.
                </p>
              </div>
              <CourtScene className="block w-full" />
            </div>
          )}
        </div>
        <div className="bg-marigold">
          <QuoteBar />
        </div>
      </header>
      <main key={tab} className="panel mx-auto max-w-6xl px-4 py-8">
        {tab === "Simplify" && <Simplify onStarted={showDocuments} />}
        {tab === "Library" && <Library onStarted={showDocuments} />}
        {tab === "My documents" && <Documents />}
        {tab === "Statutes" && <Statutes />}
        {tab === "Dictionary" && <Dictionary />}
      </main>
    </div>
  );
}
