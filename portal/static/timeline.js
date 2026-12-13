// Both editors and history use seconds from the beginning of the displayed interval.
function timestamp(t, decimals = 0) {
  const units = 10 ** decimals,
    ticks = Math.round(t * units)
  const sec = Math.floor(ticks / units),
    pad = v => String(v).padStart(2, '0')
  return [Math.floor(sec / 3600), Math.floor(sec / 60) % 60, sec % 60].map(pad).join(':') +
    (decimals ? '.' + String(ticks % units).padStart(decimals, '0') : '')
}
const clamp = (n, a, b) => Math.max(a, Math.min(b, n))
class Timeline {
  constructor(id, editable) {
    this.el = document.getElementById(id)
    this.editable = editable
    this.unit = 60
    this.zoom = 1
    this.t = 0
    this.el.className = 'timeline'
    this.el.innerHTML = `<div class="tools"><div><output class="timer"></output></div>
    <div>${editable?'<button type="button" data-tool="split">Split step</button>':'<select aria-label="Recorded time scale"><option value="1">Seconds</option><option value="60" selected>Minutes</option></select>'}
    <button type="button" data-tool="out" aria-label="Zoom out">−</button>
    <button type="button" data-tool="fit">Fit</button>
    <button type="button" data-tool="in" aria-label="Zoom in">+</button></div></div>
    <div class="viewport"><div class="sheet"></div></div><p class="hint"></p>`
    if (!editable) this.el.querySelector('select').onchange = e => {
      this.unit = Number(e.target.value)
      this.paint()
    }
    this.view = this.el.querySelector('.viewport')
    this.sheet = this.el.querySelector('.sheet')
    this.el.addEventListener('click', e => this.click(e))
    this.view.onpointerdown = e => this.down(e)
    this.view.onpointermove = e => this.move(e)
    this.view.onpointerup = e => this.up(e)
    this.view.onpointercancel = () => {
      this.drag = null;
      this.paint()
    }
    this.el.onkeydown = e => {
      if (e.target.classList.contains('ruler') && ['ArrowRight', 'ArrowLeft', 'Home', 'End'].includes(e
          .key)) {
        e.preventDefault()
        this.seek(e.key === 'Home' ? 0 : e.key === 'End' ? this.length : this.t + (e.key ===
          'ArrowRight' ? 1 : -1), true)
      }
    }
    new ResizeObserver(() => this.paint()).observe(this.view)
  }
  update(data) {
    this.data = data
    this.length = data.length
    this.paint()
  }
  paint() {
    if (!this.data || !this.view.clientWidth) return
    const {
      tracks,
      length,
      gaps = []
    } = this.data
    if (!length || !tracks.length) {
      this.sheet.innerHTML = '<p style="padding:12px">No channel reports in this interval.</p>'
      return
    }
    const names = parseFloat(getComputedStyle(this.el).getPropertyValue('--names'))
    this.w = Math.max(60, this.view.clientWidth - names) * this.zoom
    this.names = names
    this.sheet.style.width = names + this.w + 'px'
    const spacing = length * 84 / this.w / this.unit
    const step = ([.001,.002,.005,.01,.02,.05,.1,.2,.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 14400, 21600,
      43200, 86400
    ].find(x => x >= spacing) || 86400) * this.unit
    const major = step * this.w / length
    this.sheet.style.setProperty('--major', major + 'px')
    this.sheet.style.setProperty('--minor', major / 5 + 'px')
    let ticks = ''
    for (let i = 0; i * major < this.w - 37; i++) {
      ticks += `<span class="tick" style="left:${i*major}px">${Number((i*step/this.unit).toFixed(3))}${this.unit===60?" min":" s"}</span>`
    }
    let html =
      `<div class="lane axis"><div class="name">Channel</div><div class="ruler" role="slider" aria-label="Time cursor" tabindex="0" aria-valuemin="0" aria-valuemax="${length}">${ticks}<i></i></div></div>`
    tracks.forEach((row, index) => {
      let body = ''
      if (row.kind === 'Sensor') body = this.line(row)
      else row.points.forEach(([start, value], i) => {
        const end = row.points[i + 1]?.[0] ?? length
        if (end <= start) return
        const on = value === 'ON' || value === 'IF',
          text = value ?? 'No data',
          width = (end - start) * this.w / length
        const edit = this.editable && row.key
        const tag = edit ? 'button' : 'div'
        const desc = esc(row.name + ' · ' + timestamp(start, edit ? 0 : 3) + ' – ' + timestamp(end,
          edit ? 0 : 3) + ' · ' + text)
        body +=
          `<${tag} data-index="${i}" class="clip ${on?'on':''} ${value==='IF'?'conditional':''} ${row.kind==='Input'?'binary':''} ${value===null?'unknown':''}"
      ${edit?'type="button" data-lane="'+index+'" data-step="'+i+'" aria-pressed="'+on+'"':''}
      style="left:${100*start/length}%;width:${100*(end-start)/length}%" title="${desc}" aria-label="${desc}">${width>56?text:''}${edit&&width>112?' · '+duration(end-start):''}</${tag}>`
      })
      if (!row.points.length) body = '<div class="empty">Recorded during runs</div>'
      body += gaps.map(t => `<i class="break" title="Data gap" style="left:${100*t/length}%"></i>`)
        .join('')
      html +=
        `<div class="lane"><div class="name" title="${esc(row.node+' / '+row.name)}"><small>${esc(row.node)}</small><b>${esc(row.name)}</b><span class="readout"></span></div><div class="strip">${body}</div></div>`
    })
    if (this.editable && !running) {
      this.data.boundaries.slice(1).forEach((t, i) => {
        html +=
          `<span class="handle" data-edge="${i}" title="Drag to adjust adjacent holds" style="left:${names+t*this.w/length}px"></span>`
      })
    }
    this.sheet.innerHTML = html + '<div class="playhead"></div>'
    this.seek(this.t)
  }
  line(row) {
    const values = row.points.map(p => p[1]).filter(v => v !== null)
    if (!values.length) return ''
    const low = Math.min(...values),
      high = Math.max(...values)
    let d = '',
      dots = '',
      draw = false
    for (const [t, v] of row.points) {
      if (v === null) {
        draw = false;
        continue
      }
      const x = t * this.w / this.length,
        y = low === high ? 36 : 61 - (v - low) * 50 / (high - low)
      d += (draw ? 'L' : 'M') + x.toFixed(2) + ' ' + y.toFixed(2)
      if (!draw || values.length < 100) dots += `<circle cx="${x}" cy="${y}" r="2.5"/>`
      draw = true
    }
    return `<svg viewBox="0 0 ${this.w} 72" preserveAspectRatio="none" fill="#2569b0"><title>${esc(low+' – '+high+' '+row.unit)}</title><path d="${d}" fill="none" stroke="#2569b0" stroke-width="2"/>${dots}</svg>`
  }
  seek(t, follow = false) {
    const ruler = this.sheet.querySelector('.ruler')
    if (!ruler) return
    this.t = clamp(t, 0, this.length)
    const px = this.t * this.w / this.length
    this.el.querySelector('.timer').textContent = timestamp(this.t, this.editable ? 0 : 3) + ' / ' +
      timestamp(this.length, this.editable ? 0 : 3)
    ruler.setAttribute('aria-valuenow', this.t)
    ruler.querySelector('i').style.left = px + 'px'
    this.sheet.querySelector('.playhead').style.left = this.names + px + 'px'
    if (follow && (px < this.view.scrollLeft || px > this.view.scrollLeft + this.view.clientWidth - this
        .names - 2)) {
      this.view.scrollLeft = px - (this.view.clientWidth - this.names) / 2
    }
    if (this.el.id === "runPreview" && running && this.lastSecond === Math.floor(this.t) && this.lastRuler === ruler) return
    this.lastRuler = ruler
    this.lastSecond = Math.floor(this.t)
    this.sheet.querySelectorAll('.readout').forEach((el, i) => {
      const row = this.data.tracks[i]
      const point = row.points.findLast(p => p[0] <= this.t)
      const value = point?.[1]
      el.textContent = !row.points.length ? 'Monitor' : value == null ? 'No data' : value + (row.unit ?
        ' ' + row.unit : '')
    })
    if (this.editable) this.el.querySelector('[data-tool=split]').disabled = !this.canSplit()
  }
  canSplit() {
    return !running && Number.isInteger(this.t) && steps.length < 100 && this.t > 0 && this.t < this.length && !this.data.boundaries
      .includes(this.t)
  }
  click(e) {
    const tool = e.target.dataset.tool
    if (tool === 'split' && this.canSplit()) {
      const i = this.data.boundaries.findLastIndex(t => t < this.t),
        left = this.t - this.data.boundaries[i]
      const right = structuredClone(steps[i])
      right.seconds -= left
      steps[i].seconds = left
      steps.splice(i + 1, 0, right)
      mark();
      draw();
      lock()
    } else if (['fit', 'in', 'out'].includes(tool)) {
      this.zoom = tool === 'fit' ? 1 : clamp(this.zoom * (tool === 'in' ? 2 : .5), 1, 128)
      this.paint();
      this.seek(this.t, true)
    } else if (this.editable && !running && e.target.dataset.step !== undefined) {
      const i = Number(e.target.dataset.step),
        key = this.data.tracks[e.target.dataset.lane].key
      const on = steps[i].on
      steps[i].on = on.includes(key) ? on.filter(x => x !== key) : [...on, key]
      this.t = this.data.boundaries[i]
      mark();
      draw();
      lock()
      this.sheet.querySelector(`[data-lane="${e.target.dataset.lane}"][data-step="${i}"]`)?.focus({
        preventScroll: true
      })
    }
  }
  down(e) {
    if (this.el.id === "runPreview" && running) return
    if (e.button !== 0 || !this.data || !this.length || this.editable && running) return
    const edge = e.target.dataset.edge
    if (edge === undefined && !e.target.closest('.ruler') && (this.editable || !e.target.closest('.strip')))
      return
    this.drag = {
      edge: edge === undefined ? null : Number(edge)
    }
    this.view.setPointerCapture(e.pointerId)
    this.move(e)
  }
  move(e) {
    if (!this.drag) return
    const ruler = this.sheet.querySelector('.ruler')
    if (!ruler) return
    let t = (e.clientX - ruler.getBoundingClientRect().left) * this.length / this.w
    if (this.editable) t = Math.round(t)
    const i = this.drag.edge
    if (i !== null) {
      const b = this.data.boundaries
      t = clamp(t, b[i] + 1, (b[i + 2] ?? this.length) - 1)
      this.sheet.querySelector('[data-edge="' + i + '"]').style.left = this.names + t * this.w / this
        .length + 'px'
    }
    this.seek(t)
  }
  up(e) {
    if (!this.drag) return
    this.move(e)
    const i = this.drag.edge
    this.drag = null
    if (i === null || running) return
    const b = this.data.boundaries
    steps[i].seconds = this.t - b[i]
    steps[i + 1].seconds = (b[i + 2] ?? this.length) - this.t
    mark();
    draw();
    lock()
  }
}
