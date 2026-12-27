// Run the desk script against a small DOM and fetch fixture, without a browser.
const test = require('node:test')
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const vm = require('node:vm')
const path = require('node:path')
const source = readFileSync(path.join(__dirname, '../web/desk.js'), 'utf8')

async function desk(status, removeFirst = false) {
  const requests = []
  const slots = ['09:00', '11:00', '14:00', '16:00']
  const schedule = Array.from({ length: 10 }, (_, i) => ({
    id: i + 1, customer: 'Customer ' + (i + 1), slot: slots[Math.floor(i / 3)],
    technician: 'T' + (i % 3), status: i ? 'pending' : 'confirmed', reason: 'Test',
  }))
  if (removeFirst) schedule.shift()
  const board = {
    run: 'fresh', day: '2026-12-28', slots, capacity: 3, schedule,
    history: [], waiting: [], pending: 0, model: 'Rules only',
  }
  const elements = {}
  const get = (id) => elements[id] ??= { value: '', textContent: '' }
  get('customer').replaceChildren = function (...options) {
    this.options = options
    this.value = options[0]?.value
  }
  get('form').reset = () => { get('choice').value = '1' }
  const events = {}
  const document = {
    getElementById: get,
    querySelector: get,
    querySelectorAll: (selector) => selector === 'nav button' ? [] : [get('choice')],
    addEventListener: (name, fn) => { events[name] = fn },
  }
  const storage = new Map([['relay-run', 'old']])
  await vm.runInNewContext(source, {
    document,
    Option: class { constructor(label, value) { this.value = String(value) } },
    localStorage: {
      getItem: (key) => storage.get(key),
      setItem: (key, value) => storage.set(key, value),
      removeItem: (key) => storage.delete(key),
    },
    fetch: async (url, options) => {
      requests.push([url, options.method || 'GET'])
      const code = url.endsWith('/old') ? status : 200
      return { status: code, ok: code === 200, json: async () => code === 200 ? board : {} }
    },
  })
  const click = (dataset) => events.click({ target: { closest: () => ({ dataset }) } })
  return { get, click, requests, storage }
}

test('stale or malformed run recovers once and enables the schedule', async () => {
  for (const status of [404, 422]) {
    const { get, requests, storage } = await desk(status)
    assert.deepEqual(requests, [['/api/runs/old', 'GET'], ['/api/runs', 'POST']])
    assert.equal(storage.get('relay-run'), 'fresh')
    assert.match(get('content').innerHTML, /Customer 10/)
    assert.equal(get('choice').disabled, false)
  }
})

test('temporary outage preserves the saved run and blocks actions', async () => {
  const { get, requests, storage, click } = await desk(503)
  click({ view: 'schedule' })
  get('form').onsubmit({ preventDefault() {} })
  assert.equal(storage.get('relay-run'), 'old')
  assert.equal(requests.length, 1)
  assert.equal(get('choice').disabled, true)
  assert.match(get('date').textContent, /Reload/)
})

test('both languages choose a different time and tolerate an empty selection', async () => {
  const { get, click } = await desk(200)
  get('choice').value = '3'
  for (const sample of ['en', 'hi']) {
    get('customer').value = '10'
    click({ sample })
    assert.match(get('reply').value, /09:00$/)
    get('customer').value = '1'
    click({ sample })
    assert.match(get('reply').value, /16:00$/)
    get('customer').value = ''
    click({ sample })
  }
})

test('samples prefer a real opening and the ready filter excludes pending visits', async () => {
  const { get, click } = await desk(200, true)
  get('choice').value = '3'
  get('customer').value = '4'
  click({ sample: 'hi' })
  assert.match(get('reply').value, /09:00$/)
  click({ filter: 'ready' })
  assert.match(get('content').innerHTML, /No visits ready/)
})
