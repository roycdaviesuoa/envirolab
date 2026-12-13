const $ = id => document.getElementById(id)
const admin = location.pathname === '/admin'
$('login').hidden = admin
$('transfer').hidden = admin
$('manage').hidden = !admin
$('switchPage').href = admin ? '/login' : '/admin'
$('switchPage').textContent = admin ? 'Back to login' : 'Admin · Manage people'
if (admin) {
  $('heading').textContent = 'Admin'
  $('help').textContent = 'Manage the names on this computer.'
}
function message(text) {
  $('message').textContent = text
  $('message').hidden = false
}
async function send(url, body) {
  const response = await fetch(url, {method:'POST',headers:{'X-Envirolab':'1',
    'Content-Type':body instanceof File ? 'application/octet-stream' : 'application/json'},
    body:body instanceof File ? body : JSON.stringify(body)})
  const data = await response.json()
  if (!response.ok) throw Error(typeof data.detail==='string'?data.detail:'Check the name and try again.')
  return data
}
function action(el, fn) {
  el[el.tagName==='FORM'?'onsubmit':'onclick'] = async e => {
    e.preventDefault()
    const button = e.submitter || el
    button.disabled = true
    try { await fn() } catch (e) { message(e.message) }
    finally { button.disabled = false }
  }
}
async function list(selected='') {
  const people = await (await fetch('/people')).json()
  $('picker').replaceChildren(new Option('Choose your name',''))
  $('roster').replaceChildren()
  for (const p of people) {
    if (!p.hidden) $('picker').add(new Option(p.name,p.id))
    if (!admin) continue
    const div = document.createElement('div')
    div.className = 'row'
    const info = document.createElement('div')
    const name = document.createElement('b')
    name.textContent = p.name + (p.hidden?' · Removed':'')
    const stats = document.createElement('p')
    stats.textContent = p.sequences+' sequences · '+p.studies+' experiments · '+p.runs+' runs'
    info.append(name,stats)
    div.append(info)
    if (p.id) {
      if (!p.hidden) {
        const rename = document.createElement('button')
        rename.textContent = 'Rename'
        action(rename,async ()=>{
          const value = prompt('Experimenter name',p.name)
          if (!value) return
          await send('/people?key='+p.id,{name:value})
          await list()
        })
        div.append(rename)
      }
      const button = document.createElement('button')
      button.textContent = p.hidden?'Restore':'Remove'
      action(button, async ()=>{
        await send('/people/'+p.id+'/visibility?hidden='+!p.hidden,{})
        await list()
      })
      div.append(button)
    }
    $('roster').append(div)
  }
  $('picker').value = selected
}
action($('addPerson'),async ()=>{
  const name = $('personName').value.trim()
  await send('/people',{name})
  $('personName').value=''
  message(name+' added. Return to login to start working.')
  await list()
})
action($('enter'),async ()=>{
  sessionStorage.setItem('person',$('picker').value)
  location.replace('/')
})
$('restore').onclick = ()=>$('backupFile').click()
$('backupFile').onchange = async e=>{
  const file=e.target.files[0]
  e.target.value=''
  if (!file) return
  $('restore').disabled=true
  try {
    const header=JSON.parse((await file.slice(0,2048).text()).split('\n')[0])
    if (header[0]!=='envirolab-work-v1') throw Error('Choose an Envirolab backup.')
    if (!confirm('Restore work for '+header[1]+' on this computer? Existing records will be kept.')) return
    message('Restoring your work…')
    const data=await send('/restore',file)
    await list(data.id)
    message(data.added+' items added. Log in to review your work.')
  } catch(e) { message(e.message) }
  finally { $('restore').disabled=false }
}
async function active() {
  try {
    const {progress:p}=await (await fetch('/activity')).json()
    if (p) {
      const stop=document.createElement('button')
      stop.className='stop'
      stop.textContent='Stop run #'+p.id
      action(stop,async ()=>{await send('/runs/'+p.id+'/stop',{});$('active').replaceChildren()})
      if (!$('active').textContent.includes('#'+p.id)) $('active').replaceChildren(stop)
    } else $('active').replaceChildren()
  } catch { message('Waiting for the local portal…') } finally { setTimeout(active,1500) }
}
active()
list().catch(e=>message(e.message))
