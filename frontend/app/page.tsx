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
type Attempt = { attempt: number; candidate: string | null; verdict: string; problems: string[] };
type Unit = {
  ordinal: number; page: number | null; role: string; source: string; final: string;
  original_kept: boolean; grade: number | null; disposition?: string; reasons?: string[];
  attempts?: Attempt[]; decision?: string | null; decided_by?: string | null;
};
type Result = {
  job: Job; title: string; reviewer: string | null; released_at: string | null;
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

const TABS = ["Simplify", "Library", "My documents", "Statutes", "Dictionary", "Review"] as const;
type Tab = (typeof TABS)[number];
type Tone = "pink" | "blue" | "green" | "orange" | "violet" | "indigo";
const TAB_LOOK: Record<Tab, { tone: Tone; icon: IconName }> = {
  "Simplify": { tone: "pink", icon: "spark" },
  "Library": { tone: "blue", icon: "book" },
  "My documents": { tone: "green", icon: "folder" },
  "Statutes": { tone: "orange", icon: "scales" },
  "Dictionary": { tone: "indigo", icon: "bulb" },
  "Review": { tone: "violet", icon: "check" },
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
  QUEUED: "blue", RUNNING: "blue", REVIEW_REQUIRED: "orange",
  RELEASED: "green", FAILED: "pink", CANCELLED: "violet",
};
const SHELF: Tone[] = ["pink", "blue", "orange", "green", "violet"];
const ACTS = ["IPC", "BNS", "CrPC", "BNSS", "IEA", "BSA", "CPC", "NI", "IDA", "HMA",
  "COMPANIES", "RTI", "MVA", "WILDLIFE", "EPA", "BDA", "FCA"];
const STATUS: Record<string, string> = {
  QUEUED: "Waiting to start", RUNNING: "Simplifying", REVIEW_REQUIRED: "Waiting for review",
  RELEASED: "Ready to read", FAILED: "Failed", CANCELLED: "Cancelled",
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
        computer. You can then read an unreviewed draft, but a reviewer must release the result
        before you can download it.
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
          ["violet", "check", "A person reviews it", "A reviewer compares every part before releasing the result."],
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

function DraftNote({ unit }: { unit: Unit }) {
  return (
    <div className="mt-4 rounded-lg border-2 border-amber-700 bg-amber-50 p-3 text-sm text-amber-950">
      <p className="flex items-center gap-2 font-bold">
        <Icon name="alert" />Draft: not legally reviewed
      </p>
      {unit.disposition === "NEEDS_REVIEW" && (
        <>
          <p className="mt-1">This part was flagged for review:</p>
          <ul className="list-disc pl-5">
            {unit.reasons?.map((r) => <li key={r} className="break-words">{r}</li>)}
          </ul>
        </>
      )}
      {unit.disposition === "ORIGINAL_RETAINED" && (
        <p className="mt-1">The app could not produce a rewrite that passed its checks.</p>
      )}
      {unit.disposition === "MACHINE_PASSED" && (
        <p className="mt-1">The automatic checks found no known problem, but it can still be wrong.</p>
      )}
    </div>
  );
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

function FullJudgment({ units, draft }: { units: Unit[]; draft: boolean }) {
  return (
    <article className="card sheet" aria-labelledby="full-judgment">
      <h3 id="full-judgment" className="text-2xl">Full simplified judgment</h3>
      <p className="mt-2 mb-6 max-w-3xl text-sm">
        All {units.length} parts in their original order.{" "}
        <span className="underline decoration-dotted underline-offset-4">Dotted underline</span>
        {" "}means the original wording was kept.
        {draft && (
          <>
            {" "}<mark className="bg-amber-100 text-stone-900">Highlighted text</mark> was flagged
            for review. Find its part number under By component to see why. Text that is not
            highlighted can still be wrong.
          </>
        )}
      </p>
      <div className="max-w-[68ch] space-y-5 text-lg leading-8">
        {toParagraphs(units).map((paragraph) => (
          <p key={paragraph[0].ordinal} className="break-words">
            {paragraph.map((u) => {
              const flagged = draft && u.disposition === "NEEDS_REVIEW";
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

function ByComponent({ units, draft }: { units: Unit[]; draft: boolean }) {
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
                    {draft && <DraftNote unit={u} />}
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

function RateResult({ jobId }: { jobId: string }) {
  const [score, setScore] = useState<number | null>(null);
  const [saved, setSaved] = useState<number | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<{ score: number | null }>(`/jobs/${jobId}/rating`)
      .then((r) => { setScore(r.score); setSaved(r.score); }).catch(() => {});
  }, [jobId]);

  async function save() {
    setError("");
    try {
      const r = await post<{ score: number }>(`/jobs/${jobId}/rating`, { score });
      setSaved(r.score);
    } catch (e) {
      setError(message(e));
    }
  }

  return (
    <div data-tone="green" className="card mb-6">
      <RatingPicker label="How easy was this to understand?" value={score} onChange={setScore}
        low="Very hard" high="Very easy" />
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button className="btn btn-main" disabled={score === null || score === saved}
          onClick={save}>Save rating</button>
        <span role="status" className="text-sm">
          {saved !== null && `Your rating: ${saved} out of 5. Thank you.`}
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
        <p className="mt-4 flex max-w-3xl items-start gap-2 rounded-lg border-2 border-amber-700 bg-amber-50 p-3 text-amber-950">
          <Icon name="alert" className="mt-1" />
          <span className="min-w-0 break-words">
            <strong>Written by AI from the original text. It is not legally reviewed, even after
            the result is released.</strong> Small details are left out, and it can contain
            mistakes. Do not rely on it. Check each chapter against the original text below it.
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
                    <p className="mb-3 rounded-lg border-2 border-amber-700 bg-amber-50 p-3 text-sm text-amber-950">
                      The app could not tell this part as a story safely, so this is the original text.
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

function Reader({ jobId, draft, onBack }: {
  jobId: string; draft: boolean; onBack: () => void;
}) {
  const [result, setResult] = useState<Result | null>(null);
  const [view, setView] = useState<"story" | "full" | "component">("story");
  const [error, setError] = useState("");

  useEffect(() => {
    window.scrollTo(0, 0);
    api<Result>(`/jobs/${jobId}/${draft ? "draft" : "result"}`)
      .then(setResult).catch((e) => setError(message(e)));
  }, [jobId, draft]);

  return (
    <section className="panel">
      <button className="btn mb-5" onClick={onBack}>Back to my documents</button>
      <Problem text={error} />
      {!result && !error && <Loading text="Opening the judgment…" />}
      {result && (
        <>
          <Heading title={result.title}>
            {draft ? "Unreviewed draft" : `Reviewed by ${result.reviewer}.`}
          </Heading>
          {draft && (
            <p role="note"
              className="mb-4 rounded-lg border-4 border-amber-700 bg-amber-50 p-4 text-amber-950">
              <strong>This draft has not been legally reviewed and can contain legal mistakes.</strong>{" "}
              Do not share it or rely on it. Always check the original text. Downloads become
              available after the result is reviewed and released.
            </p>
          )}
          <Summary result={result} />
          <RateResult jobId={jobId} />
          <LegalWords words={result.glossary} />
          {!draft && (
            <div className="mb-4 flex flex-wrap gap-2">
              {["pdf", "docx", "txt", "json"].map((f) => (
                <a key={f} className="btn" href={`/api/v1/jobs/${jobId}/export?format=${f}`}>
                  Download {f.toUpperCase()}
                </a>
              ))}
            </div>
          )}
          <div role="group" aria-label="Choose a view" className="mb-6 flex flex-wrap gap-3">
            {([["story", "SIMPLIFIED version", "spark"], ["full", "Full judgment", "book"],
              ["component", "By component", "folder"]] as const)
              .map(([id, name, icon]) => (
                <button key={id} aria-pressed={view === id} onClick={() => setView(id)}
                  className={`btn ${view === id ? "btn-main" : ""}`}>
                  <Icon name={icon} />{name}
                </button>
              ))}
          </div>
          <div key={view} className="panel">
            {view === "story" && <StoryView jobId={jobId} />}
            {view === "full" && <FullJudgment units={result.units} draft={draft} />}
            {view === "component" && <ByComponent units={result.units} draft={draft} />}
          </div>
        </>
      )}
    </section>
  );
}

function Documents({ onReview }: { onReview: () => void }) {
  const [docs, setDocs] = useState<Doc[] | null>(null);
  const [open, setOpen] = useState<{ id: string; draft: boolean } | null>(null);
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

  if (open) return <Reader jobId={open.id} draft={open.draft} onBack={() => setOpen(null)} />;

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
              {job?.status === "REVIEW_REQUIRED" && (
                <p className="mt-3 max-w-3xl">
                  Simplifying is finished: all {job.total_units} parts are done. You can read the
                  unreviewed draft now. A reviewer must compare every part with the original and
                  release the result before you can download it.
                </p>
              )}
              <Problem text={job?.error ?? ""} />
              <div className="mt-4 flex flex-wrap gap-3">
                {job?.status === "REVIEW_REQUIRED" && (
                  <>
                    <button className="btn btn-main"
                      onClick={() => setOpen({ id: job.id, draft: true })}>Read draft</button>
                    <button className="btn" onClick={onReview}>Go to Review</button>
                  </>
                )}
                {job?.status === "RELEASED" && (
                  <button className="btn btn-main"
                    onClick={() => setOpen({ id: job.id, draft: false })}>Read</button>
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

function Statutes() {
  const [act, setAct] = useState("IPC");
  const [section, setSection] = useState("");
  const [found, setFound] = useState<Statute | null>(null);
  const [error, setError] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setFound(null);
    try {
      setFound(await api<Statute>(
        `/statutes?act=${act}&section=${encodeURIComponent(section)}`));
    } catch (e) {
      setError(message(e));
    }
  }

  return (
    <section>
      <Banner title="Find a section" scene="lawbook">
        Look up a section in 17 Acts and see what it became in the new criminal laws. Most text
        comes from an unofficial website, so check India Code before relying on it.
      </Banner>
      <form onSubmit={submit} className="mb-4 flex flex-wrap items-end gap-2">
        <label>
          Act
          <select className="field mt-1" value={act} onChange={(e) => setAct(e.target.value)}>
            {ACTS.map((a) => <option key={a}>{a}</option>)}
          </select>
        </label>
        <label>
          Section
          <input className="field mt-1" required maxLength={20} value={section}
            onChange={(e) => setSection(e.target.value)} />
        </label>
        <button className="btn btn-main">Find</button>
      </form>
      <Problem text={error} />
      {found && (
        <article className="card sheet panel max-w-4xl">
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
      )}
    </section>
  );
}

function ReviewUnit({ unit, locked, decide }: {
  unit: Unit; locked: boolean;
  decide: (ordinal: number, action: string, rationale: string, text?: string) => Promise<void>;
}) {
  const [text, setText] = useState(unit.final);
  const [why, setWhy] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function save(action: string) {
    setBusy(true);
    setError("");
    try {
      await decide(unit.ordinal, action, why, action === "EDIT" ? text : undefined);
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="card">
      <UnitText unit={unit} />
      <p className="mt-3 text-sm">
        Automatic result: <strong>{unit.disposition}</strong>.{" "}
        {unit.decision ? `Decision: ${unit.decision} by ${unit.decided_by}.` : "No decision yet."}
      </p>
      {!!unit.reasons?.length && (
        <ul className="mt-1 list-disc pl-5 text-sm text-amber-900">
          {unit.reasons.map((r) => <li key={r}>{r}</li>)}
        </ul>
      )}
      {!!unit.attempts?.length && (
        <details className="mt-2 text-sm">
          <summary className="cursor-pointer">Model attempts ({unit.attempts.length})</summary>
          {unit.attempts.map((a) => (
            <p key={a.attempt} className="mt-1 break-words">
              {a.verdict}: {a.candidate ?? "No text"} {a.problems.join(" ")}
            </p>
          ))}
        </details>
      )}
      {!locked && (
        <details className="mt-3">
          <summary className="cursor-pointer font-bold">Make a decision</summary>
          <label className="mt-2 block text-sm">
            Plain-English text
            <textarea className="field mt-1 min-h-24" value={text}
              onChange={(e) => setText(e.target.value)} />
          </label>
          <label className="mt-2 block text-sm">
            Reason (required)
            <input className="field mt-1" value={why} onChange={(e) => setWhy(e.target.value)} />
          </label>
          <Problem text={error} />
          <div className="mt-3 flex flex-wrap gap-3 pb-1">
            <button className="btn" onClick={() => save("ACCEPT")}
              disabled={busy || why.trim().length < 3 || text !== unit.final}>
              Accept current text
            </button>
            <button className="btn" onClick={() => save("EDIT")}
              disabled={busy || why.trim().length < 3 || text === unit.final}>Save edit</button>
            <button className="btn" onClick={() => save("KEEP_ORIGINAL")}
              disabled={busy || why.trim().length < 3}>Use original</button>
          </div>
        </details>
      )}
    </li>
  );
}

function Review() {
  const [token, setToken] = useState("");
  const [name, setName] = useState("");
  const [queue, setQueue] = useState<Job[] | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [onlyPending, setOnlyPending] = useState(false);
  const [faithful, setFaithful] = useState<number | null>(null);
  const [ratingNote, setRatingNote] = useState("");
  const [error, setError] = useState("");
  const headers = { "X-Reviewer-Token": token };

  async function attempt(action: () => Promise<void>) {
    setError("");
    try {
      await action();
    } catch (e) {
      setError(message(e));
    }
  }

  const loadQueue = () => attempt(async () => {
    setQueue(await api<Job[]>("/reviews", { headers }));
    setResult(null);
  });
  const openJob = (id: string) => attempt(async () => {
    setConfirmed(false);
    setOnlyPending(false);
    setFaithful(null);
    setRatingNote("");
    setResult(await api<Result>(`/reviews/${id}`, { headers }));
  });

  async function decide(ordinal: number, action: string, rationale: string, text?: string) {
    if (!result) return;
    const updated = await post<Unit>(`/reviews/${result.job.id}/units/${ordinal}`,
      { action, rationale, text, reviewer: name }, headers);
    setConfirmed(false);
    setResult((r) => r && {
      ...r, units: r.units.map((u) => (u.ordinal === ordinal ? updated : u)),
    });
  }

  if (queue === null) {
    return (
      <>
      <Banner title="Reviewer sign-in" scene="inspect">
        For qualified legal reviewers. The code appears in the window that started the app.
        It is not saved in this browser.
      </Banner>
      <form className="card max-w-xl space-y-4"
        onSubmit={(e) => { e.preventDefault(); void loadQueue(); }}>
        <label className="block">
          Your name
          <input className="field mt-1" required minLength={2} maxLength={120} value={name}
            onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="block">
          Reviewer code
          <input className="field mt-1" type="password" autoComplete="off" required
            value={token} onChange={(e) => setToken(e.target.value)} />
        </label>
        <Problem text={error} />
        <button className="btn btn-main">Continue</button>
      </form>
      </>
    );
  }

  if (!result) {
    return (
      <section>
        <Banner title="Waiting for review" scene="inspect" />
        <button className="btn mb-4" onClick={loadQueue}>Refresh</button>
        <Problem text={error} />
        {queue.length === 0 && <p>Nothing is waiting for review.</p>}
        <ul className="space-y-2">
          {queue.map((j) => (
            <li key={j.id} className="card flex flex-wrap items-center justify-between gap-3">
              <span className="min-w-0 flex-1 basis-72 break-words">
                {j.title} ({j.total_units} parts)
              </span>
              <button className="btn" onClick={() => openJob(j.id)}>Review</button>
            </li>
          ))}
        </ul>
      </section>
    );
  }

  const locked = result.job.status === "RELEASED";
  const isPending = (u: Unit) => u.disposition === "NEEDS_REVIEW" && !u.decision;
  const pending = result.units.filter(isPending).length;
  const required = result.units.filter((u) => u.disposition === "NEEDS_REVIEW").length;

  return (
    <section>
      <button className="btn mb-4" onClick={loadQueue}>Back to the review list</button>
      <Heading title={result.title}>
        Compare every part with the original. Passing the automatic checks does not prove that
        a rewrite is legally accurate.
      </Heading>
      <Summary result={result} />
      {!locked && (
        <div className="card mb-4">
          <p role="status" className="text-lg font-bold">
            {required - pending} of {required} required decisions made. {pending} left.
          </p>
          {required > 0 && (
            <progress className="mt-2" aria-label="Required decisions made"
              value={required - pending} max={required} />
          )}
          <label className="mt-2 flex items-start gap-2">
            <input type="checkbox" className="mt-1" checked={onlyPending}
              onChange={(e) => setOnlyPending(e.target.checked)} />
            Show only parts that still need a decision
          </label>
          <p className="mt-2 text-sm">
            Before release, turn this off and compare all {result.units.length} parts with the
            original. Parts that are not flagged can still be wrong.
          </p>
        </div>
      )}
      <ol className="space-y-3">
        {result.units.filter((u) => locked || !onlyPending || isPending(u)).map((u) => (
          // The key changes when the text does, which resets the edit box.
          <ReviewUnit key={`${u.ordinal}-${u.final}`} unit={u} locked={locked} decide={decide} />
        ))}
      </ol>
      <div data-tone="green" className="card mt-4">
        <RatingPicker label="How well does it keep the legal meaning? (optional)"
          value={faithful} onChange={setFaithful} low="Poorly" high="Fully" />
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <button className="btn" disabled={faithful === null}
            onClick={() => attempt(async () => {
              await post(`/reviews/${result.job.id}/rating`, { score: faithful, reviewer: name }, headers);
              setRatingNote(`Saved: ${faithful} out of 5.`);
            })}>Save rating</button>
          <span role="status" className="text-sm">{ratingNote}</span>
        </div>
      </div>
      <div className="card mt-4">
        {locked ? <p>This result has been released and can no longer be changed.</p> : (
          <>
            <p>{pending ? `${pending} part(s) still need a decision.` : "All required decisions are made."}</p>
            <label className="my-3 flex items-start gap-2">
              <input type="checkbox" className="mt-1" checked={confirmed}
                onChange={(e) => setConfirmed(e.target.checked)} />
              I compared every part of this document with the original.
            </label>
            <button className="btn btn-main" disabled={!confirmed || pending > 0}
              onClick={() => attempt(async () => {
                await post(`/reviews/${result.job.id}/release`,
                  { reviewer: name, confirm_full_review: true }, headers);
                await openJob(result.job.id);
              })}>Release result</button>
          </>
        )}
        <Problem text={error} />
      </div>
    </section>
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
          <p className="mx-auto max-w-6xl px-4 py-2.5 font-semibold">
            This is for general understanding only. It is not legal advice and does not replace
            the original judgment.
          </p>
        </div>
      </header>
      <main key={tab} className="panel mx-auto max-w-6xl px-4 py-8">
        {tab === "Simplify" && <Simplify onStarted={showDocuments} />}
        {tab === "Library" && <Library onStarted={showDocuments} />}
        {tab === "My documents" && <Documents onReview={() => go("Review")} />}
        {tab === "Statutes" && <Statutes />}
        {tab === "Dictionary" && <Dictionary />}
        {tab === "Review" && <Review />}
      </main>
    </div>
  );
}
