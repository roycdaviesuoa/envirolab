// Hardware changes are independent of experimenter workspaces.
if (admin) {
  let inventory, board, model, changed=false
  const title = n=>'envirolab-'+String(n).padStart(2,'0')
  const profile = m=>inventory.profiles[m.type]
  const target = ()=>inventory.connected.find(n=>n.name===board.name)
  const usedPins = ()=>board.modules.flatMap(m=>m.pins)
  const nextNumber = ()=>model.hosts.map((_,i)=>i+2).find(id=>!inventory.boards.some(b=>b.number===id))
  const available = type=> {
    const p=inventory.profiles[type]
    return Array.from({length:p.limit},(_,i)=>i+1).find(slot=>!board.modules.some(m=>m.type===type && m.slot===slot))
  }
  let namesDirty=false
  function optionName(b) {
    const label=inventory.names?.[b.name]?.labels['']
    return label ? label+' · '+b.name : b.name
  }
  function renderNames() {
    const info=inventory.names?.[board.name]
    $('displayPanel').hidden=!info
    $('nameFields').replaceChildren()
    $('namesResult').textContent=''
    namesDirty=false
    if(!info) return
    for (const [uid,original] of [['',info.default],...Object.entries(info.channels)]) {
      const row=document.createElement('label')
      row.textContent=uid ? original : 'Controller · '+board.name
      const input=document.createElement('input')
      input.maxLength=60
      input.placeholder=original
      input.value=info.labels[uid] || ''
      input.dataset.uid=uid
      input.oninput=()=>{namesDirty=true;$('namesResult').textContent=''}
      row.append(input)
      $('nameFields').append(row)
    }
    if(!Object.keys(info.channels).length) {
      const hint=document.createElement('p')
      hint.textContent='Connect the controller and reload this page to name its channels.'
      $('nameFields').append(hint)
    }
  }
  action($('namesForm'),async()=>{
    const fields=[...$('nameFields').querySelectorAll('input')]
    const labels=Object.fromEntries(fields.map(el=>[el.dataset.uid,el.value.trim()]))
    const {['']:controller,...channels}=labels
    const name=board.name
    await send('/devices/'+name+'/names',{controller,channels})
    if(board.name!==name) return
    inventory.names[name].labels=labels
    $('boardPicker').selectedOptions[0].textContent=optionName(board)
    $('namesResult').textContent='Names saved'
    $('message').hidden=true
    namesDirty=false
  })
  async function readDevices() {
    const r=await fetch('/devices')
    if(!r.ok) throw Error('Unable to read hardware settings.')
    inventory=await r.json()
    model=inventory.profiles['esp32-c5']
  }
  async function loadBoards(number) {
    await readDevices()
    $('modulePicker').replaceChildren()
    for(const item of Object.values(inventory.profiles)) {
      if(item.package) $('modulePicker').add(new Option(item.name,item.id))
    }
    $('modulePicker').value='relay'
    $('boardPicker').replaceChildren()
    for(const b of inventory.boards) $('boardPicker').add(new Option(optionName(b),b.number))
    selectBoard(number || inventory.boards[0]?.number || nextNumber())
  }
  function selectBoard(number) {
    const existing=inventory.boards.find(b=>b.number===number)
    board=existing ? structuredClone(existing) : {number,board:model.id,name:title(number),host:model.hosts[number-2],modules:[]}
    changed=!existing
    $('boardPicker').querySelector('[data-draft]')?.remove()
    if(!existing) {
      const opt=new Option(board.name+' · New',number)
      opt.dataset.draft='1'
      $('boardPicker').add(opt)
    }
    $('boardPicker').value=number
    $('boardModel').textContent=model.name
    $('refreshLed').hidden=!target()?.indicator
    $('boardInfo').textContent=board.host+' · '+(target()?.online?'Online':target()?'Offline':'Not connected')
    $('addBoard').disabled=!nextNumber() || !existing
    $('message').hidden=true
    renderNames()
    renderBoard()
    showPorts()
  }
  function edit() {
    changed=true
    $('message').hidden=true
    renderBoard()
  }
  function renderBoard() {
    $('install').hidden=changed || !board.prepared
    $('revision').textContent='Settings '+(board.revision||'')+(board.revision && target()?.revision===board.revision?' · Registered':' · Awaiting installation')
    const used=usedPins()
    const duplicate=used.find((v,i)=>used.indexOf(v)!==i)
    const warnings=used.filter(p=>model.strapping.includes(p))
    $('prepare').disabled=!!duplicate
    $('pinNotice').textContent=duplicate?'IO '+duplicate+' is assigned twice. Choose a different connector.':
      warnings.length?'Boot strapping pins in use · IO '+warnings.join(', IO ')+'. Check startup with loads disconnected.':''
    $('ioMap').replaceChildren()
    for(const [name,pins] of [...model.io.map(pin=>['IO '+pin,[pin]]),['I²C 9/10',[9,10]],['UART 11/12',[11,12]]]) {
      const tag=document.createElement('span')
      const assigned=board.modules.filter(m=>m.pins.some(p=>pins.includes(p)))
      tag.textContent=name
      tag.title=assigned.map(m=>profile(m).name+' '+m.slot).join(', ')||'Unused'
      tag.className=assigned.length>1?'conflict':assigned.length?'assigned':[15,28].includes(pins[0])?'reserved':''
      $('ioMap').append(tag)
    }
    $('modules').replaceChildren()
    board.modules.forEach((m,i)=>{
      const p=profile(m)
      const row=document.createElement('div')
      row.className='moduleRow'
      const heading=document.createElement('b')
      heading.textContent=p.name+(p.limit>1?' · '+m.slot:'')
      const pins=document.createElement('select')
      pins.setAttribute('aria-label',heading.textContent+' connector')
      for(const [label,pair] of Object.entries(p.options)) pins.add(new Option(label,pair.join(',')))
      pins.value=m.pins.join(',')
      pins.onchange=()=>{m.pins=pins.value.split(',').map(Number);edit()}
      const remove=document.createElement('button')
      remove.textContent='Remove'
      remove.setAttribute('aria-label','Remove '+heading.textContent)
      remove.onclick=()=>{board.modules.splice(i,1);edit()}
      const help=document.createElement('p')
      help.textContent=p.note
      row.append(heading,pins,remove,help)
      $('modules').append(row)
    })
    $('modulePicker').onchange()
  }
  $('modulePicker').onchange=()=>{$('addModule').disabled=!available($('modulePicker').value)}
  $('addModule').onclick=()=>{
    const type=$('modulePicker').value
    const p=inventory.profiles[type]
    const pins=[p.defaults,...Object.values(p.options)].find(pair=>pair.every(pin=>!usedPins().includes(pin)))||p.defaults
    board.modules.push({type,slot:available(type),pins:[...pins]})
    edit()
  }
  const discard=()=>!(changed || namesDirty) || confirm('Discard unsaved board settings or names?')
  $('boardPicker').onchange=e=>{
    if(discard()) selectBoard(Number(e.target.value))
    else e.target.value=board.number
  }
  $('addBoard').onclick=()=>{if(discard()) selectBoard(nextNumber())}
  action($('prepare'),async()=>{
    if(namesDirty) return message('Save the display names first.')
    const {number,modules}=board
    const panel=$('hardware')
    panel.inert=true
    try {
      message('Checking wiring and validating ESPHome settings…')
      await send('/devices',{number,modules,board:board.board})
      await loadBoards(number)
      message('Validated and saved '+board.name+'. Hardware is unchanged.')
    } finally {panel.inert=false}
  })
  function showPorts() {
    const selector=$('portPicker')
    selector.replaceChildren(new Option('Select a USB board',''))
    for(const port of inventory.ports) {
      const known=inventory.connected.find(n=>n.serial===port.serial.toUpperCase())
      const option=new Option(port.path+' · '+port.serial+(known?' · '+known.name:''),port.path)
      option.disabled=!!known && known.name!==board.name
      selector.add(option)
    }
    selector.onchange()
  }
  $('portPicker').onchange=()=>{
    const path=$('portPicker').value
    $('command').hidden=$('copyCommand').hidden=!path
    $('portHelp').textContent=path?'Run from the repository folder after confirming this USB board.':
      inventory.ports.length?'Ports assigned to other controllers are disabled.':'Connect the board by USB and refresh the list.'
    $('command').textContent=path?'.venv/bin/esphome run esphome/managed-'+String(board.number).padStart(2,'0')+'.yaml --device '+path+' --no-logs':''
  }
  action($('scanPorts'),async()=>{await readDevices();showPorts()})
  action($('copyCommand'),async()=>{
    await navigator.clipboard.writeText($('command').textContent)
    $('portHelp').textContent='Command copied. Verify the port again before running it.'
  })
  action($('verifyBoard'),async()=>{
    if(namesDirty) return message('Save the display names first.')
    const {number,revision}=board
    const result=await send('/devices/'+number+'/verify?revision='+revision,{})
    await loadBoards(number)
    message(result.name+' verified. Connecting to dashboard…')
  })
  action($('refreshLed'),async()=>{
    await send('/devices/'+board.number+'/refresh-led',{})
    message('Indicator refreshed. Its normal colour will return within two seconds.')
  })
  $('adminTabs').hidden=false
  function tabs() {
    const show=location.hash==='#devices'
    $('manage').hidden=show
    $('hardware').hidden=!show
    $('message').hidden=true
    $('help').textContent=show?'Prepare a controller and check its wiring before installation.':'Manage the names on this computer.'
    $('adminTabs').className=show?'devices':'peopleList'
    if(show && !board) loadBoards().catch(e=>message(e.message))
  }
  window.addEventListener('hashchange',tabs)
  tabs()
}
