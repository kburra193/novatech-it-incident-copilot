// Browser checks against the running app, using installed Microsoft Edge. No packages needed.
// Usage: node scripts/browser-check.mjs [folder-for-screenshots]
// Set EDGE_PATH if Edge is installed elsewhere.
import { spawn, spawnSync } from 'node:child_process'
import { mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const out = process.argv[2] ?? mkdtempSync(join(tmpdir(), 'novatech-check-'))
const base = 'http://127.0.0.1:5174'
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const port = 9333
const edge = spawn(process.env.EDGE_PATH ?? 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', [
  '--headless', '--disable-gpu', '--no-first-run', `--remote-debugging-port=${port}`,
  `--user-data-dir=${mkdtempSync(join(out, 'edge-'))}`, 'about:blank',
], { stdio: 'ignore' })

let failures = 0
try {
  let target
  for (let i = 0; i < 50 && !target; i++) {
    await sleep(300)
    target = await fetch(`http://127.0.0.1:${port}/json`).then((r) => r.json()).then((l) => l.find((t) => t.type === 'page')).catch(() => null)
  }
  const ws = new WebSocket(target.webSocketDebuggerUrl)
  await new Promise((r) => (ws.onopen = r))
  let id = 0
  const pending = new Map()
  const problems = []
  ws.onmessage = ({ data }) => {
    const m = JSON.parse(data)
    if (m.id) pending.get(m.id)?.(m)
    if (m.method === 'Runtime.exceptionThrown') problems.push(m.params.exceptionDetails.exception?.description)
    if (m.method === 'Runtime.consoleAPICalled' && ['error', 'warning'].includes(m.params.type)) problems.push(m.params.args.map((a) => a.value ?? a.description).join(' '))
    if (m.method === 'Network.responseReceived' && m.params.response.status >= 400) problems.push(`HTTP ${m.params.response.status} ${m.params.response.url}`)
  }
  const send = (method, params = {}) => new Promise((r) => { pending.set(++id, r); ws.send(JSON.stringify({ id, method, params })) })
  const run = async (expression) => (await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true })).result?.result?.value
  const text = () => run('document.querySelector("main").innerText')
  const waitFor = async (needle) => {
    for (let i = 0; i < 60; i++) { if ((await text())?.includes(needle)) return true; await sleep(150) }
    return false
  }
  const check = (name, ok, extra = '') => { if (!ok) failures++; console.log(`${ok ? 'PASS' : 'FAIL'} ${name} ${extra}`) }
  const size = (width, height) => send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false })
  const shot = async (name) => {
    const height = await run('Math.ceil(document.documentElement.scrollHeight)')
    const width = await run('window.innerWidth')
    const r = await send('Page.captureScreenshot', { captureBeyondViewport: true, clip: { x: 0, y: 0, width, height: Math.min(height, 2400), scale: 1 } })
    writeFileSync(join(out, `${name}.png`), Buffer.from(r.result.data, 'base64'))
  }
  const go = async (path, needle) => { await send('Page.navigate', { url: base + path }); await sleep(250); return waitFor(needle) }
  const click = (selector, label) => run(`(() => { const el = [...document.querySelectorAll(${JSON.stringify(selector)})].find((e) => e.textContent.includes(${JSON.stringify(label)})); el?.click(); return !!el })()`)
  const setValue = (selector, value) => run(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); const proto = el.tagName === 'SELECT' ? HTMLSelectElement : HTMLInputElement; Object.getOwnPropertyDescriptor(proto.prototype, 'value').set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event(el.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true })) })()`)
  const overflow = () => run('document.documentElement.scrollWidth - window.innerWidth')

  await send('Page.enable'); await send('Runtime.enable'); await send('Network.enable')
  await size(1366, 900)

  check('dashboard loads', await go('/', 'Engineer workload'))
  const api = await fetch(base + '/api/v1/dashboard').then((r) => r.json())
  const body = await text()
  check('KPI values match the API', body.includes(api.kpis.total_incidents.toLocaleString('en-GB')) && body.includes(`${api.kpis.response_sla.percent.toFixed(1)}%`) && body.includes(String(api.kpis.backlog)))
  check('dashboard has no horizontal overflow', (await overflow()) <= 0)
  await shot('dashboard')
  await run('document.querySelector(".chart svg").dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft", bubbles: true }))')
  await sleep(150)
  check('volume chart tooltip appears by keyboard', await run('!!document.querySelector(".tooltip")'))
  await click('button', 'Show table')
  await sleep(150)
  check('chart table view works', await run('!!document.querySelector(".panel-wide table")'))

  await click('a.figure', 'SLA breaches')
  check('breach KPI drills into explorer', (await waitFor(`${api.kpis.breached_incidents} results`)) && (await run('location.search')) === '?sla=breached')

  check('explorer loads', await go('/incidents', '3,000 results'))
  await setValue('.filters select', 'open')
  check('status filter', await waitFor(`${api.kpis.open_incidents} results`))
  await click('button', 'Clear filters')
  await waitFor('3,000 results')
  await click('.pager button', 'Next')
  check('pagination', await waitFor('page 2 of 120'))
  await click('button.sort', 'Priority')
  await sleep(600)
  check('sorting updates URL and resets page', (await run('location.search')).includes('sort=priority') && !(await run('location.search')).includes('page='))
  await setValue('input[type=search]', 'INC-SIM-000042')
  check('search', await waitFor('1 result,'))
  await shot('explorer')
  await setValue('input[type=search]', 'zzzz-no-match')
  check('empty state', await waitFor('No incidents match these filters'))

  await setValue('input[type=search]', '')
  await go('/incidents?status=active&sla=breached', 'results')
  await click('td.title-cell a', 'INC-SIM')
  check('incident details', (await waitFor('First response')) && (await waitFor('History')) && (await text()).includes('Breached'))
  await shot('detail')

  check('service catalog', await go('/services', 'Customer CRM'))
  await click('tbody button', 'Customer CRM')
  check('service dependencies', await waitFor('Orders Database'))
  await shot('services')

  check('SLA dashboard', await go('/sla', 'Targets and compliance by priority'))
  await shot('sla')

  check('team overview', await go('/teams', 'Page 1'.toLowerCase()) || (await waitFor('All engineers')))
  await click('button.team', 'Database Operations')
  check('team drill-down', (await waitFor('Engineers in Database Operations')) && (await waitFor('7 results')))
  await shot('teams')

  check('incident not found state', await go('/incidents/INC-SIM-999999', 'could not be loaded'))
  const expected404 = problems.filter((p) => String(p).includes('999999') || String(p).includes('status of 404'))
  check('no unexpected console or HTTP errors', problems.length === expected404.length, JSON.stringify(problems.filter((p) => !expected404.includes(p))))

  // Error and loading states, forced by blocking the API.
  await send('Network.setBlockedURLs', { urls: ['*/api/v1/*'] })
  check('API unreachable state', await go('/', 'The API is not reachable'))
  await send('Network.setBlockedURLs', { urls: [] })
  await click('button', 'Try again')
  check('retry recovers', await waitFor('Engineer workload'))

  await size(390, 844)
  await go('/', 'Engineer workload')
  check('narrow screen has no horizontal overflow', (await overflow()) <= 0, String(await overflow()))
  await shot('mobile')
  ws.close()
} finally {
  spawnSync('taskkill', ['/PID', String(edge.pid), '/T', '/F'])
}
console.log(failures ? `${failures} FAILED` : 'ALL PASSED')
console.log(`Screenshots: ${out}`)
process.exitCode = failures ? 1 : 0
