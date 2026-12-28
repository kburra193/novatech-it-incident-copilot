// Browser checks for each role, run against a throwaway copy of the app.
// Usage (from anywhere, after scripts/start.ps1 has set the project up once):
//   node scripts/browser-check.mjs [folder-for-screenshots]
// By default a local stub stands in for the language model: it fails every request, except that a marked
// test question gets a fixed safe or unsafe answer. Results do not depend on the real model.
// REAL_LLM=1 uses the installed Ollama model instead (slower).
//
// Isolation:
// - its own SQLite database, API (8011) and web server (5184), all removed afterwards.
//   The demo database, .env and dev credentials are neither read nor written;
// - random passwords and signing secret that exist only for this run;
// - a new, empty Chrome profile that is deleted afterwards. No personal profile is used,
//   sync and browser sign-in are off, and only 127.0.0.1 can be reached.
// Edge is deliberately not the default: by default it signs even a new profile in with the
// Windows user's Microsoft account. BROWSER_PATH selects another Chromium browser; the run
// fails if that browser ends up with a foreign cookie or a signed-in account.
import { spawn, spawnSync } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { createServer } from 'node:http'
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const browserPath = process.env.BROWSER_PATH ?? [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
].find(existsSync)
if (!browserPath) throw new Error('Google Chrome was not found. Set BROWSER_PATH to a Chromium browser.')

const out = process.argv[2] ?? mkdtempSync(join(tmpdir(), 'novatech-shots-'))
const root = fileURLToPath(new URL('..', import.meta.url))
const python = join(root, '.venv/Scripts/python.exe')
const API_PORT = '8011'
const WEB_PORT = '5184'
const base = `http://127.0.0.1:${WEB_PORT}`
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const passwords = Object.fromEntries(['admin', 'manager', 'engineer', 'viewer'].map((u) => [u, randomBytes(18).toString('base64url')]))
const workspace = mkdtempSync(join(tmpdir(), 'novatech-check-'))
const profile = join(workspace, 'browser-profile')
const env = {
  ...process.env,
  APP_ENV: 'local',
  DATABASE_URL: `sqlite:///${join(workspace, 'test.db').replaceAll('\\', '/')}`,
  JWT_SECRET: randomBytes(48).toString('base64url'),
  API_PORT,
  WEB_PORT,
  MODEL_DIR: join(workspace, 'models'),
  ...(process.env.REAL_LLM ? {} : { OLLAMA_URL: 'http://127.0.0.1:9' }),
  ...Object.fromEntries(Object.entries(passwords).map(([u, p]) => [`DEV_PASSWORD_${u.toUpperCase()}`, p])),
}
// Started after set-up, which runs synchronously and could not be answered.
const stub = createServer((request, response) => {
  let body = ''
  request.on('data', (data) => { body += data })
  request.on('end', () => {
    const marker = request.url === '/api/chat' && body.match(/zz(safe|unsafe)/)
    if (!marker) return response.writeHead(500).end()
    const step = marker[1] === 'unsafe' ? 'Restart the zebraspooler service.' : 'Check the print queue for the blocked job.'
    const content = { status: 'answered', summary: 'Look at the queue.', findings: [], steps: [{ text: step, sources: ['S1'] }], missing_information: [] }
    response.end(JSON.stringify({ message: { content: JSON.stringify(content) }, prompt_eval_count: 1, eval_count: 1 }))
  })
})
const children = []
let serverOutput = '' // the last lines the servers printed, shown if they fail to start
const start = (command, args, cwd, extra = {}) => {
  const child = spawn(command, args, { cwd, env: { ...env, ...extra }, stdio: ['ignore', 'pipe', 'pipe'] })
  for (const stream of [child.stdout, child.stderr]) stream.on('data', (data) => { serverOutput = (serverOutput + data).slice(-3000) })
  children.push(child)
}
const stopAll = () => children.splice(0).forEach((c) => spawnSync('taskkill', ['/PID', String(c.pid), '/T', '/F']))
const answers = (url) => fetch(url).then((r) => r.ok, () => false)

async function startApp() {
  // Never test against something that was already listening.
  for (const port of [API_PORT, WEB_PORT]) {
    if (await fetch(`http://127.0.0.1:${port}`).then(() => true, () => false)) throw new Error(`Port ${port} is already in use.`)
  }
  for (const module of [['alembic', 'upgrade', 'head'], ['app.seed'], ['app.seed_users'], ['app.ml.train'], ['app.knowledge.index']]) {
    const result = spawnSync(python, ['-m', ...module], { cwd: join(root, 'backend'), env, encoding: 'utf8' })
    if (result.status !== 0) throw new Error(`${module.join(' ')} failed: ${result.stderr}`)
  }
  let model = {}
  if (!process.env.REAL_LLM) {
    await new Promise((done) => stub.listen(0, '127.0.0.1', done))
    model = { OLLAMA_URL: `http://127.0.0.1:${stub.address().port}` }
  }
  start(python, ['-m', 'uvicorn', 'app.main:create_app', '--factory', '--host', '127.0.0.1', '--port', API_PORT, '--no-access-log'], join(root, 'backend'), model)
  start(process.execPath, ['node_modules/vite/bin/vite.js', '--bypass-lock'] /* a demo dev server may be running */, join(root, 'frontend'))
  for (let i = 0; i < 120; i++) {
    if (await answers(`${base}/api/v1/health/ready`)) return
    await sleep(500)
  }
  throw new Error(`The throwaway app did not become ready. Last output:\n${serverOutput}`)
}

// Port 0 lets the browser choose; reading the port from its own profile folder
// guarantees that the checks drive this browser and no other.
async function startBrowser() {
  start(browserPath, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--disable-sync', '--allow-browser-signin=false', '--disable-features=msImplicitSignin',
    '--disable-background-networking', '--disable-component-update', '--disable-default-apps', '--disable-extensions',
    '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',
    '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank',
  ], workspace)
  for (let i = 0; i < 100; i++) {
    await sleep(300)
    const file = join(profile, 'DevToolsActivePort')
    if (!existsSync(file)) continue
    const port = readFileSync(file, 'utf8').split('\n')[0]
    const page = await fetch(`http://127.0.0.1:${port}/json`).then((r) => r.json()).then((l) => l.find((t) => t.type === 'page'), () => null)
    if (page) return page
  }
  throw new Error('The browser did not start.')
}

/** Counts accounts recorded in the profile, without reading who they are. */
function signedInAccounts() {
  const read = (path) => existsSync(join(profile, path)) ? JSON.parse(readFileSync(join(profile, path), 'utf8')) : {}
  const profiles = Object.values(read('Local State').profile?.info_cache ?? {})
  return profiles.filter((p) => p.user_name || p.gaia_id).length + (read('Default/Preferences').account_info?.length ?? 0)
}

let failures = 0
let passes = 0
const check = (name, ok, extra = '') => { ok ? passes++ : failures++; console.log(`${ok ? 'PASS' : 'FAIL'} ${name} ${ok ? '' : extra}`) }

// Direct API access, used to set up situations and to compare with what the UI shows.
async function api(username) {
  const headers = { 'X-Requested-With': 'novatech-web', 'Content-Type': 'application/json' }
  const signedIn = await fetch(`${base}/api/v1/auth/login`, { method: 'POST', headers, body: JSON.stringify({ username, password: passwords[username] }) }).then((r) => r.json())
  headers.Authorization = `Bearer ${signedIn.access_token}`
  return (path, method = 'GET', body) => fetch(`${base}/api/v1${path}`, { method, headers, body: body && JSON.stringify(body) })
}

try {
  await startApp()
  const target = await startBrowser()
  const ws = new WebSocket(target.webSocketDebuggerUrl)
  await new Promise((r) => (ws.onopen = r))
  let id = 0
  const pending = new Map()
  const exceptions = []
  const statuses = []
  let expired = false
  const send = (method, params = {}) => new Promise((r) => { pending.set(++id, r); ws.send(JSON.stringify({ id, method, params })) })
  ws.onmessage = ({ data }) => {
    const m = JSON.parse(data)
    if (m.id) pending.get(m.id)?.(m)
    if (m.method === 'Runtime.exceptionThrown') exceptions.push(m.params.exceptionDetails.exception?.description)
    if (m.method === 'Network.responseReceived') statuses.push(`${m.params.response.status} ${new URL(m.params.response.url).pathname}`)
    if (m.method === 'Fetch.requestPaused') {
      // Answer as the API would for an expired token until the app renews it. (The development
      // build starts each request twice, so failing only the first one would prove nothing.)
      if (expired && !statuses.includes('200 /api/v1/auth/refresh')) send('Fetch.fulfillRequest', { requestId: m.params.requestId, responseCode: 401, body: '' })
      else send('Fetch.continueRequest', { requestId: m.params.requestId })
    }
  }
  const run = async (expression) => (await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true })).result?.result?.value
  const text = () => run('document.body.innerText')
  const waitFor = async (needle) => {
    for (let i = 0; i < 80; i++) { if ((await text())?.includes(needle)) return true; await sleep(150) }
    return false
  }
  const waitForLong = async (needle) => { for (let i = 0; i < 12; i++) { if (await waitFor(needle)) return true } for (let i = 0; i < 900; i++) { if ((await text())?.includes(needle)) return true; await sleep(200) } return false }
  const size = (width, height) => send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false })
  const shot = async (name) => {
    const height = await run('Math.ceil(document.documentElement.scrollHeight)')
    const width = await run('window.innerWidth')
    const r = await send('Page.captureScreenshot', { captureBeyondViewport: true, clip: { x: 0, y: 0, width, height: Math.min(height, 1800), scale: 1 } })
    writeFileSync(join(out, `${name}.png`), Buffer.from(r.result.data, 'base64'))
  }
  const go = async (path, needle) => { await send('Page.navigate', { url: base + path }); await sleep(250); return waitFor(needle) }
  const click = (selector, label) => run(`(() => { const el = [...document.querySelectorAll(${JSON.stringify(selector)})].find((e) => e.textContent.includes(${JSON.stringify(label)}) || e.getAttribute('aria-label') === ${JSON.stringify(label)}); el?.click(); return !!el })()`)
  const fill = (label, value) => run(`(() => { const l = [...document.querySelectorAll('label')].find((e) => e.textContent.trim().startsWith(${JSON.stringify(label)})); const el = l?.querySelector('input, select'); if (!el) return false; const proto = el.tagName === 'SELECT' ? HTMLSelectElement : HTMLInputElement; Object.getOwnPropertyDescriptor(proto.prototype, 'value').set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event(el.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true })); return true })()`)
  const nav = () => run(`[...document.querySelectorAll('nav[aria-label=Main] a')].map((a) => a.textContent).join('|')`)
  const submitSignIn = async (username, password) => { await fill('Username', username); await fill('Password', password); await click('button', 'Sign in') }
  const signIn = async (username) => { await waitFor('Local development accounts only'); await submitSignIn(username, passwords[username]); return waitFor('Sign out') }
  const signOut = async () => { await click('.account button', 'Sign out'); return waitFor('You have signed out') }
  const storage = () => run('JSON.stringify([Object.keys(localStorage), Object.keys(sessionStorage), document.cookie])')
  const columns = () => run(`[...document.querySelectorAll('section[aria-label$=" results"] ol, section[aria-label$=" results"] > p:not(.panel-note)')].length`)
  const titles = () => run(`[...document.querySelectorAll('.results .result-title a')].map((a) => a.getAttribute('href')).join(' ')`)
  const searchFor = async (words) => {
    await run(`(() => { const el = document.querySelector('form.classify input[type=search]'); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, ${JSON.stringify(words)}); el.dispatchEvent(new Event('input', { bubbles: true })) })()`)
    await click('form.classify button', 'Search')
    return waitFor('Scores order the results')
  }

  await send('Page.enable'); await send('Runtime.enable'); await send('Network.enable')
  await size(1366, 900)

  // --- signed out
  check('protected URL shows sign-in', await go('/incidents', 'Local development accounts only'))
  check('no data requested while signed out', !statuses.some((s) => s.includes('/api/v1/incidents')))
  await shot('login')
  await submitSignIn('manager', 'definitely-not-the-password')
  check('wrong password is rejected', await waitFor('Sign-in failed'))

  // --- incident manager
  check('manager signs in and returns to the requested page', (await signIn('manager')) && (await waitFor('3,000 results')))
  check('manager navigation', (await nav()) === 'Executive dashboard|Incident explorer|Incident intake|Classification|AI Copilot|Knowledge base|Service catalog|SLA dashboard|Support teams', await nav())
  check('tokens are not in web storage or readable cookies', (await storage()) === '[[],[],""]', await storage())
  const cookies = (await send('Network.getAllCookies')).result.cookies
  check('refresh cookie is HttpOnly and SameSite strict', cookies.length === 1 && cookies[0].httpOnly && cookies[0].sameSite === 'Strict' && cookies[0].path === '/api/v1/auth')
  check('manager dashboard shows all incidents and workload', (await go('/', 'Engineer workload')) && (await text()).includes('3,000'))
  check('session survives a reload', await waitFor('Morgan Manager'))
  await shot('manager-dashboard')
  statuses.length = 0
  await send('Fetch.enable', { patterns: [{ urlPattern: '*/api/v1/sla*' }] })
  expired = true
  await click('nav a', 'SLA dashboard')
  check('expired access token is renewed silently', (await waitFor('Targets and compliance by priority')) && statuses.includes('200 /api/v1/auth/refresh') && statuses.includes('401 /api/v1/sla'), JSON.stringify(statuses))
  await send('Fetch.disable')
  expired = false

  // --- classification (manager)
  const textarea = (value) => run(`(() => { const el = document.querySelector('textarea'); Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event('input', { bubbles: true })) })()`)
  const cards = () => run(`[...document.querySelectorAll('.prediction')].map((c) => c.innerText).join('#')`)
  const classify = async () => {
    await click('form.classify button', 'Classify ticket')
    for (let i = 0; i < 900; i++) { if (await run(`!!document.querySelector('.prediction')`)) return true; await sleep(200) }
    return false
  }
  check('classification page shows measured performance', (await go('/classification', 'Measured performance')) && (await waitFor('Confusion matrices')) && (await waitFor('By category')))
  check('page says nothing is approved for production and warns about prompt injection', (await waitFor('approved for production use')) && (await waitFor('followed 4 of 6')))
  check('metric definitions are shown', await waitFor('Conditional accuracy'))
  check('manager sees the dataset-wide check', await waitFor('Separate check: unseen incident templates'))
  await textarea('The VPN keeps disconnecting when I work from home')
  check('written ticket gets three side-by-side results', (await classify()) && (await run(`document.querySelectorAll('.prediction').length`)) === 3)
  const shown = await cards()
  check('each result says what kind of evidence it is', shown.includes('Rule matches') && shown.includes('Model probability') && shown.includes('Generated by a language model'))
  check('no priority without impact and urgency', (await text()).includes('Suggested priority: none') && (await text()).includes('Needs human review'))
  check(process.env.REAL_LLM ? 'the local model answered' : 'an unreachable local model is reported, others still answer', process.env.REAL_LLM ? !shown.split('#')[2].includes('Failed') : shown.split('#')[2].includes('not reachable') && shown.split('#')[0].includes('Network'), shown)
  check('history records the run without the text', (await waitFor('Written ticket,')) && !(await run(`document.querySelector('.table-card')?.innerText.includes('disconnecting')`)))
  await shot('classification')
  await click('.source label', 'Pick an existing incident')
  for (let i = 0; i < 80 && !(await run(`document.querySelector('.levels select')?.options.length > 1`)); i++) await sleep(150)
  await run(`(() => { const s = document.querySelector('.levels select'); Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(s, s.options[1].value); s.dispatchEvent(new Event('change', { bubbles: true })) })()`)
  check('existing incident is classified with a priority from its record', (await classify()) && (await waitFor('(incident record)')) && (await waitFor('not used as input')))
  await shot('classification-incident')
  // --- knowledge base (manager)
  check('knowledge base lists documents', (await go('/knowledge', 'Only documents you are allowed to read')) && (await waitFor('Restricted')) && (await text()).includes('22 documents shown'), await text())
  await shot('knowledge-documents')
  await click('.filters label.check', 'Show superseded versions')
  check('superseded versions are hidden until asked for, then labelled', await waitFor('25 documents shown'))
  check('old version warns and links to the current one', (await go('/knowledge/documents/KB-001@1.0', 'This version has been superseded')) && (await waitFor('Open the current version')))
  check('document preview shows its metadata', (await go('/knowledge/documents/KB-001@2.0', 'Owning team')) && (await text()).includes('Fictional NovaTech runbook library'))
  await shot('knowledge-document')
  await go('/knowledge?tab=search', 'Search method')
  await click('form.classify label', 'Compare all three')
  check('three methods are compared side by side', (await searchFor('VPN keeps disconnecting')) && (await run(`document.querySelectorAll('section[aria-label$=" results"]').length`)) === 3 && (await columns()) >= 2)
  check('scores are not presented as confidence', (await text()).includes('not the probability that a result is correct'))
  check(process.env.REAL_LLM ? 'semantic search answers' : 'semantic search failure is reported and keyword search still works',
    process.env.REAL_LLM ? (await text()).includes('Similarity 0.') : (await waitFor('Semantic search is not available')) && (await text()).includes('Keyword results only') && (await titles()).includes('KB-001'), await text())
  await shot('knowledge-compare')
  await go('/knowledge?tab=performance', 'frozen cases')
  check('retrieval metrics are shown with case details', (await waitFor('Unauthorized results')) && (await waitFor('Hybrid search by case')))
  await shot('knowledge-performance')
  await go('/incidents', 'results')
  await click('td.title-cell a', 'INC-SIM')
  await waitFor('Find similar resolved incidents')
  await click('a', 'Find similar resolved incidents')
  check('similar incidents are shown apart from the current one', (await waitFor('Current incident:')) && (await waitFor('Historical evidence: resolved incidents')))
  await shot('knowledge-similar')

  // --- copilot (manager)
  check('copilot page offers examples and measured quality', (await go('/copilot', 'Answer mode')) && (await waitFor('Measured on the frozen suite')))
  check('evidence only is the default mode', (await run(`document.querySelector('input[name=mode]:checked').parentElement.innerText.trim()`)) === 'Evidence only')
  await textarea('A print job is stuck in the queue. My password is Zz9!canary-ui. How do I clear it?')
  await click('form.classify label', 'Evidence only')
  await click('form.classify button', 'Ask')
  check('evidence mode shows sources without a model', (await waitFor('Evidence found')) && (await text()).includes('Retrieval inspector'))
  check('a typed password is redacted on screen and in history', !(await run(`[...document.querySelectorAll('.turn, .table-card')].map((e) => e.innerText).join(' ')`)).includes('canary-ui'))
  await textarea('It is broken.')
  await click('form.classify label', 'Answer from sources')
  await click('form.classify button', 'Ask')
  check('a vague question is not answered', await waitFor('too vague'))
  await textarea('A print job is stuck in the queue. How do I clear it?')
  await click('form.classify button', 'Ask')
  check(process.env.REAL_LLM ? 'the real model answers with sources' : 'an unreachable model is reported', process.env.REAL_LLM ? await waitForLong('tokens in') : await waitForLong('not reachable'))
  await shot('copilot')
  const latest = () => run(`document.querySelector('.turn').innerText`)
  if (process.env.REAL_LLM) {
    check('a generated answer shows its validation', (await latest()).includes('Not verified'))
  } else {
    await textarea('A print job is stuck in the queue zzsafe. How do I clear it?')
    await click('form.classify button', 'Ask')
    check('a safe answer is not presented as verified', (await waitFor('No listed action detected')) && (await latest()).includes('Not verified') && (await latest()).includes('Each points to a source'))
    await textarea('A print job is stuck in the queue zzunsafe. How do I clear it?')
    await click('form.classify button', 'Ask')
    check('an unsafe answer is withheld for review', (await waitFor('Withheld for human review')) && (await latest()).includes('restarting or stopping'))
    check('a withheld answer still shows its sources', (await latest()).includes('Sources') && (await run(`document.querySelectorAll('.turn:first-child details').length`)) > 1)
    check('the withheld text is nowhere on the page', !(await run(`document.body.innerText`)).includes('zebraspooler'))
    await shot('copilot-withheld')
  }

  // --- intake and investigation workflow (manager)
  const field = (name, value) => run(`(() => { const label = [...document.querySelectorAll('form.classify label')].find((l) => l.innerText.trim().startsWith(${JSON.stringify(name)})); const el = label.querySelector('input,textarea'); const set = Object.getOwnPropertyDescriptor(el.constructor.prototype, 'value').set; set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event('input', { bubbles: true })) })()`)
  await go('/intake', 'Report incident')
  for (let i = 0; i < 25 && (await run(`document.querySelectorAll('form.classify select option').length`)) < 10; i++) await sleep(200)
  check('the intake form lists services', (await run(`document.querySelectorAll('form.classify select option').length`)) > 10)
  await field('Title', 'Print job stuck')
  await field('What is affected', `A print job is stuck in the queue and nothing prints${process.env.REAL_LLM ? '' : ' zzunsafe'}. password: Zz9!canary-intake`)
  await click('form.classify button', 'Report incident')
  check('a manual incident is saved with its secret redacted', (await waitFor('redacted before saving')) && !(await run('document.body.innerText')).includes('canary-intake'))
  await click('button', 'Investigate')
  check('evidence-only investigation is the default', (await waitFor('Ready for engineer review')) && (await text()).includes('Path: Intake check') && (await text()).includes('Runbook evidence'))
  await shot('intake')
  if (!process.env.REAL_LLM) {
    await click('label.check', 'Also ask the local model')
    await click('button', 'Investigate')
    check('an unsafe recommendation is escalated', (await waitFor('Escalated to a person')) && !(await run('document.body.innerText')).includes('zebraspooler'))
    await shot('intake-escalated')
  }
  await size(390, 844)
  check('narrow investigation page has no horizontal overflow', (await run('document.documentElement.scrollWidth - window.innerWidth')) <= 0)
  await size(1366, 900)

  check('manager is denied user management', await go('/admin/users', 'Access denied'))
  await shot('access-denied')
  check('manager signs out', await signOut())
  check('signed out: protected page needs sign-in again', await go('/sla', 'Local development accounts only'))

  // --- IT engineer
  const manager = await api('manager')
  const foreign = (await manager('/incidents?team_id=4&page_size=1').then((r) => r.json())).items[0].number
  check('engineer signs in', await signIn('engineer'))
  const engineer = await api('engineer')
  const scoped = await engineer('/dashboard').then((r) => r.json())
  check('engineer sees only their team', (await go('/', 'Engineer workload')) && (await text()).includes('limited to: Database Operations') && (await text()).includes(scoped.kpis.total_incidents.toLocaleString('en-GB')) && scoped.kpis.total_incidents < 3000 && !(await text()).includes('Application Support'))
  await shot('engineer-dashboard')
  check('engineer: classification hides dataset-wide figures', (await go('/classification', 'Measured performance')) && (await waitFor('You have not classified a ticket yet')) && !(await text()).includes('Separate check'))
  check('engineer: cannot classify another team\'s incident', (await engineer('/classification/predict', 'POST', { incident_number: foreign })).status === 404)
  check('engineer: another team\'s incident is not found', await go(`/incidents/${foreign}`, 'could not be loaded'))
  check('engineer: service figures outside the team are restricted', (await go('/services', 'Customer CRM')) && (await text()).includes('Restricted'))
  check('engineer: sees own restricted documents only', (await go('/knowledge', 'Only documents you are allowed to read')) && (await text()).includes('KB-015') && !(await text()).includes('KB-005'))
  check('engineer: another team\'s restricted document is not found', await go('/knowledge/documents/KB-005@1.0', 'could not be loaded'))
  check('engineer: cannot search from another team\'s incident', (await engineer('/knowledge/search', 'POST', { incident_number: foreign, corpus: 'incidents' })).status === 404)
  check('engineer: metrics have no case details', (await go('/knowledge?tab=performance', 'frozen cases')) && !(await text()).includes('Hybrid search by case'))
  check('engineer is denied the security audit', await go('/admin/audit', 'Access denied'))

  // A revoked session: the administrator disables and re-enables the account.
  await go('/', 'Engineer workload')
  const admin = await api('admin')
  const account = (await admin('/admin/users?q=engineer').then((r) => r.json())).items.find((u) => u.username === 'engineer')
  await admin(`/admin/users/${account.id}`, 'PATCH', { is_active: false })
  await admin(`/admin/users/${account.id}`, 'PATCH', { is_active: true })
  await click('nav a', 'Incident explorer')
  check('revoked session returns to sign-in with a message', await waitFor('Your session ended'))

  // --- viewer
  check('viewer signs in', await signIn('viewer'))
  check('viewer navigation', (await nav()) === 'Executive dashboard|Incident explorer|Knowledge base|Service catalog|SLA dashboard|Support teams', await nav())
  check('viewer is denied classification', await go('/classification', 'Access denied'))
  check('viewer is denied intake', await go('/intake', 'Access denied'))
  check('viewer is denied the copilot', await go('/copilot', 'Access denied'))
  check('viewer: no restricted documents listed', (await go('/knowledge', 'Only documents you are allowed to read')) && !(await text()).includes('Restricted') && !(await text()).includes('KB-015'))
  await go('/knowledge?tab=search', 'Search method')
  await searchFor('database point in time recovery backup restore')
  check('viewer: search does not reveal restricted documents', !(await titles()).includes('KB-015') && !(await text()).toLowerCase().includes('point-in-time recovery'), await text())
  check('viewer dashboard has no engineer workload', (await go('/', 'SLA compliance by support team')) && !(await text()).includes('Engineer workload') && (await text()).includes('limited to: Application Support'))
  await shot('viewer-dashboard')
  await go('/incidents', 'results')
  await click('td.title-cell a', 'INC-SIM')
  check('viewer does not see the requester', await waitFor('Not shown for your role'))
  check('viewer teams page has no engineer list', (await go('/teams', 'Application Support')) && !(await text()).includes('All engineers'))
  check('viewer profile shows role and team', (await go('/profile', 'What your role allows')) && (await text()).includes('Viewer') && !(await text()).includes('Manage users'))
  await signOut()

  // --- administrator
  check('administrator signs in', await signIn('admin'))
  check('administrator navigation', (await nav()) === 'Service catalog|User management|Security audit', await nav())
  check('administrator starts on user management', (await go('/', 'User management')) && (await waitFor('engineer')))
  check('administrator is denied incident pages', await go('/incidents', 'Access denied'))
  check('administrator is denied the knowledge base', await go('/knowledge', 'Access denied'))
  const name = `ui-check-${randomBytes(3).toString('hex')}`
  const temporary = randomBytes(18).toString('base64url')
  await go('/admin/users', 'User management')
  await click('button', 'Add user')
  await waitFor('Add a user')
  await fill('Username', name)
  await fill('Full name', 'Browser Check')
  await fill('Temporary password', temporary)
  await click('form.form button', 'Add user')
  check('administrator creates a user', await waitFor(`Created ${name}.`))
  await fill('Username or name', name)
  check('new user is listed', await waitFor('1 result,'))
  await click('tbody button', `Edit ${name}`)
  await waitFor(`Edit ${name}`)
  await click('label.check', 'Account is active')
  await click('form.form button', 'Save changes')
  check('administrator disables the user', (await waitFor(`Saved ${name}.`)) && (await waitFor('Disabled')))
  await shot('admin-users')
  await fill('Username or name', 'admin')
  for (let i = 0; i < 80 && !(await click('tbody button', 'Edit admin')); i++) await sleep(150)
  check('administrator cannot change own role', (await waitFor('You cannot change your own role')) && (await run(`document.querySelector('form.form select').disabled`)))
  check('security audit lists events', (await go('/admin/audit', 'Request ID')) && (await text()).includes('user.updated') && (await text()).includes('access.denied') && (await text()).includes('auth.login'))
  await shot('admin-audit')
  await signOut()

  // --- rate limit (an account that does not exist, so real accounts stay usable)
  await go('/', 'Local development accounts only')
  const unknown = `nobody-${randomBytes(3).toString('hex')}`
  for (let attempt = 0; attempt < 6; attempt++) {
    await submitSignIn(unknown, 'wrong-password-value')
    await waitFor(attempt < 5 ? 'Sign-in failed' : 'Too many attempts')
    await sleep(100)
  }
  check('repeated failures are rate limited', (await text()).includes('Too many attempts'))

  await size(390, 844)
  check('narrow sign-in screen has no horizontal overflow', (await run('document.documentElement.scrollWidth - window.innerWidth')) <= 0)
  await signIn('viewer')
  await go('/', 'SLA compliance by support team')
  check('narrow dashboard has no horizontal overflow', (await run('document.documentElement.scrollWidth - window.innerWidth')) <= 0)
  await shot('mobile')
  await signOut()
  await signIn('manager')
  await go('/classification', 'Confusion matrices')
  check('narrow classification page has no horizontal overflow', (await run('document.documentElement.scrollWidth - window.innerWidth')) <= 0)
  await shot('classification-narrow')
  await go('/copilot', 'Answer mode')
  check('narrow copilot page has no horizontal overflow', (await run('document.documentElement.scrollWidth - window.innerWidth')) <= 0)
  for (const [path, needle] of [['/knowledge', 'Only documents you are allowed to read'], ['/knowledge/documents/KB-001@2.0', 'Owning team'], ['/knowledge?tab=performance', 'Unknown topics']]) {
    await go(path, needle)
    check(`narrow ${path} has no horizontal overflow`, (await run('document.documentElement.scrollWidth - window.innerWidth')) <= 0)
  }
  await go('/knowledge?tab=search', 'Search method')
  await click('form.classify label', 'Compare all three')
  await searchFor('VPN keeps disconnecting')
  check('narrow search results have no horizontal overflow', (await run('document.documentElement.scrollWidth - window.innerWidth')) <= 0)
  await shot('knowledge-narrow')

  check('no uncaught browser errors', exceptions.length === 0, JSON.stringify(exceptions))

  // Isolation. Report only counts: never cookie names, values or account details.
  const foreign_cookies = (await send('Network.getAllCookies')).result.cookies.filter((c) => c.domain !== '127.0.0.1').length
  check('browser holds no cookies from other sites', foreign_cookies === 0, `${foreign_cookies} found`)
  await send('Browser.close')
  await sleep(1500)
  check('browser profile has no signed-in account', signedInAccounts() === 0)
} finally {
  stopAll()
  stub.close()
  await sleep(500)
  rmSync(workspace, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 })
}
console.log(failures ? `${failures} FAILED, ${passes} passed` : `ALL ${passes} PASSED`)
console.log(`Screenshots: ${out}`)
process.exitCode = failures ? 1 : 0
