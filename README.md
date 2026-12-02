# JurisSimplify

Rewrites Indian court judgments in plain English, one sentence at a time, and
shows each rewrite beside the original. It runs on one computer with a free
local model.

**This is a local pilot. It is not ready for public use and does not give legal
advice.** Passing the automatic checks means that no known problem was found. It
does not prove that a rewrite is legally accurate.

## Start

1. Open Ollama. The app uses the `qwen3:4b` model.
2. Double-click `start.cmd`.
3. Open http://127.0.0.1:8000
4. To review results, open the **Review** tab and enter the reviewer code shown
   in the start window. The code changes each time the app starts.

Press Ctrl+C in the start window to stop the app. An interrupted job continues
the next time you start it. Only run one copy at a time.

## How it works

1. Reads a PDF, pasted text or a judgment from the library. If a PDF page has
   little or no text, the whole file is refused so that no page is skipped.
2. Splits the text into sentences and gives each one a role: Operative,
   Deontic, Statutory, Issue, Reasoning or Fact (in that order of priority).
3. Looks up a cited section only when the sentence names exactly one Act.
4. Asks the model to rewrite the sentence, then compares citations, amounts,
   dates, deadlines, parties, duties, conditions, negatives, outcomes and who
   said what.
5. If a rewrite fails, tries once more. If that fails too, keeps the original.
6. Holds the result until a reviewer decides every flagged part, confirms that
   they compared the whole document, and releases it. Edits that fail a
   critical check cannot be saved.
   Until then, the document's owner can read a labelled draft but cannot
   download it. The owner chose this on 1 December 2026. It differs from the
   original design (`02_HLD.md`), so reconsider it before any public launch.

## Data problems to fix

| Data | Problem | What the app does |
|---|---|---|
| IPC to BNS mappings (533) | Most old section numbers are missing, and some of the others are on the wrong row | Blocks all of them |
| CrPC and IEA mappings (743) | Titles were compared, but no lawyer has reviewed them | Hides them until their state is `REVIEWED` (there is no screen for this yet) |
| Statutes (3,696) | From an unofficial website. The paper says 3,502. Some sections are missing, such as CrPC 24, 164A, 357C and 436A | Labels them as not legally reviewed, and gives the model only their titles |
| CPC 9A and 35-A | State amendments that were listed as national sections | Leaves them out |
| Cue words | The expert-reviewed list was not found. `Indian_Legal_Cue_Words_Research_Lexicon.xlsx` says its 1,393 added entries are not lawyer-validated, and the other 31 come from a "prior discussion" | Uses the provisional rules in `backend/resources/cue_words.yaml` first. If none match, 627 workbook phrases can suggest a role and 630 are only hints that always need review. The other 167 are not used. Operative or Deontic roles suggested by the workbook always need review |
| Legal dictionary and human ratings | Not found (`jargon_lexicon.txt` is empty) | Does not use them |
| Judgment PDFs (48,294) | 1,429 are empty, 1,178 are marked as another language and 907 have no matching CSV row. Some have scanned pages or are over 100 pages. Most JUDIS files have 4 extra bytes before the PDF | Lists 44,780 for search, but **not all of them can be opened**: 55 of 60 in a random sample could be read. Removes the 4 bytes only if they match the file's length exactly. The PDFs stay in their original folder, so moving it stops them opening. Headnotes are not yet separated from judgments |
| Judgment text (10,000) | Supreme Court only, 1950 to 1993. Some case IDs repeat. Some names were changed, such as "Section K. Hirajee" | Keeps every judgment, and only treats "Section" as a citation when a number follows it |

Check that you have the right to publish the judgments and statute text before
making this app public.

## Not built yet

- Public hosting, user accounts, rate limits, malware scanning and isolated PDF
  processing
- URL input, OCR for scanned pages, and choosing only some pages or paragraphs
- The legal dictionary, and screens for reviewing mappings and statutes
- C1/C2/C3 experiments, the evaluation benchmark and the research dashboard
- Notes, bookmarks, and views of rights, duties and decisions
- Testing on PostgreSQL, vector search (pgvector), Docker and monitoring
- Checks for legal meaning. The rules find known patterns only. They can miss
  errors such as two people's duties being swapped.

The app uses SQLite by default. `DATABASE_URL` can select PostgreSQL, but this
has not been tested. Jobs use a database queue instead of Celery, which does not
officially support Windows.

Reading grades use this project's own fixed formula (`fkgl-1`). Do not compare
them with the paper's scores.

## Privacy

- The app only accepts connections from this computer, and judgment text is sent
  only to Ollama. If you change `JURIS_OLLAMA_URL`, text goes to that address.
- The database is in `%LOCALAPPDATA%\JurisSimplify`, outside OneDrive. **It is
  not encrypted or backed up by this app.**
- Documents are linked to a browser cookie. Clearing it loses access to them but
  does not delete them.
- A reviewer can see every document waiting for review, as well as released
  results. Reviewers type their own names, so the app does not verify who they
  are.

## Development

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests     # run the tests
.\.venv\Scripts\python.exe -m app.demo         # try the model on sample text

cd ..\frontend
npm.cmd run build                              # rebuild the website after changes
```

`backend/requirements.txt` lists the exact versions to rebuild the Python
environment. To test every screen in a real browser (about four minutes, with
Ollama open), see the top of `e2e/run_ui.py`. It works on a copy of the database.

To load the data into an empty database, run these from `backend`:

```powershell
.\.venv\Scripts\python.exe -m app.kb "<folder containing the two workbooks>"
.\.venv\Scripts\python.exe -m app.ingest "<path to data12.json>"
.\.venv\Scripts\python.exe -m app.pdf_library "<judgments.csv>" "<folder of PDFs>"
```

These three imports stop without changing anything if the data is already loaded.

To replace the research cue list, run the command below. It overwrites
`backend/resources/cue_lexicon.json`. Restart the app afterwards.

```powershell
.\.venv\Scripts\python.exe -m app.lexicon "<cue workbook.xlsx>"
```

The workbook's 39 example sentences are synthetic, and some rules were written
after looking at them. Do not report that score as accuracy on real judgments.
