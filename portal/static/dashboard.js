const $ = id => document.getElementById(id),
  esc = v => String(v).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll(
    '"', '&quot;')
const time = t => new Date(t).toLocaleString('en-NZ', {
  year: 'numeric',
  timeZone: 'Pacific/Auckland',
  day: '2-digit',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false
})
const set = (id, html) => {
  if ($(id).dataset.last !== html) {
    $(id).innerHTML = html;
    $(id).dataset.last = html
  }
}
let busy = false,
  seq = 0,
  pages = [],
  oldest = null

function warn(message) {
  $('warning').textContent = message;
  $('warning').hidden = !message
}
const session = sessionStorage.getItem('person')
const person = Number(session)
const loggedIn = session!==null && Number.isInteger(person)
if (!loggedIn) location.replace('/login')
let studies=[], studyId=null, backingUp=false
function exitWorkspace() {
  sessionStorage.removeItem('person')
  location.replace('/login')
}
window.addEventListener('pageshow',()=>{
  if(sessionStorage.getItem('person')!==session) exitWorkspace()
})
window.addEventListener('storage',e=>{
  if (e.key==='logout' && e.newValue?.startsWith(session+'/')) exitWorkspace()
})
$('logout').onclick=()=>{
  if (unsaved() && !confirm('Leave without saving your draft?')) return
  localStorage.setItem('logout',session+'/'+Date.now())
  exitWorkspace()
}
function unsaved(){
  return editing && dirty && ($('title').value.trim() || imported || loaded) ||
    experimenting && !$('studyForm').hidden && ($('studyName').value.trim() || $('description').value.trim())
}
$('backup').onclick=async()=>{
  if (unsaved()) return warn('Save your draft before backing up.')
  const filename=($('who').textContent.replace(/[^a-z0-9_-]+/gi,'-')||'work')+'-'+
    new Date().toISOString().slice(0,10)+'.envirolab'
  backingUp=true
  lock()
  try {
    const handle=window.showSaveFilePicker && await showSaveFilePicker({suggestedName:filename})
    const res=await fetch('/backup?person='+person)
    if(!res.ok) throw Error('Finish the run before backing up.')
    if(handle) {
      await res.body.pipeTo(await handle.createWritable())
      $('backupNote').textContent='Backup saved'
    } else {
      const a=document.createElement('a')
      a.href=URL.createObjectURL(await res.blob())
      a.download=filename
      a.click()
      setTimeout(()=>URL.revokeObjectURL(a.href),30000)
      $('backupNote').textContent='Check your downloads'
    }
  } catch(e) {
    if(e.name!=='AbortError') warn('Backup failed. '+e.message)
  } finally {
    backingUp=false
    lock()
  }
}
function chooseStudy(id, sequence='') {
  const study=studies.find(s=>s.id==id)
  studyId=study?.id ?? null
  $('studyPicker').value=studyId || ''
  $('studyForm').hidden=!!study || !person && !id
  $('studyNote').textContent=study?.description || ''
  $('studyName').value=''
  $('description').value=''
  $('filter').value=''
  pages=[]
  load(study?.sequence || sequence)
  if(study) $('runName').placeholder=study.name
}
$('studyPicker').onchange=e=>{chooseStudy(e.target.value);refresh()}
$('newStudy').onclick=()=>{chooseStudy('new',loaded);$('studyName').focus();refresh()}
$('storeStudy').onclick=async()=>{
  const name=$('studyName').value.trim()
  if (!name || !loaded) return warn('Enter an experiment name and choose a saved sequence.')
  const result=await post('/studies?person='+person,{name,description:$('description').value,sequence:Number(loaded)})
  if(result) {await refresh();chooseStudy(result.id);await refresh()}
}

const editing = location.pathname === '/sequences'
const experimenting = location.pathname === '/experiments'
if (editing || experimenting) {
  const title = editing ? 'Sequences' : 'Experiments'
  document.title = 'Envirolab · ' + title
  document.querySelector('h1').textContent = title
}
let catalog = [],
  outputs = {},
  selection = [],
  steps = [],
  loaded = '',
  dirty = true,
  running = false,
  ready = false
const label = k => outputs[k]?.label || k

function mark() {
  dirty = true
  $('play').disabled = true
  $('saved').textContent = loaded ? 'Edited · Save as a new version' : 'Save before running'
}

function duration(total) {
  const h = Math.floor(total / 3600),
    m = Math.floor(total % 3600 / 60),
    s = total % 60
  return [h ? h + 'h' : '', m ? m + 'm' : '', s || !total ? s + 's' : ''].filter(Boolean).join(' ')
}
let imported = false
const planned = new Timeline(experimenting ? 'runPreview' : 'preview', editing)
const recorded = new Timeline('recorded', false)
const fileFormat = 'envirolab-experiment-v1'
let sensors = [],
  trackQuery = '',
  trackVersion = 0,
  nextFetch = 0
planned.el.querySelector('.hint').textContent = experimenting ? 'Read-only sequence. The cursor follows confirmed holds and pauses during switching.' :
  'Click a relay block to toggle it. Drag a divider to adjust timing. Click the ruler to move the cursor or split a step.'

const eventFormat='envirolab-experiment-v4'
let gestureNames=[]
const sampleFormat='envirolab-experiment-v3'
const ruleFormat = 'envirolab-experiment-v2'
let readings = new Map(), supported = false
const sensorLabel = s => s.node + ' / ' + s.name
const matchesSensor = (s, r) => s.kind === 'Sensor' && s.id === r.sensor && s.unit === r.unit
const ruleReady = r => !r || supported && sensors.some(s => matchesSensor(s, r) &&
  (r.mode!=='gesture' || s.gestures?.includes(r.activate) && s.gestures.includes(r.deactivate))) && readings.has(r.sensor)
const validRule = r => r && (r.mode==='gesture'
  ? gestureNames.includes(r.activate) && gestureNames.includes(r.deactivate) && r.activate!==r.deactivate
  : ['while','advance'].includes(r.mode) && ['above','below'].includes(r.operator) && Number.isFinite(r.limit)) &&
  typeof r.sensor === 'string' && !!r.sensor && typeof r.unit === 'string' &&
  Object.keys(r).length === 5

function ruleControls(r, i) {
  const available = sensors.filter(s => s.kind === 'Sensor')
  const sources = available.filter(s=>s.gestures?.length>=2)
  const disabled = !supported || !available.length
  const select = (field, title, options) =>
    `<select data-field="${field}" aria-label="Step ${i+1} ${title}">${options.map(([value,text]) =>
      `<option value="${esc(value)}" ${value===(r?.[field] ?? '')?'selected':''}
        ${disabled && field==='mode' && value?'disabled':''}>${esc(text)}</option>`).join('')}</select>`
  const modes=[['','Timed'],['while','Relays on while'],['advance','End step when']]
  if (sources.length || r?.mode==='gesture') modes.push(['gesture','Gesture ON/OFF'])
  const mode = select('mode','action',modes)
  if (!r) return mode
  if (r.mode==='gesture') {
    const options=sources.map(s=>[s.id,s.node])
    const selected=sources.find(s=>matchesSensor(s,r))
    if (!selected) options.unshift([r.sensor,'Unavailable · '+r.sensor])
    const events=(selected?.gestures || gestureNames).map(name=>[name,name])
    const hint=r.activate===r.deactivate ? 'Choose different events.' :
      'Checked relays start OFF and reset when this step ends.'
    return mode + select('sensor','gesture controller',options) +
      '<label>ON '+select('activate','ON event',events)+'</label>' +
      '<label>OFF '+select('deactivate','OFF event',events)+'</label><small>'+hint+'</small>'
  }
  const choices = available.map(s => [s.id,sensorLabel(s)])
  if (!available.some(s => matchesSensor(s,r))) {
    choices.unshift([r.sensor,'Unavailable · '+r.sensor])
  }
  return mode + select('sensor','sensor',choices) + select('operator','comparison',[['above','above'],['below','below']]) +
    `<label><input type="number" step="any" data-field="limit" aria-label="Step ${i+1} limit"
      placeholder="Limit" value="${r.limit ?? ''}">${esc(r.unit)}</label>` +
    (r.mode==='while' ? '<small>Checked relays only</small>' : '<small>Duration is the maximum wait</small>')
}

function showRules() {
  const same = steps.every(s=>(s.interval||1)===(steps[0].interval||1))
  const summary=same && steps.length ? '<p>Average every '+duration(steps[0].interval||1)+' throughout</p>' : ''
  set('rules',summary+steps.map(({condition:r},i) => {
    const cadence='Step '+(i+1)+(same?'':' · Average every '+duration(steps[i].interval||1))
    if (!r) return same ? '' : '<p>'+cadence+'</p>'
    const sensor = sensors.find(s => matchesSensor(s,r))
    if (r.mode==='gesture') return `<p>${cadence} · ${esc(sensor?.node || r.sensor)} · ON with <b>${esc(r.activate)}</b> · OFF with <b>${esc(r.deactivate)}</b> · ${ruleReady(r)?'Starts OFF':'Events unavailable'}</p>`
    const action = r.mode==='while' ? 'Checked relays on while' : 'End step when'
    const reading = ruleReady(r) ? readings.get(r.sensor)+' '+r.unit : 'Reading unavailable'
    return `<p>${cadence} · ${action} ${esc(sensor ? sensorLabel(sensor) : r.sensor)}
      ${r.operator} ${r.limit} ${esc(r.unit)} · ${esc(reading)}</p>`
  }).join(''))
}

function scaled(seconds) {
  return Number((seconds / planned.unit).toFixed(4))
}

function totalSeconds() {
  return steps.reduce((sum, s) => sum + s.seconds, 0)
}

function syncLength() {
  const unit = planned.unit
  $('lengthUnit').textContent = unit === 60 ? 'min' : 'sec'
  $('length').max = 86400 / unit
  $('length').min = steps.length / unit
  $('length').value = scaled(totalSeconds())
  $('resize').disabled = true
  $('resizeHint').textContent = 'Resizes all steps proportionally, rounded to whole seconds.'
}

$('scale').onchange = () => {
  planned.unit = Number($('scale').value)
  recorded.unit = planned.unit
  recorded.el.querySelector('select').value = String(planned.unit)
  recorded.paint()
  draw()
  lock()
}

$('length').oninput = () => {
  const seconds = Math.round(Number($('length').value) * planned.unit)
  const valid = seconds >= steps.length && seconds <= 86400 && steps.every(s => s.seconds > 0)
  $('resize').disabled = !valid || seconds === totalSeconds()
  $('resizeHint').textContent = !valid ?
    'Allow at least one second per step and no more than 24 hours.' :
    'Apply to resize all steps proportionally to ' + duration(seconds) + '.'
  lock()
}
$('length').onkeydown = event => {
  if (event.key === 'Enter') $('resize').click()
  if (event.key === 'Escape') { syncLength(); lock() }
}
$('resize').onclick = () => {
  const target = Math.round(Number($('length').value) * planned.unit)
  const original = totalSeconds()
  // Round cumulative boundaries to preserve the exact requested total.
  let elapsed = 0, previous = 0
  steps.forEach((s, i) => {
    elapsed += s.seconds
    const end = clamp(Math.round(elapsed * target / original), previous + 1,
      target - (steps.length - 1 - i))
    s.seconds = end - previous
    previous = end
  })
  planned.t = Math.round(planned.t * target / original)
  mark()
  draw()
  lock()
}

function preview() {
  syncLength()
  const valid = steps.every(s => Number.isInteger(s.seconds) && s.seconds > 0 && s.seconds <= 86400)
  planned.el.hidden = !valid
  if (!valid) {
    $('duration').textContent = 'Enter whole seconds from 1 to 86,400';
    return
  }
  let length = 0
  const boundaries = steps.map(s => {
    const t = length;
    length += s.seconds;
    return t
  })
  const tracks = selection.map(key => ({
    key,
    node: outputs[key]?.node || key.split('/')[0],
    name: outputs[key]?.name || key,
    kind: 'Relay',
    points: steps.map((s, i) => [boundaries[i], s.on.includes(key) ? (['while','gesture'].includes(s.condition?.mode) ? 'IF' : 'ON') : 'OFF'])
  }))
  planned.update({
    length,
    boundaries,
    tracks: [...tracks, ...sensors]
  })
  $('duration').textContent = duration(length) + ' of 24h programmed'
}

// The server starts each hold after the device reports its state. Never
// extrapolate past a step boundary or keep moving through a connection loss.
let source = null, sample = null, animation = null

function animateClock() {
  if (!sample || !running) return
  const elapsed = Math.max(0, (performance.now() - sample.at) / 1000)
  const i = sample.step - 1
  const end = planned.data?.boundaries[i+1] ?? planned.length ?? sample.position + (sample.seconds || 0)
  const holding = sample.phase === 'Holding'
  const stale = elapsed > 2
  const position = holding ? Math.min(end, sample.position + Math.min(elapsed, 2)) : sample.position
  if (experimenting) planned.seek(position, true)
  const label = stale ? 'Waiting for clock' : sample.phase
  const left = holding && !stale ? ' · ' + Math.ceil(end - position) + ' s' : ''
  const summary = 'Run #' + sample.id + ' · Step ' + sample.step + ' of ' + sample.total + ' · ' + label + left
  if ($('summary').textContent !== summary) $('summary').textContent = summary
  if (!stale) animation = requestAnimationFrame(animateClock)
}

function acceptSample(p) {
  if (!p || !running || (sample?.id === p.id && p.sample_ms <= sample.sample_ms)) return
  const stamp = performance.now()
  const age = clamp(Date.now() - p.sample_ms, 0, 2000)
  sample = {...p, at:stamp - age}
  planned.sheet.querySelectorAll('.clip').forEach(c =>
    c.classList.toggle('current', Number(c.dataset.index) === p.step - 1))
  cancelAnimationFrame(animation)
  animateClock()
}

function showProgress(p) {
  if (sample && sample.id !== p?.id) {
    source?.close()
    source = null
    sample = null
    cancelAnimationFrame(animation)
    // Edits and split positions are always whole seconds.
    if (experimenting) planned.seek(Math.round(planned.t))
  }
  if (!p) return
  acceptSample(p)
  if (source) return
  const stream = new EventSource('/clock/' + p.id)
  source = stream
  stream.onmessage = event => {
    if (source !== stream) return
    const update = JSON.parse(event.data)
    if (update) acceptSample(update)
    else {
      stream.close()
      refresh()
    }
  }
}

async function showHistory(run) {
  const query = run ? '?run=' + run.id : ''
  const cacheKey = query + (run?.end || '')
  if (cacheKey === trackQuery && Date.now() < nextFetch) return
  const version = ++trackVersion
  trackQuery = cacheKey
  nextFetch = Date.now() + 5000
  try {
    const response = await fetch('/tracks' + query, {
      signal: AbortSignal.timeout(12000)
    })
    if (!response.ok) throw Error()
    const data = await response.json()
    if (version !== trackVersion) return
    const changed = recorded.run !== query
    if (changed) {
      recorded.zoom = 1;
      recorded.t = 0;
      recorded.run = query
    }
    recorded.update(data)
    const description = run ? 'Run #' + run.id + ' · ' + run.name : 'Last 15 minutes'
    recorded.el.querySelector('.hint').textContent = description + ' · From ' + time(data.start) +
      ' NZ · Reported states and readings. Drag the cursor to inspect values.'
    $('runNote').textContent = run ? 'Run #' + run.id + (run.sequence_id ? ' · Sequence #' + run
      .sequence_id : ' · Manual') + ' · ' + time(run.start) + ' – ' + (run.end ? time(run.end) :
      'recording') : 'All events · Newest first'
    if (run?.end) nextFetch = Infinity
  } catch {
    if (version === trackVersion) {
      recorded.sheet.innerHTML = '<p>Unable to load reports. Retrying…</p>'
      recorded.data = null
      recorded.el.querySelector('.hint').textContent = ''
    }
  }
}

function newDraft() {
  if (dirty && $('title').value.trim() && !confirm('Discard your unsaved edits and create a new sequence?'))
    return
  load('');
  warn('');
  $('title').focus()
}
$('new').onclick = newDraft
$('download').onclick = () => {
  const plan = catalog.find(c => c.id == loaded)
  if (!plan || dirty) return
  const file = {
    format: plan.steps.some(s=>s.condition?.mode==='gesture') ? eventFormat : plan.steps.some(s=>s.interval) ? sampleFormat : plan.steps.some(s=>s.condition) ? ruleFormat : fileFormat,
    name: plan.name,
    outputs: plan.outputs,
    steps: plan.steps
  }
  const url = URL.createObjectURL(new Blob([JSON.stringify(file, null, 2)], {
    type: 'application/json'
  }))
  const a = document.createElement('a')
  a.href = url
  a.download = (plan.name.replace(/[^a-z0-9_-]+/gi, '-') || 'experiment') + '-v' + plan.id + '.json'
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
$('open').onclick = () => $('file').click()
$('file').onchange = async e => {
  const file = e.target.files[0];
  e.target.value = ''
  if (!file || running) return
  try {
    if (file.size > 1000000) throw Error('File exceeds 1 MB.')
    const plan = JSON.parse(await file.text())
    const keys = plan.outputs
    if (![fileFormat,ruleFormat,sampleFormat,eventFormat].includes(plan.format) || typeof plan.name !== 'string' || !plan.name.trim() || plan.name
      .length > 80 ||
      !Array.isArray(keys) || !keys.length || keys.length > 32 || new Set(keys).size !== keys.length ||
      !keys.every(k => typeof k === 'string' && k.length < 200) ||
      !Array.isArray(plan.steps) || !plan.steps.length || plan.steps.length > 100 ||
      plan.steps.some(s => Object.keys(s).some(k=>!['interval','condition','seconds','on'].includes(k)) ||
        (s.interval !== undefined && (![sampleFormat,eventFormat].includes(plan.format) || !Number.isInteger(s.interval) || s.interval<1 || s.interval>86400)) ||
        (s.condition !== undefined && (plan.format === fileFormat || s.condition?.mode==='gesture' && plan.format!==eventFormat || !validRule(s.condition))) ||
        !Number.isInteger(s.seconds) || s.seconds < 1 || !Array.isArray(s.on) ||
        !s.on.every(k => keys.includes(k)) || new Set(s.on).size !== s.on.length) ||
      plan.steps.reduce((a, b) => a + b.seconds, 0) > 86400) throw Error('Invalid Envirolab sequence.')
    if (running) return
    if (dirty && $('title').value.trim() && !confirm('Replace the unsaved draft with this file?')) return
    const match = catalog.find(c => c.name === plan.name && JSON.stringify(c.outputs) === JSON.stringify(
        keys) &&
      c.steps.length === plan.steps.length && c.steps.every((s, i) => s.seconds === plan.steps[i]
        .seconds && (s.interval||1)===(plan.steps[i].interval||1) && JSON.stringify(s.on) === JSON.stringify(plan.steps[i].on) &&
        JSON.stringify(s.condition) === JSON.stringify(plan.steps[i].condition)))
    if (match) {
      load(match.id);
      warn('');
      return
    }
    loaded = '';
    $('library').value = '';
    $('title').value = plan.name
    selection = keys;
    steps = plan.steps
    imported = true;
    planned.t = 0;
    planned.zoom = 1;
    mark();
    draw();
    lock()
    warn(keys.every(k => Object.hasOwn(outputs, k)) ? '' :
      'Some original relays are unavailable. Running is disabled.')
  } catch (err) {
    warn('Cannot open file. ' + err.message)
  }
}

function draw() {
  $('sensorHint').hidden = sensors.some(s=>s.kind==='Sensor')
  $('steps').innerHTML = steps.map((s, i) => `<div class="step" data-i="${i}"><b>${i+1}</b>
 <label><input aria-label="Step ${i+1} ${planned.unit===60?"minutes":"seconds"}" type="number" min="${1/planned.unit}" max="${86400/planned.unit}" step="any" value="${scaled(s.seconds)}"> ${planned.unit===60?"min":"sec"}</label>
 <div class="checks">${selection.map(k=>`<label><input type="checkbox" value="${esc(k)}" ${s.on.includes(k)?'checked':''}>${esc(label(k))}</label>`).join('')}</div>
 <label>Average every <select aria-label="Step ${i+1} averaging interval" data-interval>${[...new Set([1,5,10,15,30,60,120,300,600,s.interval||1])].sort((a,b)=>a-b).map(v=>`<option value="${v}" ${v===(s.interval||1)?'selected':''}>${v%60?v+' s':v/60+' min'}</option>`).join('')}</select></label>
 <div class="rule"><span>Condition</span>${ruleControls(s.condition,i)}</div>
 <button aria-label="Remove step ${i+1}" ${steps.length===1?'disabled':''}>×</button></div>`).join('')
  preview()
}

function load(id) {
  imported = false;
  planned.t = 0;
  planned.zoom = 1
  const plan = catalog.find(c => c.id == id)
  $('selectedPlan').value = plan ? String(plan.id) : ''
  if (experimenting) {
    $('runName').value = ''
    $('runName').placeholder = plan?.name || 'Defaults to sequence name'
    $('runPreview').hidden = !plan
    if(!plan) $('planInfo').textContent='Choose a sequence to preview its timing.'
    if (plan) {
      $('planInfo').textContent = plan.steps.length + ' steps · ' + duration(plan.steps.reduce((sum,s)=>sum+s.seconds,0)) + ' programmed · Switching adds time.'
    }
  }
  loaded = plan ? String(plan.id) : ''
  $('library').value = loaded
  $('title').value = plan?.name || ''
  selection = plan?.outputs || Object.keys(outputs)
  steps = plan ? structuredClone(plan.steps) : [{
    seconds: planned.unit === 60 ? 60 : 2,
    on: []
  }, {
    seconds: planned.unit === 60 ? 60 : 2,
    on: []
  }]
  dirty = !plan
  $('saved').textContent = plan ? 'Saved version #' + plan.id : 'New draft'
  draw();
  lock()
}

function lock() {
  const pendingLength = Math.round(Number($('length').value) * planned.unit) !== totalSeconds()
  $('useSequence').href = loaded && !dirty && !pendingLength ? '/experiments?sequence=' + loaded : '/experiments'
  $('runName').disabled = running
  $('selectedPlan').disabled = running || !!studyId
  if(running) $('backupNote').textContent=''
  $('backup').disabled = running || backingUp || !loggedIn
  $('logout').disabled = running || backingUp
  $('newStudy').disabled = $('studyPicker').disabled = running
  $('storeStudy').hidden = $('studyForm').hidden
  $('storeStudy').disabled = !loaded || running
  $('play').hidden = $('runLabel').hidden = !$('studyForm').hidden
  if (experimenting) showRules()
  $('play').disabled = backingUp || (person && !studyId) || !$('studyForm').hidden || !steps.every(s=>ruleReady(s.condition)) || !experimenting || running || !loaded || !selection.every(k => outputs[k]?.off)
  $('save').disabled = steps.some(s=>s.condition && (!supported || !validRule(s.condition) ||
    s.condition.mode!=='advance' && !s.on.length)) || !editing || pendingLength || !dirty || !selection.length
  $('draft').disabled = running
  $('library').disabled = running
  $('new').disabled = running
  $('open').disabled = running
  $('download').disabled = pendingLength || dirty || !loaded
  $('add').disabled = steps.length >= 100
}

function editor(data) {
  $('who').textContent = data.person
  studies = data.studies
  catalog = data.sequences
  const last = running
  running = !!data.progress
  gestureNames=data.gesture_names || []
  supported = data.sensor_conditions
  readings.clear()
  for (const n of data.nodes) for (const c of n.channels) {
    if (n.online && c.kind==='Sensor' && c.value!=null) readings.set(n.name+'/'+c.uid,c.value)
  }
  const nextSensors = data.nodes.flatMap(n => n.channels.filter(c => ['Input', 'Sensor'].includes(c.kind))
    .map(c => ({
      id: n.name+'/'+c.uid,
      gestures:c.gestures,
      node: n.label,
      name: c.label || c.name,
      kind: c.kind,
      unit: c.unit,
      points: []
    })))
  const relayLabels=data.nodes.flatMap(n=>n.channels.filter(c=>c.writable).map(c=>n.label+' / '+(c.label||c.name)))
  const sensorChange = JSON.stringify(nextSensors) !== JSON.stringify(sensors) ||
    JSON.stringify(relayLabels)!==JSON.stringify(Object.values(outputs).map(o=>o.label))
  sensors = nextSensors
  outputs = {}
  data.nodes.forEach(n => n.channels.filter(c => c.writable).forEach(c => {
    outputs[n.name + '/' + c.uid] = {
      node: n.label,
      name: c.label || c.name,
      label: n.label + ' / ' + (c.label || c.name),
      off: n.online && c.value === 'OFF'
    }
  }))
  set('library', '<option value="" disabled>Saved sequences</option>' + catalog.map(c =>
    `<option value="${c.id}">#${c.id} · ${esc(c.name)}</option>`).join(''))
  $('library').value = loaded
  const p = data.progress
  if (experimenting) {
    set('selectedPlan', '<option value="" disabled>Choose a sequence</option>' + catalog.map(c =>
      `<option value="${c.id}">#${c.id} · ${esc(c.name)}</option>`).join(''))
    set('studyPicker','<option value="">'+(person?'New experiment':'Quick run')+'</option>'+studies.map(s=>
      `<option value="${s.id}">${esc(s.name)} · #${s.id}</option>`).join(''))
    $('studyPicker').value=studyId || ''
    const requested = new URLSearchParams(location.search).get('sequence')
    if (p && p.person===person && (loaded != p.experiment || studyId!==p.study)) chooseStudy(p.study,p.experiment)
    else if (!ready) chooseStudy(requested ? null : studies[0]?.id,requested)
    $('selectedPlan').value = loaded
    ready = true
  }
  if (editing && !ready && !imported && Object.keys(outputs).length) {
    ready = true;
    if (!p && !loaded && !$('title').value) load('')
  }
  if (editing && !loaded && !imported && Object.keys(outputs).some(k => !selection.includes(k))) {
    selection = [...new Set([...selection, ...Object.keys(outputs)])];
    draw()
  }
  set('runAction', p ?
    `<button class="stop" data-url="/runs/${p.id}/stop">Stop run</button>` :
    '<span class="badge">Unloaded bench only</span>')
  if (editing && sensorChange) draw()
  if ((editing || experimenting && loaded) && (sensorChange || last && !running)) preview()
  if (!editing) showProgress(p)
  else if (p) $('summary').textContent = 'Run #'+p.id+' active · Editing locked during run'
  set('live', !loaded ? '' : !running && !selection.every(k => outputs[k]
      ?.off) ? 'All listed relays must be online and OFF before starting.' : '')
  lock()
}
$('selectedPlan').onchange = e => {load(e.target.value);warn('')}
$('library').onchange = e => {
  if (dirty && $('title').value.trim() && !confirm('Discard unsaved edits?')) {
    e.target.value = loaded;
    return
  }
  load(e.target.value);
  warn('')
}
$('title').oninput = () => {
  mark();
  lock()
}
$('add').onclick = () => {
  steps.push({
    seconds: planned.unit === 60 ? 60 : 2,
    on: []
  });
  mark();
  draw();
  lock()
}
$('steps').onclick = e => {
  if (e.target.tagName === 'BUTTON') {
    steps.splice(+e.target.closest('.step').dataset.i, 1);
    mark();
    draw();
    lock()
  }
}
$('steps').onchange = e => {
  if (e.target.type === 'number' && !e.target.dataset.field) e.target.value = scaled(steps[e.target.closest('.step').dataset.i].seconds)
}
$('steps').oninput = e => {
  const el = e.target.closest('.step'),
    s = steps[el.dataset.i]
  if(e.target.hasAttribute('data-interval')) {
    s.interval=Number(e.target.value)
    mark()
    lock()
    return
  }
  const field = e.target.dataset.field
  if (field) {
    const value = e.target.value
    if (field === 'mode' && !value) delete s.condition
    else if (field==='mode' && value==='gesture') {
      const source=sensors.find(s=>s.gestures?.length>=2)
      s.condition={mode:value,sensor:source.id,unit:source.unit,activate:source.gestures[0],deactivate:source.gestures[1]}
    } else if (field === 'mode' && (!s.condition || s.condition.mode==='gesture')) {
      const sensor = sensors.find(s=>s.kind==='Sensor')
      s.condition = {mode:value,sensor:sensor.id,unit:sensor.unit,operator:'above',limit:null}
    } else {
      s.condition[field] = field==='limit' ? (value ? Number(value) : null) : value
      if (field==='sensor') {
        s.condition.unit = sensors.find(s=>s.id===value).unit
        if (s.condition.mode!=='gesture') s.condition.limit = null
      }
    }
    if (field!=='limit') el.querySelector('.rule').innerHTML = ruleControls(s.condition,Number(el.dataset.i))
    mark()
    preview()
    lock()
    return
  }
  s.seconds = Math.round(Number(el.querySelector('input[type=number]').value) * planned.unit)
  s.on = [...el.querySelectorAll('input:checked')].map(x => x.value)
  mark();
  preview();
  lock()
}
$('save').onclick = async () => {
  const name = $('title').value.trim()
  if (!name || steps.length > 100 || steps.some(s => !Number.isInteger(s.seconds) || s.seconds < 1) ||
    steps.reduce((sum, s) => sum + s.seconds, 0) > 86400) {
    warn('Enter a sequence name and 1–100 steps of whole seconds, up to 24 hours total.');
    return
  }
  const result = await post('/sequences?person='+person, {
    name,
    outputs: selection,
    steps
  })
  if (result) {
    await refresh();
    load(result.id);
    warn('')
  }
}
$('play').onclick = async () => {
  if (!experimenting || !loaded || running || $('play').disabled) return
  const result = await post('/sequences/' + loaded + '/runs', {
    person,study:studyId,
    name: $('runName').value.trim() || studies.find(s=>s.id===studyId)?.name || '',
    unloaded: $('play').value === 'unloaded'
  })
  if (result) {
    const option = new Option('Run #'+result.id,result.id)
    if (![...$('filter').options].some(o=>o.value==result.id)) $('filter').add(option)
    $('filter').value = result.id
    pages = []
    refresh()
  }
}

// Keep the controls mounted while live readings change.
const dashboard = !editing && !experimenting
$('past').open = experimenting
$('past').ontoggle = () => {
  if (dashboard && $('past').open) refresh()
}

function device(n) {
  const channels = n.channels.map(c => {
    const writable = c.writable
    const control = writable ? `<button data-url="/relay/${esc(n.name)}/${esc(c.uid)}" disabled></button>` : ''
    return `<div class="channel">
      <div><small>${esc(c.kind)}</small><b title="${esc(c.name)}">${esc(c.label || c.name)}</b></div>
      <div class="actions"><span class="measurement"></span>${control}</div>
    </div>`
  }).join('')
  return `<article>
    <div class="row"><h2 title="${esc(n.name)}">${esc(n.label)}</h2><span class="connection"></span></div>
    ${channels || '<p>Waiting for the first report…</p>'}
    <a target="_blank" rel="noopener" href="http://${esc(n.host)}/">Device page ↗</a>
  </article>`
}

function renderDevices(nodes) {
  set('devices', nodes.map(device).join('') || '<article>No devices configured</article>')
  nodes.forEach((n, i) => {
    const card = $('devices').children[i]
    const connection = card.querySelector('.connection')
    connection.textContent = n.online ? 'Online' : 'Offline'
    connection.title = !n.online && n.offline_since ? 'Offline since ' + time(n.offline_since) : n.host
    card.classList.toggle('offline', !n.online)
    const channels = card.querySelectorAll('.channel')
    n.channels.forEach((c, j) => {
      const row = channels[j]
      const value = row.querySelector('.measurement')
      const missing = !n.online || c.value == null
      const on = !missing && c.value === 'ON'
      const reading = missing ? (n.online ? 'No data' : '—') : c.value + (c.unit ? ' ' + c.unit : '')
      if (value.textContent !== reading) value.textContent = reading
      value.title = c.time ? 'Last report ' + time(c.time) : 'Awaiting report'
      row.classList.toggle('missing', missing && n.online)
      row.classList.toggle('energised', on && c.kind === 'Relay')
      const button = row.querySelector('button')
      if (button) {
        const action = on ? 'Turn off' : 'Turn on'
        if (button.textContent !== action) button.textContent = action
        button.dataset.on = String(!on)
        button.disabled = missing || busy || running
        button.title = running ? 'Controlled by the active experiment' : ''
      }
    })
  })
}

function showGestures(data) {
  $('gestures').hidden = !data.gestures
  if (!data.gestures) return
  const online = data.nodes.some(n=>n.online && n.channels.some(c=>c.name==='Received gesture and touch events'))
  $('gestureStatus').textContent = online ? 'Newest first' : 'Offline'
  set('gestureFeed',data.gestures.map(e=>{
    const stamp=time(e.time)
    const label=data.nodes.find(n=>n.name===e.node)?.label || e.node
    return `<div><b>${esc(e.value)}</b><span>${esc(label)}</span><time>${esc(stamp)}.${esc(e.time.slice(20,23))}</time></div>`
  }).join('') || '<p>Waiting for a gesture or touch…</p>')
}

function monitor(test) {
  $('endurance').hidden = !test || test.state === 'Stopped'
  if (!test) return
  const done = Date.parse(test.start) + test.seconds * 1000
  const healthy = ['Running', 'Passed'].includes(test.state) && !test.gaps
  const timing = test.state === 'Running' ? 'Expected finish ' + time(done) : 'Last update ' + time(test
    .updated)
  const stats = test.nodes.map(n => {
    const virtual = n.longest !== null
    const detail = virtual ? n.samples.toLocaleString() + ' samples' : n.online ? 'Connected' :
      'Disconnected'
    const note = virtual ? 'Longest interval ' + n.longest.toFixed(2) + ' s' :
      'Physical ESP32 · Read only'
    return `<div><small>${esc(n.name)}</small><b>${esc(detail)}</b><p>${esc(note)}</p></div>`
  }).join('')
  set('endurance', `<div class="row"><h2>Acquisition test</h2><span class="badge ${healthy?'online':'gap'}">${esc(test.state)}</span></div>
 <p>${duration(test.elapsed)} of ${duration(test.seconds)} · ${timing} · ${test.gaps} recorded gaps</p>
 <progress aria-label="Test progress" value="${test.elapsed}" max="${test.seconds}"></progress>
 <div class="metrics">${stats}</div>
 <p class="foot">Simulated sensor readings are stored separately from experiment data.</p>`)
}
async function refresh() {
  const id = ++seq,
    query = $('filter').value ? '?run=' + $('filter').value : ''
  try {
    const cursor = pages.length ? (query ? '&' : '?') + 'before=' + pages.at(-1) : ''
    const r = await fetch('/status' + query + cursor + ((query||cursor)?'&':'?')+'person='+person, {
        signal: AbortSignal.timeout(3500)
      }),
      data = await r.json()
    if (id !== seq) return
    if (r.status===404) {if (query) {$('filter').value='';pages=[];return} return exitWorkspace()}
    if(!r.ok) throw Error()
    editor(data)
    monitor(data.endurance)
    const {
      nodes,
      runs,
      events
    } = data
    $('health').textContent = 'Connected'
    $('health').classList.remove('lost')
    if (!running) {
      const offline = nodes.filter(n => !n.online).length
      const total = nodes.length + (nodes.length === 1 ? ' device' : ' devices')
      const missing = nodes.filter(n=>n.online).flatMap(n=>n.channels).filter(c=>c.value==null).length
      $('summary').textContent = offline ? offline + ' of ' + total + ' offline' :
        missing ? missing + ' channels awaiting data' : total + ' online'
    }
    if (dashboard) {
      renderDevices(nodes)
      showGestures(data)
    }
    if (editing || !$('past').open) return
    $('past').querySelector('summary').textContent=person ? 'Run history' : 'Recent activity and run history'
    const listed=studyId ? runs.filter(r=>r.study===studyId) : runs
    const selected = $('filter').value
    const scoped=!!(person || studyId)
    $('history').hidden=scoped && !listed.length
    $('emptyRuns').hidden=!$('history').hidden
    if($('history').hidden) return
    set('filter', (scoped?'':'<option value="">All events</option>') + listed.map(r =>
      `<option value="${r.id}">#${r.id} · ${time(r.start)} · ${esc(r.name)}</option>`).join(''))
    if(scoped && !listed.some(r=>r.id==selected)){
      $('filter').value=listed[0].id
      pages=[]
      return refresh()
    }
    $('filter').value = selected
    $('csv').href = '/events.csv' + query
    const run = runs.find(r => r.id == selected)
    $('reuse').hidden = !experimenting || !run?.sequence_id || running
    $('reuse').onclick = () => {
      chooseStudy(run.study,run.sequence_id);
      $('experiment').scrollIntoView()
    }
    showHistory(run)
    const elapsed = e => run ? ' · +' + ((Date.parse(e.time) - Date.parse(run.start)) / 1000).toFixed(3) +
      ' s' : ''
    oldest = events.at(-1)?.id
    $('older').disabled = !data.older
    $('newer').disabled = !pages.length
    $('page').textContent = 'Page ' + (pages.length + 1)
    set('events', events.map(e =>
      `<tr class="${e.kind==='Gap'?'gap':e.kind==='Resume'?'resume':''}"><td title="${esc(e.time)}">${time(e.time)}.${e.time.slice(20,23)}${elapsed(e)}</td><td title="${esc(e.node)}">${esc(e.node_label || e.node)}</td><td>${esc(e.kind)}</td><td title="${esc(e.channel)}">${esc(e.channel_label || e.channel)}</td><td><strong>${esc(e.value)} ${esc(e.unit)}</strong>${e.samples==null?'':'<br>Mean · '+e.samples+' readings / '+e.window_s+' s · '+esc(e.quality)}</td></tr>`
      ).join('') || '<tr><td colspan="5">No events recorded</td></tr>')
  } catch (e) {
    if (id === seq) {
      $('health').textContent = 'Portal offline'
      $('health').classList.add('lost');
      $('summary').textContent = 'Retrying connection…';
      set('devices', '<article>Live controls unavailable</article>');
      $('gestureStatus').textContent='Offline'
      $('endurance').hidden = true;
      $('play').disabled = true
    }
  }
}
async function post(url, body) {
  if (busy) return
  $('backupNote').textContent=''
  busy = true;
  warn('');
  document.querySelectorAll('button:not(:disabled)').forEach(b => {
    b.dataset.busy = '1';
    b.disabled = true
  })
  try {
    const r = await fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Envirolab': '1'
      },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(6500)
    })
    if (!r.ok) throw Error((await r.json()).detail)
    return await r.json()
  } catch (e) {
    warn(e.message + ' Check the reported state before retrying.')
  } finally {
    busy = false;
    document.querySelectorAll('button[data-busy]').forEach(b => {
      b.disabled = false;
      delete b.dataset.busy
    });

    await refresh()
  }
}
document.addEventListener('click', e => {
  const b = e.target.closest('[data-url]');
  if (!b) return
  const on = b.dataset.on === 'true'
  if (on && !confirm('Confirm all loads are disconnected before turning on this bench relay.')) return
  post(b.dataset.url, {
    on
  })
})
function turnPage() {
  document.querySelector('.scroll').scrollTop = 0;
  refresh()
}
$('filter').onchange = () => {
  pages = [];
  turnPage()
}
$('older').onclick = () => {
  if (oldest) {
    pages.push(oldest);
    turnPage()
  }
}
$('newer').onclick = () => {
  pages.pop();
  turnPage()
}
async function poll() {
  await refresh();
  setTimeout(poll, 1000)
}
if(loggedIn) poll()
