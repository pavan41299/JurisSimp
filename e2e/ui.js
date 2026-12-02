// Drives the real website in Edge. Run by run_ui.py against a copy of the database.
const { chromium } = require('playwright-core');
const path = require('path');
const fs = require('fs');
// There is no default address, so this can never run on the real app by accident.
const { OUT, BASE } = process.env;
if (!OUT || !BASE || new URL(BASE).port === '8000') {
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
      && await page.getByText('talk to a lawyer').first().isVisible() && await page.getByRole('button', { name: 'Pause the quotes' }).isVisible());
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
    await doc().getByText('Ready to read').waitFor({ timeout: 240000 });
    ok('job goes straight to "Ready to read" with no review', true);
    ok('Read button appears when done', await doc().getByRole('button', { name: 'Read', exact: true }).count() === 1);
    ok('no Review tab or review wording', await page.getByRole('navigation').getByRole('button', { name: 'Review' }).count() === 0
      && !(await doc().innerText()).toLowerCase().includes('review'));
    await shot('03-documents-ready');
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
    const boxes = main.getByRole('list', { name: 'Acts' }).getByRole('button');
    await boxes.first().waitFor({ timeout: 15000 });
    ok('17 Acts shown as boxes', await boxes.count() === 17, await boxes.count());
    const actBox = code => boxes.filter({ has: page.getByText(code, { exact: true }) });
    const ipcBox = actBox('IPC');
    const box = await boxes.last().boundingBox();
    ok('all 17 Act boxes fit on one screen', box && box.y + box.height <= 900, JSON.stringify(box));
    ok('each box says what the Act deals with', (await ipcBox.innerText()).includes('crimes and punishments'));
    await ipcBox.click();
    const pick = main.getByLabel(/Choose a section/);
    await pick.waitFor({ timeout: 15000 });
    ok('clicking an Act shows its section list', (await pick.locator('option').count()) > 500);
    await shot('05-acts');
    await axe('Acts and sections');
    await pick.selectOption('420');
    const art = main.locator('article');
    await art.filter({ hasText: 'Section 420' }).waitFor({ timeout: 15000 });
    const t = await art.innerText();
    ok('choosing IPC 420 shows the cheating section', t.includes('Cheating and dishonestly inducing delivery of property'));
    ok('section shows its source', t.includes('Source:'));
    ok('IPC 420 shows BNS 318(4)', t.includes('BNS 318(4)'), t.slice(0, 200));
    await shot('05-statute');
    await axe('Statute section');
    await actBox('CrPC').click();
    await main.getByLabel(/Choose a section/).selectOption('161');
    await art.filter({ hasText: 'Section 161' }).waitFor({ timeout: 15000 });
    ok('CrPC 161 shows BNSS 180', (await art.innerText()).includes('BNSS 180'));
    await actBox('CPC').click();
    const cpc = main.getByLabel(/Choose a section/);
    await cpc.waitFor({ timeout: 15000 });
    ok('CPC 9A is labelled Maharashtra only', (await cpc.locator('option[value="9A"]').innerText()).includes('Maharashtra only'));
  });

  let jobId = null;
  await step('reader', async () => {
    await tab('My documents').click();
    await doc().getByText('Ready to read').waitFor({ timeout: 15000 });
    await doc().getByRole('button', { name: 'Read', exact: true }).click();
    await main.getByRole('heading', { name: TITLE }).waitFor({ timeout: 15000 });
    ok('Full summary opens first', await main.getByRole('button', { name: 'Full summary', exact: true }).getAttribute('aria-pressed') === 'true');
    await main.getByRole('button', { name: 'Full judgment' }).click();
    await main.getByText('Full simplified judgment').waitFor({ timeout: 15000 });
    const full = await main.innerText();
    ok('full judgment is one block', full.includes('Full simplified judgment') && await main.locator('article [data-part]').count() === 2);
    ok('reader says it is not checked by a person, and shows grades', full.includes('Nobody has checked it') && full.includes('Reading grade'));
    ok('full judgment keeps amount and duty', /must pay Rs\.? ?500|shall pay Rs\. 500/.test(full), full.slice(0, 300));
    await main.getByRole('button', { name: 'By component' }).click();
    const t = await main.innerText();
    ok('reader shows original beside plain English', t.includes('The accused shall pay Rs. 500 within two weeks.'));
    ok('reader hides internal details', !t.includes('Model attempts') && !t.includes('NEEDS_REVIEW'));
    await main.getByRole('group', { name: 'How easy was this to understand?' }).getByText('4', { exact: true }).click();
    await main.getByRole('button', { name: 'Save rating' }).click();
    await main.getByText('Your rating: 4 out of 5.').waitFor({ timeout: 15000 });
    ok('reader can save a rating', true);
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
      const sig = { pdf: b.slice(0, 4).toString() === '%PDF', docx: b.slice(0, 2).toString() === 'PK', txt: b.toString().includes('not legal advice') && b.toString().includes('Not checked by a person'), json: (() => { try { const j = JSON.parse(b); return j.units.length === 2 && !!j.finished_at; } catch { return false; } })() }[fmt];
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
    for (const t of ['Simplify', 'Library', 'My documents', 'Statutes', 'Dictionary']) {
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
    await row.getByText('Ready to read').waitFor({ timeout: 330000 });
    const draft = await (await page.request.get(`${BASE}/api/v1/jobs/${j.id}/result`)).json();
    const disp = {};
    draft.units.forEach(u => disp[u.disposition] = (disp[u.disposition] || 0) + 1);
    ok('JUDIS PDF job finishes all parts', draft.units.length === draft.job.total_units, JSON.stringify(disp));
    ok('every part has a page number', draft.units.every(u => u.page >= 1));
    fs.writeFileSync(path.join(OUT, 'judis_result.json'), JSON.stringify(draft, null, 1));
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
