// Checks the review guidance. Run by review_check.py on a copy of the database.
const { chromium } = require('playwright-core');
const path = require('path');
const { OUT, TOKEN, COOKIE, BASE, TITLE } = process.env;
const TOTAL = Number(process.env.TOTAL), REQUIRED = Number(process.env.REQUIRED);
let failed = 0, lastPage = null;
function ok(name, cond, detail = '') {
  if (!cond) failed++;
  console.log(cond ? 'PASS' : 'FAIL', '|', name, detail);
}

(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  await ctx.addCookies([{ name: 'juris_workspace', value: COOKIE, url: BASE }]);
  const page = lastPage = await ctx.newPage();
  const errors = [], outside = [];
  // Everything, including fonts and pictures, must come from the app itself.
  page.on('request', r => { if (!r.url().startsWith(BASE) && !/^(data|blob):/.test(r.url())) outside.push(r.url()); });
  // Wait for one-off animations to finish, so colours are checked at full strength.
  const settled = () => page.evaluate(() => Promise.all(document.getAnimations()
    .filter(a => a.effect.getComputedTiming().iterations !== Infinity).map(a => a.finished.catch(() => {}))));
  page.on('pageerror', e => errors.push(e.message));
  const main = page.locator('main');
  await page.goto(BASE);
  await page.getByRole('navigation').getByRole('button', { name: 'My documents', exact: true }).click();
  const card = main.locator('li.card').filter({ hasText: TITLE });
  await card.waitFor({ timeout: 15000 });
  ok('My documents explains what happens next', (await card.innerText()).includes(`all ${TOTAL} parts are done`));
  await settled();
  await page.screenshot({ path: path.join(OUT, 'documents.png') });

  await card.getByRole('button', { name: 'Read draft' }).click();
  await main.getByRole('heading', { name: TITLE }).waitFor({ timeout: 15000 });
  const clean = s => s.replace(/\s+/g, ' ').trim();
  async function scan(label) {
    await settled();
    await page.addScriptTag({ path: require.resolve('axe-core/axe.min.js') });
    const found = await page.evaluate(async () => (await window.axe.run(document, {
      runOnly: ['wcag2a', 'wcag2aa', 'wcag21aa'] })).violations.map(v => v.id));
    ok(`${label} passes the accessibility scan`, found.length === 0, found.join(', '));
    await page.setViewportSize({ width: 390, height: 844 });
    const extra = await page.evaluate(() => document.scrollingElement.scrollWidth - window.innerWidth);
    // Name the elements that stick out, so a failure says what to fix.
    const widest = extra > 1 ? await page.evaluate(() => [...document.querySelectorAll('main *')]
      .filter(e => e.getBoundingClientRect().right > window.innerWidth + 1)
      .map(e => `${e.tagName}.${String(e.className).slice(0, 60)} ${Math.round(e.getBoundingClientRect().right)}px: ${(e.textContent || '').trim().slice(0, 50)}`)
      .slice(-4).join(' || ')) : '';
    ok(`${label} has no sideways scroll at phone width`, extra <= 1, `${extra}px ${widest}`);
    await page.setViewportSize({ width: 1280, height: 900 });
  }

  // Compare the page with the saved draft, not just the number of parts.
  const docs = await (await page.request.get(`${BASE}/api/v1/documents`)).json();
  const jobId = docs.find(d => d.title === TITLE).job.id;
  const saved = (await (await page.request.get(`${BASE}/api/v1/jobs/${jobId}/draft`)).json()).units;
  // The SIMPLIFIED version opens first.
  const storyTab = main.getByRole('button', { name: 'SIMPLIFIED version', exact: true });
  ok('SIMPLIFIED version opens first', await storyTab.getAttribute('aria-pressed') === 'true');
  await main.getByRole('heading', { name: 'SIMPLIFIED version' }).waitFor({ timeout: 15000 });
  const storyData = await (await page.request.get(`${BASE}/api/v1/jobs/${jobId}/story`)).json();
  ok('SIMPLIFIED version says it is AI-written and not reviewed',
    (await main.innerText()).includes('It is not legally reviewed, even after'));
  if (storyData.status === 'READY') {
    const chapters = main.locator('ol > li article');
    ok('every chapter is shown', await chapters.count() === storyData.chapters.length, storyData.chapters.length);
    const covered = storyData.chapters.flatMap(c => Array.from({ length: c.last - c.first + 1 }, (_, i) => c.first + i));
    ok('chapters cover every part once, in order', covered.length === TOTAL && covered.every((x, i) => x === i));
    const shownText = await chapters.locator('p.text-lg').allTextContents();
    ok('chapter text matches the saved story', shownText.every((t, i) => clean(t) === clean(storyData.chapters[i].text)));
    ok('court orders are shown in their own words',
      await main.getByRole('heading', { name: 'What the court ordered, in its own words' }).isVisible());
  } else {
    ok('SIMPLIFIED version shows its progress or a create button',
      await main.getByRole('button', { name: /Create the SIMPLIFIED version|Try again/ }).count() === 1
      || /Writing chapter|Waiting to start/.test(await main.innerText()), storyData.status);
  }
  await settled();
  await page.screenshot({ path: path.join(OUT, 'story.png') });
  await scan('SIMPLIFIED version');
  await main.getByRole('button', { name: 'Full judgment' }).click();

  const block = main.locator('article');
  ok('full judgment is one block', await block.count() === 1
    && await main.getByRole('button', { name: 'Full judgment' }).getAttribute('aria-pressed') === 'true');
  const shown = await block.locator('[data-part]').evaluateAll(
    e => e.map(x => ({ id: Number(x.dataset.part), text: x.textContent })));
  ok('full judgment has every part once, in order', shown.length === TOTAL && shown.every((x, i) => x.id === i), shown.length);
  ok('full judgment wording matches the saved draft', shown.length === saved.length
    && shown.every((x, i) => clean(x.text) === clean(saved[i].final)));
  const marks = (await block.locator('mark:has([data-part])').evaluateAll(
    e => e.map(x => Number(x.querySelector('[data-part]').dataset.part)))).join();
  ok('full judgment highlights exactly the flagged parts',
    marks === saved.filter(u => u.disposition === 'NEEDS_REVIEW').map(u => u.ordinal).join());
  ok('full judgment has the draft warning', await main.getByRole('note').isVisible());
  ok('full judgment has no downloads', await main.getByText(/^Download /).count() === 0);
  await settled();
  await page.screenshot({ path: path.join(OUT, 'full.png') });
  await block.scrollIntoViewIfNeeded();
  await block.locator('p').nth(3).scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(OUT, 'full-text.png') });
  await scan('full judgment');

  await main.getByRole('button', { name: 'By component' }).click();
  const parts = main.locator('ol > li');
  ok('component view shows every part', await parts.count() === TOTAL, await parts.count());
  let grouped = true;
  for (const role of ['FACT', 'ISSUE', 'REASONING', 'STATUTORY', 'DEONTIC', 'OPERATIVE']) {
    const ids = (await main.locator(`[data-component="${role}"] ol > li`).evaluateAll(
      e => e.map(x => Number(x.querySelector('p').textContent.match(/Part (\d+)/)[1]) - 1))).join();
    if (ids !== saved.filter(u => u.role === role).map(u => u.ordinal).join()) grouped = false;
  }
  ok('every part is in its saved component, in order', grouped);
  const orders = saved.filter(u => u.role === 'OPERATIVE').length;
  const show = main.getByRole('group', { name: 'Show a component' });
  await show.getByRole('button', { name: "Court's orders" }).click();
  ok('a single component can be shown', await parts.count() === orders, orders);
  await settled();
  await page.screenshot({ path: path.join(OUT, 'component.png') });
  await show.getByRole('button', { name: /^All / }).click();
  ok('draft has a clear warning', (await main.getByRole('note').innerText()).includes('has not been legally reviewed'));
  ok('every part is labelled as a draft', await parts.getByText('Draft: not legally reviewed').count() === TOTAL);
  ok('every flagged part says it was flagged', await parts.getByText('This part was flagged for review:').count() === REQUIRED);
  ok('draft has no downloads', await main.getByText(/^Download /).count() === 0);
  ok('draft hides review details', !/Model attempts|Make a decision/.test(await main.innerText()));
  await scan('component view');
  await main.getByRole('button', { name: 'Back to my documents' }).click();

  await card.getByRole('button', { name: 'Go to Review' }).click();
  await main.getByLabel('Your name').fill('Automated test');
  await main.getByLabel('Reviewer code').fill(TOKEN);
  await main.getByRole('button', { name: 'Continue' }).click();
  ok('Go to Review opens the review sign-in', true);
  const opening = Date.now();
  await main.locator('li.card').filter({ hasText: TITLE }).getByRole('button', { name: 'Review' }).click();
  const units = main.locator('ol > li');
  await units.first().waitFor({ timeout: 15000 });
  const openMs = Date.now() - opening;
  ok('review opens within 5 seconds', openMs < 5000, `${openMs}ms`);
  ok('every part is shown at first', await units.count() === TOTAL, await units.count());
  const status = main.getByRole('status').filter({ hasText: 'required decisions' });
  ok('progress is shown', (await status.innerText()) === `0 of ${REQUIRED} required decisions made. ${REQUIRED} left.`, await status.innerText());

  const filter = main.getByLabel('Show only parts that still need a decision');
  await filter.check();
  ok('filter shows only undecided parts', await units.count() === REQUIRED, await units.count());
  await settled();
  await page.screenshot({ path: path.join(OUT, 'review.png') });
  await scan('review page');

  const first = units.first();
  await first.getByText('Make a decision').click();
  await first.getByLabel('Reason (required)').fill('Automated test on a copy');
  await first.getByRole('button', { name: 'Use original' }).click();
  await main.getByText(`1 of ${REQUIRED} required decisions made. ${REQUIRED - 1} left.`).waitFor({ timeout: 15000 });
  ok('a decision updates the count and leaves the filtered list', await units.count() === REQUIRED - 1, await units.count());

  await filter.uncheck();
  ok('turning the filter off shows every part again', await units.count() === TOTAL, await units.count());
  await main.getByLabel('I compared every part of this document with the original.').check();
  ok('release stays blocked while decisions are missing', await main.getByRole('button', { name: 'Release result' }).isDisabled());

  await page.setViewportSize({ width: 390, height: 844 });
  const over = await page.evaluate(() => document.scrollingElement.scrollWidth - window.innerWidth);
  ok('no sideways scroll at phone width', over <= 1, `${over}px`);

  // Check the look of every tab, at desktop and phone width.
  for (const [name, wait] of [['Simplify', 'What happens next'], ['Library', 'Judgment library'],
    ['My documents', 'My documents'], ['Statutes', 'Find a section'], ['Dictionary', 'Legal dictionary'],
    ['Review', 'Reviewer sign-in']]) {
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.getByRole('navigation').getByRole('button', { name, exact: true }).click();
    await main.getByRole('heading', { name: wait, exact: true }).waitFor({ timeout: 15000 });
    if (name === 'Library') await main.locator('li.card').first().waitFor({ timeout: 15000 });
    if (name === 'My documents') await card.waitFor({ timeout: 15000 });
    await scan(`${name} tab`);
    ok(`${name} tab shows the legal disclaimer`, await page.getByText('It is not legal advice').isVisible());
    const file = name.replace(' ', '-').toLowerCase();
    await page.screenshot({ path: path.join(OUT, `tab-${file}.png`) });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.screenshot({ path: path.join(OUT, `phone-${file}.png`) });
  }
  await page.setViewportSize({ width: 1280, height: 900 });
  const fonts = await page.evaluate(async () => {
    await document.fonts.ready;
    return [...document.fonts].filter(f => f.status === 'loaded').map(f => f.family.replace(/["']/g, ''));
  });
  ok('both new fonts load', fonts.includes('Baloo 2 Variable') && fonts.includes('Mukta'), [...new Set(fonts)].join(', '));

  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.reload();
  await main.getByRole('heading', { name: 'What happens next' }).waitFor({ timeout: 15000 });
  const moving = await page.evaluate(() => document.getAnimations().length);
  ok('nothing moves when animations are turned off', moving === 0, moving);

  ok('nothing is loaded from the internet', outside.length === 0, outside.join(', '));
  ok('no page errors', errors.length === 0, errors.join('; '));
  await browser.close();
  process.exit(failed ? 1 : 0);
})().catch(async e => {
  console.error('FATAL', e.message.slice(0, 1800));
  if (lastPage) await lastPage.screenshot({ path: path.join(OUT, 'fatal.png') }).catch(() => {});
  process.exit(2);
});
