// Drives the real website in Edge. Run by run_ui.py against a copy of the database.
const { chromium } = require('playwright-core');
const path = require('path');
const fs = require('fs');
// There is no default address, so this can never run on the real app by accident.
const { OUT, TOKEN, BASE } = process.env;
if (!OUT || !TOKEN || !BASE || new URL(BASE).port === '8000') {
  console.error('FATAL Start this test with run_ui.py. It must not use the real app on port 8000.');
  process.exit(2);
}
const PDF_ID = process.env.PDF_ID;
const results = [];
function ok(name, cond, detail = '') {
  results.push({ status: cond ? 'PASS' : 'FAIL', name, detail: String(detail).slice(0, 300) });
  console.log(cond ? 'PASS' : 'FAIL', '|', name, detail ? '| ' + String(detail).slice(0, 300) : '');
}
async function step(name, fn) {
  try { await fn(); } catch (e) { ok(name + ' (crashed)', false, e.message.split('\n')[0]); }
}

(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const page = await ctx.newPage();
  const consoleErrors = [], serverErrors = [];
  page.on('console', m => { if (m.type() === 'error') consoleErrors.push(m.text()); });
  page.on('pageerror', e => consoleErrors.push('PAGE ERROR ' + e.message));
  page.on('response', r => { if (r.status() >= 500) serverErrors.push(r.status() + ' ' + r.url()); });
  const main = page.locator('main');
  const tab = name => page.getByRole('navigation').getByRole('button', { name, exact: true });
  const shot = n => page.screenshot({ path: path.join(OUT, n + '.png'), fullPage: true });
  const alertText = async () => (await main.getByRole('alert').first().textContent({ timeout: 15000 })) || '';
  const axeResults = {};
  async function axe(label) {
    // Wait for one-off animations to finish, so colours are checked at full strength.
    await page.evaluate(() => Promise.all(document.getAnimations()
      .filter(a => a.effect.getComputedTiming().iterations !== Infinity).map(a => a.finished.catch(() => {}))));
    await page.addScriptTag({ path: require.resolve('axe-core/axe.min.js') });
    const r = await page.evaluate(async () => {
      const x = await window.axe.run(document, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21aa'] });
      return x.violations.map(v => `${v.id} (${v.impact}, ${v.nodes.length}): ${v.nodes[0].html.slice(0, 120)}`);
    });
    axeResults[label] = r;
    ok(`accessibility scan: ${label}`, r.length === 0, r.join(' ;; '));
  }
  const TITLE = 'UI test case';
  const doc = () => main.locator('li.card').filter({ hasText: TITLE });

  await step('home', async () => {
    const r = await page.goto(BASE);
    ok('home page loads', r.status() === 200);
    ok('title and disclaimer shown', await page.getByRole('heading', { name: 'JurisSimplify' }).isVisible()
      && await page.getByText('It is not legal advice').isVisible());
    ok('all five tabs present', await page.getByRole('navigation').getByRole('button').count() === 5);
    await page.keyboard.press('Tab');
    ok('keyboard focus reaches the first tab', await page.evaluate(() => document.activeElement.textContent) === 'Simplify');
    await shot('01-home');
    await axe('Simplify');
  });

  await step('simplify', async () => {
    const submit = main.getByRole('button', { name: 'Simplify' });
    ok('Simplify button disabled when nothing entered', await submit.isDisabled());
    await main.locator('input[type=file]').setInputFiles({ name: 'bad.pdf', mimeType: 'application/pdf', buffer: Buffer.from('this is not a pdf') });
    ok('text box hidden once a file is chosen', await main.locator('textarea').count() === 0);
    await submit.click();
    const a = await alertText();
    ok('bad PDF shows a clear error', a.includes('not a PDF'), a);
    await shot('02-bad-pdf');
    await main.locator('input[type=file]').setInputFiles([]);
    await main.getByLabel('Title (optional)').fill(TITLE);
    await main.getByLabel('Or paste the text').fill('यह निर्णय हिंदी में लिखा गया है और इसे सरल बनाना है।');
    await submit.click();
    const h = await alertText();
    ok('non-English text shows a clear error', h.includes('English'), h);
    await main.getByLabel('Or paste the text').fill('The accused shall pay Rs. 500 within two weeks. We allow the appeal.');
    await submit.click();
    await main.getByRole('heading', { name: 'My documents' }).waitFor({ timeout: 15000 });
    ok('after submitting, My documents opens', true);
    await doc().waitFor({ timeout: 10000 });
    await doc().getByText('Waiting for review').waitFor({ timeout: 240000 });
    ok('job reaches "Waiting for review"', true);
    ok('no Read button before release', await doc().getByRole('button', { name: 'Read', exact: true }).count() === 0);
    await shot('03-documents-waiting');
    await axe('My documents');
  });

  await step('library', async () => {
    await tab('Library').click();
    await main.locator('li.card').first().waitFor({ timeout: 15000 });
    ok('PDF collection lists 25 judgments', await main.locator('li.card').count() === 25);
    ok('Previous disabled on first page', await main.getByRole('button', { name: 'Previous' }).isDisabled());
    const first = await main.locator('li.card p').first().textContent();
    await main.getByRole('button', { name: 'Next' }).click();
    await page.waitForFunction(f => document.querySelector('main li.card p')?.textContent !== f, first, { timeout: 15000 });
    ok('Next shows a different page', true);
    await main.getByLabel('Search').fill('naveen jindal');
    await main.getByRole('button', { name: 'Search', exact: true }).click();
    await main.locator('li.card').filter({ hasText: 'NAVEEN JINDAL' }).first().waitFor({ timeout: 15000 });
    ok('PDF search finds a case by name', true, await main.locator('li.card').first().innerText());
    await shot('04-library-pdf');
    await axe('Library');
    await main.getByLabel('Collection').selectOption('text');
    await main.getByLabel('Search').fill('sukh deo narain');
    await main.getByRole('button', { name: 'Search', exact: true }).click();
    await main.locator('li.card').filter({ hasText: 'SUKH DEO NARAIN' }).first().waitFor({ timeout: 15000 });
    ok('text search finds a case by name', true);
    await main.getByLabel('Search').fill('INSC 124');
    await main.getByRole('button', { name: 'Search', exact: true }).click();
    await main.locator('li.card').filter({ hasText: 'INSC 124' }).first().waitFor({ timeout: 15000 });
    ok('text search finds a case by citation', true);
    await main.getByLabel('Search').fill('zzzzqqqq');
    await main.getByRole('button', { name: 'Search', exact: true }).click();
    await main.getByText('No judgments to show.').waitFor({ timeout: 15000 });
    ok('empty search shows a message', true);
  });

  await step('statutes', async () => {
    await tab('Statutes').click();
    await main.getByLabel('Act').selectOption('IPC');
    await main.getByLabel('Section').fill('420');
    await main.getByRole('button', { name: 'Find' }).click();
    const art = main.locator('article');
    await art.waitFor({ timeout: 15000 });
    const t = await art.innerText();
    ok('IPC 420 shows the cheating section', t.includes('Cheating and dishonestly inducing delivery of property'));
    ok('section labelled as not legally reviewed', t.includes('Not legally reviewed'));
    ok('no IPC to BNS link is shown', t.includes('No legally reviewed link is available') && !/BNS \d/.test(t));
    await shot('05-statute');
    await axe('Statutes');
    await main.getByLabel('Act').selectOption('CrPC');
    await main.getByLabel('Section').fill('161');
    await main.getByRole('button', { name: 'Find' }).click();
    await art.filter({ hasText: 'Section 161' }).waitFor({ timeout: 15000 });
    ok('unreviewed CrPC to BNSS link is hidden', (await art.innerText()).includes('No legally reviewed link is available'));
    await main.getByLabel('Section').fill('9999');
    await main.getByRole('button', { name: 'Find' }).click();
    const a = await alertText();
    ok('missing section shows a clear error', a.includes('not in the statute data'), a);
  });

  let jobId = null;
  await step('review', async () => {
    await tab('Review').click();
    await main.getByLabel('Your name').fill('UI Test (automated)');
    await main.getByLabel('Reviewer code').fill('wrong-code');
    await main.getByRole('button', { name: 'Continue' }).click();
    const a = await alertText();
    ok('wrong reviewer code is refused', a.includes('valid reviewer token'), a);
    await shot('06-review-signin');
    await axe('Review sign-in');
    await main.getByLabel('Reviewer code').fill(TOKEN);
    await main.getByRole('button', { name: 'Continue' }).click();
    await main.getByRole('heading', { name: 'Waiting for review' }).waitFor({ timeout: 15000 });
    const row = main.locator('li.card').filter({ hasText: TITLE });
    ok('job appears in the review list', await row.count() === 1);
    await row.getByRole('button', { name: 'Review' }).click();
    const units = main.locator('ol > li');
    await units.first().waitFor({ timeout: 15000 });
    const n = await units.count();
    ok('review shows both parts', n === 2, n);
    const release = main.getByRole('button', { name: 'Release result' });
    ok('Release disabled before confirmation', await release.isDisabled());
    await shot('07-review-draft');
    await axe('Review draft');
    const u0 = units.nth(0);
    ok('part 1 keeps amount and duty', /must pay Rs\.? ?500|shall pay Rs\. 500/.test(await u0.innerText()), (await u0.innerText()).slice(0, 250));
    await u0.getByText('Make a decision').click();
    await u0.getByLabel('Plain-English text').fill('The accused may pay Rs. 500 within two weeks.');
    await u0.getByLabel('Reason (required)').fill('Testing an unsafe edit');
    await u0.getByRole('button', { name: 'Save edit' }).click();
    const e = (await u0.getByRole('alert').textContent({ timeout: 15000 })) || '';
    ok('unsafe edit ("shall" to "may") is refused', e.includes('important legal details') && e.includes('DEONTIC'), e);
    await shot('08-unsafe-edit');
    await u0.getByLabel('Plain-English text').fill('The accused must pay Rs. 500 within two weeks from now.');
    await u0.getByRole('button', { name: 'Save edit' }).click();
    await units.nth(0).getByText('Decision: EDIT by UI Test (automated)').waitFor({ timeout: 15000 });
    ok('safe edit is saved with the reviewer name', true);
    for (let i = 1; i < n; i++) {
      const u = units.nth(i), t = await u.innerText();
      if (!t.includes('No decision yet')) continue;
      await u.getByText('Make a decision').click();
      await u.getByLabel('Reason (required)').fill('Compared with the original');
      await u.getByRole('button', { name: t.includes('NEEDS_REVIEW') ? 'Use original' : 'Accept current text' }).click();
      await units.nth(i).getByText(/Decision: (ACCEPT|KEEP_ORIGINAL)/).waitFor({ timeout: 15000 });
    }
    ok('decisions recorded on every part', await main.getByText('All required decisions are made.').isVisible());
    ok('Release still disabled until the box is ticked', await release.isDisabled());
    await main.getByLabel('I compared every part of this document with the original.').check();
    await release.click();
    await main.getByText('has been released and can no longer be changed').waitFor({ timeout: 15000 });
    ok('result released and locked', await main.getByText('Make a decision').count() === 0);
    await shot('09-review-released');
  });

  await step('reader', async () => {
    await tab('My documents').click();
    await doc().getByText('Ready to read').waitFor({ timeout: 15000 });
    await doc().getByRole('button', { name: 'Read', exact: true }).click();
    await main.getByRole('heading', { name: TITLE }).waitFor({ timeout: 15000 });
    ok('SIMPLIFIED version opens first', await main.getByRole('button', { name: 'SIMPLIFIED version' }).getAttribute('aria-pressed') === 'true');
    await main.getByRole('button', { name: 'Full judgment' }).click();
    await main.getByText('Full simplified judgment').waitFor({ timeout: 15000 });
    const full = await main.innerText();
    ok('full judgment is one block', full.includes('Full simplified judgment') && await main.locator('article [data-part]').count() === 2);
    ok('reader shows reviewer, grades and the edited text', full.includes('Reviewed by UI Test (automated)') && full.includes('Reading grade')
      && full.includes('The accused must pay Rs. 500 within two weeks from now.'));
    await main.getByRole('button', { name: 'By component' }).click();
    const t = await main.innerText();
    ok('reader shows original beside plain English', t.includes('The accused shall pay Rs. 500 within two weeks.'));
    ok('reader hides internal review details', !t.includes('Model attempts') && !t.includes('NEEDS_REVIEW'));
    await shot('10-reader');
    await axe('Reader');
    await main.getByRole('group', { name: 'Show a component' }).getByRole('button', { name: "Court's orders" }).click();
    const shown = await main.locator('ol > li').count();
    ok('role filter narrows the list', shown === 1 && (await main.locator('ol > li').innerText()).includes('appeal'), shown);
    const links = await main.locator('a.btn').evaluateAll(a => a.map(x => x.getAttribute('href')));
    ok('four download links', links.length === 4, links.join(' '));
    jobId = links[0].split('/')[4];
    for (const l of links) {
      const r = await page.request.get(BASE + l);
      const b = await r.body();
      const fmt = l.split('=')[1];
      const sig = { pdf: b.slice(0, 4).toString() === '%PDF', docx: b.slice(0, 2).toString() === 'PK', txt: b.toString().includes('not legal advice') && b.toString().includes('must pay Rs. 500'), json: (() => { try { const j = JSON.parse(b); return j.units.length === 2 && j.reviewer === 'UI Test (automated)'; } catch { return false; } })() }[fmt];
      ok(`download ${fmt} is valid`, r.status() === 200 && sig, `${r.status()} ${b.length} bytes`);
      fs.writeFileSync(path.join(OUT, `export.${fmt}`), b);
    }
    await main.getByRole('button', { name: 'Back to my documents' }).click();
    await doc().waitFor({ timeout: 15000 });
  });

  await step('isolation', async () => {
    const other = await browser.newContext();
    const p2 = await other.newPage();
    await p2.goto(BASE);
    await p2.getByRole('navigation').getByRole('button', { name: 'My documents' }).click();
    await p2.getByText('You have no documents yet.').waitFor({ timeout: 15000 });
    ok('a second browser sees none of these documents', true);
    const r = await p2.request.get(`${BASE}/api/v1/jobs/${jobId}/result`);
    ok('a second browser cannot open the result by its ID', r.status() === 404, r.status());
    await other.close();
  });

  await step('mobile', async () => {
    await page.setViewportSize({ width: 390, height: 844 });
    for (const t of ['Simplify', 'Library', 'My documents', 'Statutes', 'Review']) {
      await tab(t).click();
      await page.waitForTimeout(700);
      const over = await page.evaluate(() => document.scrollingElement.scrollWidth - window.innerWidth);
      ok(`phone width: ${t} has no sideways scroll`, over <= 1, `overflow ${over}px`);
      await shot('m-' + t.replace(' ', '-').toLowerCase());
    }
    await tab('My documents').click();
    await doc().getByRole('button', { name: 'Read', exact: true }).click();
    await main.getByRole('heading', { name: TITLE }).waitFor({ timeout: 15000 });
    const over = await page.evaluate(() => document.scrollingElement.scrollWidth - window.innerWidth);
    ok('phone width: reader has no sideways scroll', over <= 1, `overflow ${over}px`);
    await shot('m-reader');
    await main.getByRole('button', { name: 'Back to my documents' }).click();
    await page.setViewportSize({ width: 1280, height: 900 });
  });

  await step('judis pdf', async () => {
    const d = await page.request.post(`${BASE}/api/v1/documents/pdf-library/${PDF_ID}`);
    ok('JUDIS PDF opens from the library', d.status() === 201, d.status());
    const dj = await d.json();
    const j = await (await page.request.post(`${BASE}/api/v1/jobs`, { data: { document_id: dj.id } })).json();
    await tab('My documents').click();
    const row = main.locator('li.card').filter({ hasText: dj.title }).first();
    await row.getByText(/Simplifying: \d+ of \d+ parts done/).waitFor({ timeout: 60000 });
    ok('progress text and bar shown while running', await row.locator('progress').count() === 1, await row.innerText());
    await shot('11-progress');
    await row.getByText('Waiting for review').waitFor({ timeout: 330000 });
    const draft = await (await page.request.get(`${BASE}/api/v1/reviews/${j.id}`, { headers: { 'X-Reviewer-Token': TOKEN } })).json();
    const disp = {};
    draft.units.forEach(u => disp[u.disposition] = (disp[u.disposition] || 0) + 1);
    ok('JUDIS PDF job finishes all parts', draft.units.length === draft.job.total_units, JSON.stringify(disp));
    ok('every part has a page number', draft.units.every(u => u.page >= 1));
    fs.writeFileSync(path.join(OUT, 'judis_draft.json'), JSON.stringify(draft, null, 1));
  });

  await step('delete', async () => {
    await tab('My documents').click();
    await doc().waitFor({ timeout: 15000 });
    page.once('dialog', d => d.dismiss());
    await doc().getByRole('button', { name: 'Delete' }).click();
    await page.waitForTimeout(800);
    ok('cancelling the delete prompt keeps the document', await doc().count() === 1);
    page.once('dialog', d => d.accept());
    await doc().getByRole('button', { name: 'Delete' }).click();
    await doc().waitFor({ state: 'detached', timeout: 15000 });
    ok('confirming deletes the document', true);
    const r = await page.request.get(`${BASE}/api/v1/jobs/${jobId}/result`);
    ok('deleted result is gone', r.status() === 404, r.status());
  });

  ok('no server errors (5xx)', serverErrors.length === 0, serverErrors.join(' ; '));
  const unexpected = consoleErrors.filter(e => !/status of (403|404|409|422)/.test(e));
  ok('no unexpected browser console errors', unexpected.length === 0, unexpected.join(' ; '));
  fs.writeFileSync(path.join(OUT, 'results.json'), JSON.stringify({ results, axeResults, consoleErrors }, null, 1));
  console.log(`\nTOTAL ${results.filter(r => r.status === 'PASS').length} passed, ${results.filter(r => r.status === 'FAIL').length} failed`);
  await browser.close();
  process.exit(results.some(r => r.status === 'FAIL') ? 1 : 0);
})().catch(e => { console.error('FATAL', e); process.exit(2); });
