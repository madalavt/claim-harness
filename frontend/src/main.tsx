import React, {useEffect, useRef, useState} from 'react'
import {createRoot} from 'react-dom/client'
import {ArrowUp, ArrowRight, ChevronDown, MessageSquare, Plus, Settings2, Square, X, RefreshCw, Pencil, Trash2, Plug, Check, AlertCircle, ShieldCheck, PanelLeft, Command, MoreHorizontal} from 'lucide-react'
import './style.css'
import {api,LiveView,type CloudSession} from './LiveView'
import {MessageMarkdown} from './MessageMarkdown'
import {Cloud,Monitor,Laptop} from 'lucide-react'

type Model = {id:string; name:string; provider:string; route:string; access?:string}
type Message = {id:string; role:'user'|'assistant'; content:string; model?:string; status?:string; mode?:'local'|'cloud'; agent_name?:string; runtime_session_id?:string; handoff?:{id:string;reason:string}[]; tools?:{id:string;name:string}[]}
type Session = {id:string; title:string; updated:number; messages?:Message[]; draft?:string;cloud?:CloudSession|null}
type Configuration = {region:string; profile:string; model_id:string; mcp:{mcpServers:Record<string,unknown>}; profiles?:string[];cloud_harness_arn?:string;local_tools?:{browser:boolean;computer:boolean}}
type Report = {name:string; status:string; tools:string[]; error?:string}

function App() {
  const [mode,setMode]=useState<'local'|'cloud'>('local')
  const [cloud,setCloud]=useState<CloudSession|null>(null)
  const [viewer,setViewer]=useState<'panel'|'inline'|null>(null)
  const [inlineMessage,setInlineMessage]=useState<string|null>(null)
  const [sessions,setSessions]=useState<Session[]>([])
  const [current,setCurrent]=useState<Session|null>(null)
  const [messages,setMessages]=useState<Message[]>([])
  const [config,setConfig]=useState<Configuration|null>(null)
  const [models,setModels]=useState<Model[]>([])
  const [draft,setDraft]=useState('')
  const [busy,setBusy]=useState(false)
  const [activity,setActivity]=useState('')
  const [error,setError]=useState('')
  const [modelError,setModelError]=useState('')
  const [showSettings,setShowSettings]=useState(false)
  const [sidebar,setSidebar]=useState(false)
  const [sessionMenu,setSessionMenu]=useState(false)
  const end=useRef<HTMLDivElement>(null)
  const composer=useRef<HTMLTextAreaElement>(null)
  const currentId=useRef<string|null>(null)

  async function loadModels(refresh=false) {
    setModelError('')
    try {
      const data=await api<{models:Model[];selected:string}>('/models'+(refresh?'?refresh=true':''))
      setModels(data.models)
      setConfig(c=>c?{...c,model_id:data.selected}:c)
    } catch(e) {setModels([]);setModelError((e as Error).message)}
  }
  async function loadSessions() {setSessions(await api<Session[]>('/sessions'))}
  async function select(session:Session) {
    if(busy)return
    try {
      const full=await api<Session>('/sessions/'+session.id)
      currentId.current=full.id
      setCloud(full.cloud||null);setViewer(null);setInlineMessage(null)
      setCurrent(full);setMessages(full.messages||[]);setDraft(full.draft||'');setError('');setActivity('');setSidebar(false);setSessionMenu(false)
      localStorage.setItem('harness-session',full.id)
    } catch(e){setError((e as Error).message)}
  }
  async function newConversation() {
    if(busy)return
    try {const session=await api<Session>('/sessions',{method:'POST',body:'{}'});await loadSessions();await select(session);composer.current?.focus()}
    catch(e){setError((e as Error).message)}
  }
  useEffect(()=>{
    let live=true
    Promise.all([api<Configuration>('/settings'),api<Session[]>('/sessions')]).then(async ([configuration,list])=>{
      if(!live)return
      setConfig(configuration);setSessions(list)
      const saved=localStorage.getItem('harness-session')
      const target=list.find(s=>s.id===saved)||list[0]
      if(target)await select(target)
      await loadModels()
    }).catch(e=>setError(e.message))
    return ()=>{live=false}
  },[])
  useEffect(()=>{end.current?.scrollIntoView({behavior:'smooth'})},[messages,activity])
  useEffect(()=>{
    if(!current || busy)return
    const id=current.id
    const timer=setTimeout(()=>{api('/sessions/'+id,{method:'PATCH',body:JSON.stringify({draft})}).catch(e=>setError(e.message))},400)
    return ()=>clearTimeout(timer)
  },[draft,current?.id,busy])

  async function changeModel(model_id:string) {
    if(!config)return
    try {await api('/settings',{method:'PUT',body:JSON.stringify({...config,model_id})});setConfig({...config,model_id});setError('')}
    catch(e){setError((e as Error).message)}
  }
  async function submit(event?:React.FormEvent,resumeId?:string) {
    event?.preventDefault()
    if((!draft.trim()&&!resumeId)||busy||!config)return
    const execution=resumeId?'cloud':mode
    setBusy(true);setError('');setActivity(execution==='cloud'?'Connecting to managed cloud agent':'Connecting to Bedrock')
    let session=current
    const prompt=resumeId?'Completed input in Live View. Continue.':draft.trim()
    const assistantId=crypto.randomUUID()
    try {
      if(!session) {
        session=await api<Session>('/sessions',{method:'POST',body:'{}'})
        currentId.current=session.id;setCurrent(session);localStorage.setItem('harness-session',session.id)
      }
      const previous=messages
      setMessages([...previous,{id:crypto.randomUUID(),role:'user',content:prompt,mode:execution},{id:assistantId,role:'assistant',content:'',tools:[],mode:execution,agent_name:execution==='cloud'?(cloud?.name||'Cloud Agent'):undefined}])
      const response=await fetch('/api/sessions/'+session.id+'/chat',{method:'POST',headers:{'Content-Type':'application/json','X-Harness-Client':'1'},body:JSON.stringify({message:resumeId?'':prompt,mode:execution,resume_id:resumeId})})
      if(!response.ok){
        const result=await response.json();setMessages(previous);throw new Error(typeof result.detail==='string'?result.detail:JSON.stringify(result.detail))
      }
      if(!resumeId)setDraft('')
      const reader=response.body!.getReader(), decoder=new TextDecoder()
      let buffer='',completed=false
      const consume=(raw:string)=>{
        if(!raw.trim())return
        const item=JSON.parse(raw)
        if(item.type==='start')setActivity('Thinking')
        if(item.type==='title'){setCurrent(c=>c?{...c,title:item.title}:c);loadSessions().catch(()=>{})}
        if(item.type==='cloud'||item.type==='input_required'){setCloud(item.cloud);setMessages(all=>all.map(m=>m.id===assistantId?{...m,agent_name:item.cloud.name,runtime_session_id:item.cloud.runtime_session_id,handoff:item.type==='input_required'?item.cloud.pending:m.handoff}:m));if(item.type==='input_required')setActivity('Needs your input')}
        if(item.type==='text') {setActivity('Responding');setMessages(all=>all.map(m=>m.id===assistantId?{...m,content:m.content+item.text}:m))}
        if(item.type==='tool'){setActivity('Using '+item.name);setMessages(all=>all.map(m=>m.id===assistantId?{...m,tools:[...(m.tools||[]),{id:item.id,name:item.name}]}:m))}
        if(item.type==='error')setError(item.message)
        if(item.type==='done'){completed=true;setActivity(item.status==='stopped'?'Stopped':item.status==='paused'?'Agent paused':'')}
      }
      try {
        while(true){const chunk=await reader.read();buffer+=decoder.decode(chunk.value,{stream:!chunk.done});let index;while((index=buffer.indexOf('\n'))>=0){consume(buffer.slice(0,index));buffer=buffer.slice(index+1)}if(chunk.done)break}
        consume(buffer)
        if(!completed)throw new Error('The response stream disconnected. Review the browser or take control before continuing.')
      } finally {await reader.cancel().catch(()=>{});reader.releaseLock()}

    } catch(e){setError((e as Error).message);setActivity('')}
    finally {
      if(session)try{const final=await api<Session>('/sessions/'+session.id);setCurrent(final);setMessages(final.messages||[]);setCloud(final.cloud||null)}catch{/* The original connection error remains visible. */}
      setBusy(false);await loadSessions().catch(()=>{});composer.current?.focus()
    }
  }
  async function closeViewer(){
    try{if(cloud?.browser_ready&&current&&!busy)await api('/sessions/'+current.id+'/browser-control',{method:'POST',body:JSON.stringify({runtime_session_id:cloud.runtime_session_id,take:false})});setViewer(null);return true}
    catch(e){setError((e as Error).message);return false}
  }
  async function endCloud(){if(!current||!cloud)return;try{const result=await api<{cloud:CloudSession}>('/sessions/'+current.id+'/cloud/end',{method:'POST',body:JSON.stringify({runtime_session_id:cloud.runtime_session_id})});setCloud(result.cloud);setViewer(null)}catch(e){setError((e as Error).message)}}
  async function stop(){if(currentId.current)try{await api('/sessions/'+currentId.current+'/stop',{method:'POST'});setActivity('Stopping…')}catch(e){setError((e as Error).message)}}
  async function rename(){if(!current)return;const title=window.prompt('Conversation name',current.title);if(!title?.trim())return;try{const next=await api<Session>('/sessions/'+current.id,{method:'PATCH',body:JSON.stringify({title:title.trim()})});setCurrent(next);setSessionMenu(false);await loadSessions()}catch(e){setError((e as Error).message)}}
  async function remove(){if(!current||!window.confirm('Delete this conversation and its agent history?'))return;try{await api('/sessions/'+current.id,{method:'DELETE'});setCurrent(null);setCloud(null);setViewer(null);currentId.current=null;setMessages([]);setDraft('');setSessionMenu(false);localStorage.removeItem('harness-session');await loadSessions()}catch(e){setError((e as Error).message)}}
  const selected=models.find(m=>m.id===config?.model_id)
  const toolsCount=Object.values(config?.mcp.mcpServers||{}).filter((s:any)=>s.enabled!==false).length

  return <div className="app-shell">
    <aside className={'sidebar '+(sidebar?'open':'')}>
      <a className="brand" href="/" aria-label="ClaimHarness home"><span className="brand-mark"><Command size={17}/></span><span>ClaimHarness</span></a>
      <button className="new-button" onClick={newConversation} disabled={busy}><Plus size={17}/>New conversation<span className="shortcut">＋</span></button>
      <div className="sidebar-heading">CONVERSATIONS <span>{sessions.length}</span></div>
      <nav className="session-list" aria-label="Conversations">
        {sessions.length===0?<div className="no-sessions">Your conversations will appear here.</div>:sessions.map(s=><button key={s.id} onClick={()=>select(s)} disabled={busy} className={'session-item '+(s.id===current?.id?'active':'')} title={s.title}><MessageSquare size={15}/><span>{s.title}</span>{s.id===current?.id&&<span className="active-dot"/>}</button>)}
      </nav>
      <div className="sidebar-bottom"><div className="local-card"><span className="status-dot"/><div><strong>Local workspace</strong><span>History saved on this device</span></div></div><button className="settings-button" onClick={()=>setShowSettings(true)} disabled={busy}><Settings2 size={17}/>Settings<span>MCP · Models</span></button><div className="sidebar-foot">ClaimHarness · Insurance intelligence</div></div>
    </aside>
    {sidebar&&<button className="sidebar-backdrop" aria-label="Close sidebar" onClick={()=>setSidebar(false)}/>}
    <main className="workspace">
      <header className="topbar"><div className="breadcrumb"><button className="icon-button mobile-toggle" aria-label="Toggle sidebar" onClick={()=>setSidebar(!sidebar)}><PanelLeft size={18}/></button><span>Workspace</span><span className="crumb-slash">/</span><strong>{current?.title||'New conversation'}</strong></div><div className="header-actions"><button className={"live-toggle "+(viewer==='panel'?'selected':'')} aria-label="Toggle cloud Live View" aria-pressed={viewer==='panel'} onClick={async()=>{if(viewer==='panel')await closeViewer();else if(!viewer||await closeViewer())setViewer('panel')}}><Monitor size={16}/><span>Live view</span></button><span className="region-badge"><span className="status-dot"/>{config?.region||'us-east-1'}</span><button className="icon-button" aria-label="Open Settings" onClick={()=>setShowSettings(true)} disabled={busy}><Settings2 size={18}/></button>{current&&<div className="menu-anchor"><button className="icon-button" aria-label="Conversation actions" onClick={()=>setSessionMenu(!sessionMenu)} disabled={busy}><MoreHorizontal size={20}/></button>{sessionMenu&&<div className="session-menu"><button onClick={rename}><Pencil size={14}/>Rename</button><button onClick={remove}><Trash2 size={14}/>Delete</button></div>}</div>}</div></header>
      <section className="conversation" aria-label="Conversation messages" aria-busy={busy}>
        <div className="conversation-inner">
          {messages.length===0?<div className="welcome"><div className="eyebrow"><span className="status-dot"/>YOUR INSURANCE WORKMATE</div><div className="welcome-logo"><Command size={26}/></div><h1>A little less busywork.<br/><span>A little more clarity.</span></h1><p>Think through a question, review information, or put your<br className="desktop-break"/> connected tools to work. Start with a conversation.</p><div className="starter-grid">{[{title:'Understand a document',text:'Help me review an insurance document. What information should I provide?',label:'REVIEW'},{title:'Work through a task',text:'Help me plan a P&C insurance workflow. Ask me what you need to know first.',label:'PLAN'},{title:'Explore connected tools',text:'What connected tools can you use, and what does each one do?',label:'DISCOVER'}].map(item=><button key={item.title} onClick={()=>{setDraft(item.text);composer.current?.focus()}}><span className="starter-label">{item.label}</span><strong>{item.title}</strong><span className="starter-arrow"><ArrowRight size={16}/></span></button>)}</div><div className="welcome-note"><Plug size={14}/>{toolsCount?`${toolsCount} MCP server${toolsCount===1?'':'s'} configured`:'Connect your tools in Settings to do more.'}<button onClick={()=>setShowSettings(true)}>Open Settings<ArrowRight size={13}/></button></div></div>:messages.map(m=><article key={m.id} className={'message '+m.role}>{m.role==='assistant'&&<div className="message-avatar"><Command size={16}/></div>}<div className="message-body">{m.role==='assistant'&&<div className="message-heading">{m.agent_name||'Workmate'}<span>{m.mode==='cloud'?'AgentCore · Managed Harness':'Strands · Bedrock'}</span></div>}{m.tools?.length? <div className="tool-events">{m.tools.map(t=><span key={t.id}><Plug size={12}/>{t.name}</span>)}</div>:null}<div className="message-content">{m.content?<MessageMarkdown>{m.content}</MessageMarkdown>:((busy&&m.role==='assistant'&&!m.status)?<span className="thinking">{activity||'Thinking'}<span className="thinking-dots">…</span></span>:m.status==='error'?'The response could not be completed.':m.status==='stopped'?'Response stopped.':'')}</div>{m.role==='user'&&m.mode==='cloud'&&<span className="user-mode">Cloud</span>}{m.status==='stopped'&&m.content&&<span className="message-status">Stopped</span>}{m.handoff?.length? <div className="handoff-card"><strong>{m.handoff[0].reason}</strong><p>The agent needs your input. Complete this step in Live View, then continue.</p><button onClick={async()=>{const closing=viewer==='inline'&&inlineMessage===m.id;if(!viewer||await closeViewer()){setViewer(closing?null:'inline');setInlineMessage(m.id)}}} disabled={m.runtime_session_id!==cloud?.runtime_session_id||cloud?.status==='ended'}><Monitor size={15}/>{viewer==='inline'&&inlineMessage===m.id?'Close live browser':'Open live browser'}</button>{!cloud?.pending.some(p=>p.id===m.handoff?.[0].id)&&<small>Handoff completed</small>}</div>:null}{viewer==='inline'&&inlineMessage===m.id&&current&&<div className="inline-live"><LiveView sessionId={current.id} cloud={cloud} busy={busy} onClose={()=>{closeViewer()}} onResume={id=>submit(undefined,id)} onEnd={endCloud} onCloud={setCloud}/></div>}</div></article>)}
          <div ref={end}/>
        </div>
      </section>
      <div className="composer-area">{error&&<div className="error-banner" role="alert"><AlertCircle size={16}/><span>{error}</span><button aria-label="Dismiss error" onClick={()=>setError('')}><X size={14}/></button></div>}{modelError&&<div className="connection-banner" role="status"><AlertCircle size={15}/><span>{modelError}</span><button onClick={()=>setShowSettings(true)}>Settings</button></div>}<form className="composer" onSubmit={submit}><textarea ref={composer} aria-label="Message Workmate" placeholder="Ask your workmate anything…" value={draft} onChange={e=>setDraft(e.target.value)} disabled={busy} rows={3} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();submit()}}}/><div className="composer-controls"><label className="execution-select"><span className="sr-only">Run prompt</span>{mode==='cloud'?<Cloud size={14}/>:<Laptop size={14}/>}<select aria-label="Run prompt" value={mode} onChange={e=>setMode(e.target.value as 'local'|'cloud')} disabled={busy}><option value="local">Local</option><option value="cloud">Cloud agent</option></select></label><div className="model-select"><span className="model-dot"/><select aria-label="Bedrock model" value={config?.model_id||''} onChange={e=>changeModel(e.target.value)} disabled={busy||models.length===0}><option value="" disabled>{models.length?'Choose a model':'Bedrock model unavailable'}</option>{models.map(m=><option key={m.id} value={m.id} disabled={m.access==='Not enabled'}>{m.name} · {m.route}{m.access!=='Ready'?' · '+(m.access||'Unverified'):''}</option>)}</select><ChevronDown size={13}/></div>{busy?<button type="button" className="send-button stop" onClick={stop} aria-label="Stop response"><Square size={15}/></button>:<button type="submit" className="send-button" disabled={!draft.trim()||!models.length||!config} aria-label="Send message"><ArrowUp size={19}/></button>}</div></form><div className="composer-foot"><span><ShieldCheck size={12}/>Local history · {mode==='cloud'?'Managed cloud execution':'Local tools · Bedrock inference'}{selected?.route==='US regions'?' · US routing':selected?.route==='Global'?' · Global routing':''}</span><span>{busy?activity:'Enter to send · Shift + Enter for a new line'}</span></div></div>
    </main>
    {viewer==='panel'&&<aside className="live-panel" aria-label="Live View sidebar">{current?<LiveView sessionId={current.id} cloud={cloud} busy={busy} onClose={()=>{closeViewer()}} onResume={id=>submit(undefined,id)} onEnd={endCloud} onCloud={setCloud}/>:<><button className="icon-button" aria-label="Close Live View" onClick={()=>setViewer(null)}><X size={18}/></button><div className="live-placeholder"><Monitor size={30}/><strong>Start a cloud conversation</strong><span>Choose Cloud agent beside the prompt box.</span></div></>}</aside>}
    {showSettings&&config&&<Settings config={config} models={models} onClose={()=>setShowSettings(false)} onSave={async(next)=>{await api('/settings',{method:'PUT',body:JSON.stringify(next)});setConfig({...next,profiles:config.profiles});await loadModels(true)}}/>}
  </div>
}

function Settings({config,models,onClose,onSave}:{config:Configuration;models:Model[];onClose:()=>void;onSave:(next:Configuration)=>Promise<void>}) {
  const modal=useRef<HTMLDialogElement>(null)
  const [next,setNext]=useState(config)
  const [json,setJson]=useState(JSON.stringify(config.mcp,null,2))
  const [tab,setTab]=useState<'models'|'mcp'|'cloud'|'local'>('mcp')
  const [working,setWorking]=useState(false)
  const [message,setMessage]=useState('')
  const [error,setError]=useState('')
  const [harnesses,setHarnesses]=useState<{arn:string;name:string;status:string}[]>([])
  const [cloudTools,setCloudTools]=useState<{name:string;description:string}[]>([])
  const [localStatus,setLocalStatus]=useState<{accessibility:boolean;screen_recording:boolean;ocr:boolean;python?:string;app?:string}|null>(null)
  async function checkLocal(){try{setLocalStatus(await api('/local-tools/status'))}catch(e){setError((e as Error).message)}}
  useEffect(()=>{if(tab==='local')checkLocal()},[tab])
  useEffect(()=>{if(tab==='cloud')api<{harnesses:typeof harnesses;tools:typeof cloudTools}>('/cloud/harnesses').then(r=>{setHarnesses(r.harnesses);setCloudTools(r.tools)}).catch(e=>setError(e.message))},[tab])
  async function addCraft(){try{const craft=await api<{mcpServers:Record<string,unknown>}>('/mcp/craft');const data=JSON.parse(json);data.mcpServers={...data.mcpServers,...craft.mcpServers};setJson(JSON.stringify(data,null,2));setReports([]);setMessage('Headless Office tools added. Desktop bridges are disabled until their control ports are running.')}catch(e){setError((e as Error).message)}}
  const [reports,setReports]=useState<Report[]>([])
  useEffect(()=>{modal.current?.showModal()},[])
  function parsed(){return {...next,mcp:JSON.parse(json)}}
  async function save(){setWorking(true);setError('');setMessage('');try{await onSave(parsed());setMessage('Saved. Changes apply to your next message.')}catch(e){setError((e as Error).message)}finally{setWorking(false)}}
  async function test(){setWorking(true);setError('');setMessage('');try{const data=await api<{servers:Report[]}>('/mcp/test',{method:'POST',body:JSON.stringify(parsed())});setReports(data.servers);setMessage(data.servers.length?'Connection test complete. Save to use these tools.':'No servers configured. Add a server to test.')}catch(e){setError((e as Error).message)}finally{setWorking(false)}}
  function example(kind:'stdio'|'http'){
    try{const data=JSON.parse(json);data.mcpServers??={};data.mcpServers[kind==='stdio'?'demo':'remote']=kind==='stdio'?{command:'.venv/bin/python',args:['examples/demo_mcp.py'],enabled:true}:{transport:'streamable_http',url:'http://127.0.0.1:8788/mcp',enabled:true};setJson(JSON.stringify(data,null,2));setReports([])}catch(e){setError('Fix the JSON before adding an example.')}
  }
  return <dialog ref={modal} className="settings-dialog" onCancel={onClose} aria-labelledby="settings-title"><div className="dialog-header"><div className="dialog-icon"><Settings2 size={20}/></div><div><h2 id="settings-title">Workspace settings</h2><p>Configure your model and connected tools.</p></div><button className="icon-button" aria-label="Close Settings" onClick={onClose} disabled={working}><X size={19}/></button></div><div className="settings-tabs"><button className={tab==='mcp'?'selected':''} onClick={()=>setTab('mcp')}><Plug size={15}/>MCP servers<span>{Object.keys(config.mcp.mcpServers).length}</span></button><button className={tab==='models'?'selected':''} onClick={()=>setTab('models')}><Command size={15}/>Bedrock models</button><button className={tab==='local'?'selected':''} onClick={()=>setTab('local')}><Laptop size={15}/>Local tools</button><button className={tab==='cloud'?'selected':''} onClick={()=>setTab('cloud')}><Cloud size={15}/>Cloud agent</button></div><div className="dialog-body">{tab==='mcp'?<><div className="section-heading"><div><h3>Connect your tools</h3><p>Paste a configuration with stdio or Streamable HTTP servers.</p></div><span className="small-tag">MCP</span></div><div className="example-buttons"><button onClick={addCraft} disabled={working}><Plus size={13}/>WordCraft + GridCraft</button><button onClick={()=>example('stdio')} disabled={working}><Plus size={13}/>Stdio example</button><button onClick={()=>example('http')} disabled={working}><Plus size={13}/>HTTP example</button></div><label className="field-label" htmlFor="mcp-json">Server configuration</label><textarea id="mcp-json" className="json-editor" value={json} spellCheck={false} onChange={e=>{setJson(e.target.value);setReports([]);setMessage('')}} disabled={working}/><div className="config-note">Testing starts configured local commands or contacts remote servers. Use servers you trust. Reference credentials as <code>${'{ENV_NAME}'}</code> from the backend environment.</div><button className="test-button" onClick={test} disabled={working}><RefreshCw size={14} className={working?'spin':''}/>Test connections</button>{reports.map(r=><div key={r.name} className={'report '+r.status}><div>{r.status==='connected'?<Check size={15}/>:r.status==='error'?<AlertCircle size={15}/>:<Square size={13}/>}<strong>{r.name}</strong><span>{r.status==='connected'?`${r.tools.length} tools discovered`:r.status}</span></div>{r.error&&<p>{r.error}</p>}{r.tools.length>0&&<p>{r.tools.join(' · ')}</p>}</div>)}</>:tab==='local'?<><div className="section-heading"><div><h3>Local browser &amp; desktop</h3><p>Available in Local mode on this Mac.</p></div></div><label className="local-tool-option"><input type="checkbox" checked={next.local_tools?.browser||false} disabled={working} onChange={e=>setNext({...next,local_tools:{browser:e.target.checked,computer:next.local_tools?.computer||false}})}/><span><strong>Browser automation</strong><small>Strands LocalChromiumBrowser · visible Chromium, separate from your personal browser. Sessions persist across messages until you delete the conversation, change these controls, or restart Harness.</small></span></label><label className="local-tool-option"><input type="checkbox" checked={next.local_tools?.computer||false} disabled={working} onChange={e=>setNext({...next,local_tools:{browser:next.local_tools?.browser||false,computer:e.target.checked}})}/><span><strong>Desktop automation</strong><small>Authorize Strands use_computer to read the screen and operate applications with your mouse and keyboard. Runs with your user permissions, without a sandbox.</small></span></label><div className="config-note">Screen content and tool results may be sent to the selected Bedrock model. Ask the agent to work only in the intended application. Enter credentials yourself. Move your mouse to a screen corner to trigger the desktop failsafe, or stop the response.</div><h3 className="field-label">macOS permissions</h3>{localStatus&&<div className="cloud-tool-list"><div><strong>Accessibility · {localStatus.accessibility?'Allowed':'Required for desktop control'}</strong></div><div><strong>Screen Recording · {localStatus.screen_recording?'Allowed':'Required for screen analysis'}</strong></div><div><strong>OCR · {localStatus.ocr?'Ready':'Install Tesseract'}</strong></div></div>}<div className="example-buttons"><button onClick={checkLocal}><RefreshCw size={13}/>Refresh status</button><button onClick={async()=>{try{setLocalStatus(await api('/local-tools/permissions',{method:'POST'}));setMessage('Grant Harness/Python Accessibility and Screen Recording in macOS Settings, then restart Harness.')}catch(e){setError((e as Error).message)}}}>Open macOS permissions</button></div>{localStatus?.python&&<p className="config-note">Automation app: {localStatus.app||localStatus.python}</p>}</>:tab==='cloud'?<><div className="section-heading"><div><h3>Managed cloud agent</h3><p>Run in AWS AgentCore Harness with a live browser.</p></div></div><label className="field-label" htmlFor="cloud-harness">Managed Harness</label><select id="cloud-harness" className="field-select" value={next.cloud_harness_arn||''} onChange={e=>setNext({...next,cloud_harness_arn:e.target.value})}><option value="">Choose a deployed Harness</option>{harnesses.map(h=><option key={h.arn} value={h.arn} disabled={h.status!=='READY'}>{h.name} · {h.status}</option>)}</select><p className="config-note">Use the ClaimHarnessCloud deployment with permission to use ClaimHarnessSession custom browsers. Each conversation owns a separate runtime and browser. Local MCP servers stay local.</p><h3 className="field-label">Cloud tools · All native capabilities enabled</h3><div className="cloud-tool-list">{cloudTools.map(t=><div key={t.name}><strong>{t.name}</strong><p>{t.description}</p></div>)}</div></>:<><div className="section-heading"><div><h3>Amazon Bedrock</h3><p>Credentials stay in your local AWS profile.</p></div><span className="small-tag">AWS</span></div><label className="field-label" htmlFor="aws-profile">AWS profile</label><select id="aws-profile" className="field-select" value={next.profile} onChange={e=>setNext({...next,profile:e.target.value,model_id:''})}><option value="">Default credential chain</option>{config.profiles?.map(p=><option key={p} value={p}>{p}</option>)}</select><label className="field-label" htmlFor="aws-region">AWS region</label><input id="aws-region" className="field-input" value={next.region} onChange={e=>setNext({...next,region:e.target.value,model_id:''})}/><label className="field-label" htmlFor="settings-model">Model / inference profile</label><select id="settings-model" className="field-select" value={next.model_id} onChange={e=>setNext({...next,model_id:e.target.value})}><option value="">Latest available Claude Sonnet</option>{models.map(m=><option key={m.id} value={m.id} disabled={m.access==='Not enabled'}>{m.name} · {m.route}{m.access!=='Ready'?' · '+(m.access||'Unverified'):''}</option>)}</select><div className="config-note model-note">Save to refresh the catalog for this profile and region. Listed models may still require IAM permissions or provider access. US and global inference profiles can route outside the selected region.</div></>}{error&&<div className="settings-error" role="alert"><AlertCircle size={15}/>{error}</div>}{message&&<div className="settings-success" role="status"><Check size={15}/>{message}</div>}</div><div className="dialog-footer"><span>Changes preserve your conversation.</span><button className="primary-button" onClick={save} disabled={working}>{working?'Working…':'Save settings'}<Check size={14}/></button></div></dialog>
}

createRoot(document.getElementById('root')!).render(<App/> )
