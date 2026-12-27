const $ = (id) => document.getElementById(id)
const escapeText = (value) =>
  String(value).replace(
    /[&<>"']/g,
    (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch],
  )
const json = (obj) => '<pre>' + escapeText(JSON.stringify(obj, null, 2)) + '</pre>'
const badge = (status) =>
  '<span class="tag ' +
  escapeText(status) +
  '">' +
  escapeText(status.replaceAll('_', ' ')) +
  '</span>'
let board,
  view = 'schedule',
  readyOnly = false,
  busy = false

async function api(path, data) {
  const response = await fetch(
    '/api/' + path,
    data
      ? {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(data),
        }
      : {},
  )
  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    const failure = Error(
      typeof error.detail === 'string'
        ? error.detail
        : 'Request failed (' + response.status + '). Check the app logs.',
    )
    failure.status = response.status
    throw failure
  }
  return response.json()
}

async function work(action) {
  if (busy) return
  busy = true
  $('notice').textContent = 'Processing…'
  const controls = document.querySelectorAll('button,input,select,textarea')
  controls.forEach((el) => (el.disabled = true))
  try {
    await action()
    $('notice').textContent = board.pending
      ? board.pending + ' audit record(s) waiting for MongoDB. Retry in Databases.'
      : ''
  } catch (e) {
    $('notice').textContent = e.message
    if (!board) $('date').textContent = 'Board unavailable. Reload to retry or start a new run.'
  } finally {
    controls.forEach((el) => {
      el.disabled = !board && !['reset', 'replay'].includes(el.id)
    })
    busy = false
  }
}

function table(head, rows) {
  return (
    '<div class="panel scroll"><table><thead><tr>' +
    head.map((h) => '<th>' + h + '</th>').join('') +
    '</tr></thead><tbody>' +
    rows
      .map((cols) => '<tr>' + cols.map((c) => '<td>' + c + '</td>').join('') + '</tr>')
      .join('') +
    '</tbody></table></div>'
  )
}

function choose(id) {
  $('customer').value = id
  $('reply').value = ''
  $('result').textContent = ''
  $('choice').value = '1'
  choiceChanged()
}

function ready(visit) {
  return !visit.opt_out && ['confirmed', 'rescheduled'].includes(visit.status)
}

function free(slot) {
  return board.capacity - board.schedule.filter((v) => v.slot === slot).length
}

function alternatives(current) {
  return board.slots.filter((slot) => slot !== current.slot && free(slot) > 0)
}

function renderRun(data) {
  board = data
  localStorage.setItem('relay-run', board.run)
  const confirmed = board.schedule.filter(ready).length
  const date = new Date(board.day + 'T12:00:00').toLocaleDateString('en-IN', {
    weekday: 'long',
    day: 'numeric',
    month: 'short',
  })
  $('date').textContent =
    date + ' · IST · ' + board.schedule.length + ' reserved · ' + confirmed + ' ready to dispatch'
  $('capacity').innerHTML = board.slots.map((slot) => {
    const n = free(slot)
    return '<div class="panel"><b>' + escapeText(slot) + '</b><span class="tag ' +
      (n ? 'confirmed' : '') + '">' + (n ? n + ' open' : 'Full') +
      '</span><meter aria-label="Reserved at ' + escapeText(slot) + '" max="' +
      board.capacity + '" value="' + (board.capacity - n) + '"></meter></div>'
  }).join('')
  $('model').textContent = board.model
  const last = $('customer').value
  $('customer').replaceChildren(
    ...board.schedule
      .filter((v) => !v.opt_out)
      .sort((a, b) => a.id - b.id)
      .map((v) => new Option(v.customer + ' · ' + v.slot + ' with ' + v.technician, v.id)),
  )
  if (board.schedule.some((v) => v.id == last && !v.opt_out)) $('customer').value = last
  $('form').hidden = !$('customer').options.length
  choiceChanged()

  const count = board.history.filter((h) => h.result.human).length
  document.querySelector('[data-view=human]').textContent = 'Handoffs (' + count + ')'
}

function item(r) {
  return (
    badge(r.status) +
    '<p>' +
    escapeText(r.message) +
    '</p><p>' +
    escapeText(r.reason) +
    '</p>' +
    (r.source ? '<p>Service guide · ' + escapeText(r.source) + '</p>' : '') +
    (r.refill
      ? '<p>Offered ' +
        escapeText(r.refill.slot) +
        ' to ' +
        escapeText(r.refill.customer) +
        '.</p>'
      : '') +
    '<small>' +
    escapeText(r.route.join(' → ')) +
    '</small>' +
    '<details><summary>Call details</summary>' +
    json(r) +
    '</details>'
  )
}

async function render(tab) {
  view = tab
  document
    .querySelectorAll('nav button')
    .forEach((b) => b.classList.toggle('active', b.dataset.view === view))
  const content = $('content')
  if (view === 'schedule') {
    const visits = readyOnly ? board.schedule.filter(ready) : board.schedule
    content.innerHTML =
      '<div class="filters"><button data-filter="all" aria-pressed="' + !readyOnly +
      '">All reservations</button><button data-filter="ready" aria-pressed="' + readyOnly +
      '">Ready to dispatch</button></div>' +
      (visits.length ? table(
        ['Technician', 'Time', 'Customer', 'Status', 'Reason'],
        visits.map((v) => [
          escapeText(v.technician),
          v.slot,
          v.opt_out
            ? escapeText(v.customer)
            : '<button data-visit="' + v.id + '">' + escapeText(v.customer) + '</button>',
          badge(v.status),
          escapeText(v.reason),
        ]),
      ) : '<div class="panel padded">No visits ready. Confirm a booking to add it here.</div>') +
      '<div class="panel waiting"><b>Waitlist · ' +
      board.waiting.length +
      '</b>' +
      board.waiting.map((w) => '<span>' + escapeText(w.name) + '</span>').join('') +
      '</div>'
  } else if (view === 'db') {
    if (board.pending) renderRun(await api('runs/' + board.run + '/sync', {}))
    const info = await api('runs/' + board.run + '/audit')
    content.innerHTML =
      '<div class="panel padded"><h2>PostgreSQL · visit schedule</h2>' +
      '<p>Each run has one service date. The primary key prevents two visits at the same technician and time.</p>' +
      '<pre>' +
      escapeText(info.schema) +
      '</pre><pre>' +
      escapeText(info.query) +
      '</pre></div>' +
      '<div class="panel padded"><h2>MongoDB · handoffs</h2><pre>db.calls.distinct("visit", { run_id: "' +
      board.run +
      '", human: true })</pre>' +
      '<p>Referred visits · ' +
      (info.handoffs.join(', ') || 'None') +
      '</p>' +
      json(info.doc) +
      '</div>'
  } else {
    const list = board.history.filter((h) => view === 'log' || h.result.human)
    content.innerHTML =
      list
        .map(
          (h) =>
            '<article class="panel padded"><b>Visit ' +
            h.visit +
            ' · ' +
            escapeText(h.choice) +
            '</b>' +
            '<p>' +
            escapeText(h.reply) +
            '</p>' +
            item(h.result) +
            '</article>',
        )
        .join('') ||
      '<div class="panel padded">No ' +
        (view === 'log' ? 'calls' : 'handoffs') +
        ' in this run.</div>'
  }
  if (board.cases && view === 'schedule') {
    const passed = board.cases.filter((c) => c.passed).length
    content.insertAdjacentHTML(
      'afterbegin',
      '<div class="panel padded"><h2>Assignment cases · ' +
        passed +
        '/' + board.cases.length + ' passed</h2>' +
        '<p>Checks cover the decision, handoff, reservations, visit status and saved response.</p>' +
        '<button data-download="cases">Download results (JSON)</button>' +
        table(
          ['Input', 'Outcome', 'Reason', 'Check'],
          board.cases.map((c) => [
            escapeText(c.input),
            badge(c.actual),
            escapeText(c.reason),
            c.passed ? badge('pass') : badge('fail') + ' ' +
              escapeText(Object.keys(c.checks).filter((key) => !c.checks[key]).join(', ')),
          ]),
        ) +
        '</div>',
    )
  }
}

function choiceChanged() {
  $('key').hidden = $('choice').value !== 'custom'
  $('key').required = !$('key').hidden
  $('follow').hidden = !['1', '3'].includes($('choice').value)
  const current = board?.schedule.find((v) => v.id == $('customer').value)
  $('availability').textContent = !current || $('choice').value !== '3' ? ''
    : alternatives(current).length ? 'Other openings · ' + alternatives(current).join(', ')
    : 'No other openings. Samples will test a full slot and keep this reservation.'
}

$('choice').onchange = choiceChanged
$('customer').onchange = () => choose($('customer').value)
$('form').onsubmit = (e) => {
  e.preventDefault()
  if (!board || busy) return
  const payload = {
    visit: Number($('customer').value),
    choice: $('key').hidden ? $('choice').value : $('key').value,
    reply: $('follow').hidden ? '' : $('reply').value,
    event_id: crypto.randomUUID(),
  }
  work(async () => {
    const result = await api('runs/' + board.run + '/calls', payload)
    renderRun(await api('runs/' + board.run))
    $('result').innerHTML = item(result)
    $('reply').value = ''
    $('choice').value = '1'
    choiceChanged()
    await render(view)
  })
}
document.addEventListener('click', (e) => {
  const button = e.target.closest('button')
  if (!button || busy || !board) return
  const { sample, visit, view: tab, filter, download } = button.dataset
  if (filter) {
    readyOnly = filter === 'ready'
    work(() => render('schedule'))
  }
  if (download && board.cases) {
    const link = document.createElement('a')
    link.href = URL.createObjectURL(new Blob([JSON.stringify(board.cases, null, 2)], {type: 'application/json'}))
    link.download = 'relay-cases-' + board.run + '.json'
    link.click()
    setTimeout(() => URL.revokeObjectURL(link.href), 1000)
  }
  if (tab) work(() => render(tab))
  if (visit) {
    choose(visit)
    $('customer').focus()
  }
  if (sample) {
    const current = board.schedule.find((v) => v.id == $('customer').value)
    if (!current) return
    const slot = $('choice').value === '3'
      ? alternatives(current)[0] || (current.slot === '16:00' ? '09:00' : '16:00')
      : current.slot
    $('reply').value = {
      en: 'AC leaks, near City Mall, ' + slot,
      hi: 'फ्रिज ठंडा नहीं कर रहा, मंदिर के पास, ' + slot,
      faq: 'What is the inspection fee?',
    }[sample]
  }
})
async function start(path) {
  const data = await api(path, {})
  readyOnly = false
  renderRun(data)
  $('form').reset()
  choiceChanged()
  $('result').textContent = ''
  await render('schedule')
}
$('reset').onclick = () => work(() => start('runs'))
$('replay').onclick = () => work(() => start('scenarios'))
work(async () => {
  const run = localStorage.getItem('relay-run')
  if (!run) return start('runs')
  let data
  try {
    data = await api('runs/' + encodeURIComponent(run))
  } catch (error) {
    if (![404, 422].includes(error.status)) throw error
    localStorage.removeItem('relay-run')
    return start('runs')
  }
  renderRun(data)
  await render('schedule')
})
