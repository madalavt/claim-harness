import {lazy,Suspense,useCallback,useEffect,useRef,useState} from 'react'
import {AlertCircle,Maximize2,Minimize2,Monitor,RefreshCw,X} from 'lucide-react'
const BrowserLiveView=lazy(()=>import('./BrowserLiveView').then(module=>({default:module.BrowserLiveView})))
export type CloudSession={runtime_session_id:string;browser_session_id?:string|null;name:string;status:string;pending:{id:string;reason:string}[];browser_ready:boolean}
type View={signedUrl:string;remoteWidth:number;remoteHeight:number;runtimeSessionId:string;browserSessionId:string}
export async function api<T>(path:string,init:RequestInit={}):Promise<T>{
  const response=await fetch('/api'+path,{...init,headers:{'Content-Type':'application/json','X-Harness-Client':'1',...init.headers}})
  if(!response.ok){const e=await response.json().catch(()=>({detail:response.statusText}));throw new Error(typeof e.detail==='string'?e.detail:JSON.stringify(e.detail))}
  return response.json()
}
export function LiveView({sessionId,cloud,busy,onClose,onResume,onEnd,onCloud}:{sessionId:string;cloud:CloudSession|null;busy:boolean;onClose:()=>void;onResume:(id:string)=>void;onEnd:()=>void;onCloud:(cloud:CloudSession)=>void}){
  const [view,setView]=useState<View|null>(null),[error,setError]=useState(''),[working,setWorking]=useState(false),[control,setControl]=useState(false),[refresh,setRefresh]=useState(0)
  const [expanded,setExpanded]=useState(false),[zoom,setZoom]=useState(0),[connected,setConnected]=useState(false)
  const retries=useRef(0), retryTimer=useRef<ReturnType<typeof setTimeout>|undefined>(undefined)
  const connectionStatus=useCallback((status:'connecting'|'connected'|'disconnected')=>{
    setConnected(status==='connected')
    if(status==='disconnected'){
      setControl(false)
      if(retries.current<3){clearTimeout(retryTimer.current);retryTimer.current=setTimeout(()=>setRefresh(r=>r+1),1000*2**retries.current++)}
    }
  },[])
  useEffect(()=>{
    let current=true
    clearTimeout(retryTimer.current)
    setView(null);setError('');setControl(false);setConnected(false)
    if(cloud?.browser_ready)api<View>('/sessions/'+sessionId+'/live-view?runtime_session_id='+encodeURIComponent(cloud.runtime_session_id)+'&browser_session_id='+encodeURIComponent(cloud.browser_session_id||'')).then(v=>{
      if(!current)return
      if(v.runtimeSessionId!==cloud.runtime_session_id||v.browserSessionId!==cloud.browser_session_id){setError('The agent changed browser sessions. Reconnect to the current browser.');return}
      setView(v)
    }).catch(e=>{if(current)setError(e.message)})
    return()=>{current=false;clearTimeout(retryTimer.current)}
  },[sessionId,cloud?.runtime_session_id,cloud?.browser_session_id,cloud?.browser_ready,refresh])
  useEffect(()=>{if(busy)setControl(false)},[busy])
  useEffect(()=>{
    if(!expanded)return
    const escape=(e:KeyboardEvent)=>{if(e.key==='Escape')setExpanded(false)}
    window.addEventListener('keydown',escape)
    return()=>window.removeEventListener('keydown',escape)
  },[expanded])
  async function takeControl(take:boolean){
    if(!cloud||!view||view.runtimeSessionId!==cloud.runtime_session_id||view.browserSessionId!==cloud.browser_session_id)return false
    setWorking(true);setError('')
    try{
      const result=await api<{cloud:CloudSession}>('/sessions/'+sessionId+'/browser-control',{method:'POST',body:JSON.stringify({runtime_session_id:view.runtimeSessionId,browser_session_id:view.browserSessionId,take})})
      onCloud(result.cloud);setControl(take);return true
    }catch(e){setError((e as Error).message);return false}finally{setWorking(false)}
  }
  async function closeView(){if(!control||await takeControl(false))onClose()}
  function reconnect(){clearTimeout(retryTimer.current);retries.current=0;setControl(false);setRefresh(r=>r+1)}
  const currentView=view&&view.runtimeSessionId===cloud?.runtime_session_id&&view.browserSessionId===cloud?.browser_session_id?view:null
  return <section className={'live-view'+(expanded?' is-expanded':'')} aria-label="Cloud browser Live View">
    <header className="live-header"><Monitor size={18}/><div><strong>{cloud?.name||'Cloud agent'}</strong><span role="status">{control?'You have control':!connected?'Connecting to browser':cloud?.status==='needs_input'?'Waiting for your input':cloud?.status==='paused'?'Agent paused · browser available':'Live browser session'}</span></div><button className="icon-button" aria-label={expanded?'Restore Live View':'Expand Live View'} onClick={()=>setExpanded(!expanded)}>{expanded?<Minimize2 size={17}/>:<Maximize2 size={17}/>}</button><button className="icon-button" aria-label="Reconnect Live View" onClick={reconnect} disabled={working}><RefreshCw size={16}/></button><button className="icon-button" aria-label="Close Live View" onClick={closeView}><X size={18}/></button></header>
    <div className="live-toolbar"><label>Display size <select aria-label="Browser display size" value={zoom} onChange={e=>setZoom(Number(e.target.value))}><option value={0}>Fit to window</option><option value={1}>100% · actual size</option><option value={1.25}>125%</option><option value={1.5}>150%</option></select></label><span>Expand for more space, or use actual size and scroll.</span></div>
    {error&&<div className="error-banner" role="alert"><AlertCircle size={15}/>{error}</div>}
    <div className="live-screen">{currentView?<div className="live-display"><Suspense fallback={<div className="live-placeholder">Loading browser viewer…</div>}><BrowserLiveView signedUrl={currentView.signedUrl} remoteWidth={currentView.remoteWidth} remoteHeight={currentView.remoteHeight} zoom={zoom} interactive={control} onStatus={connectionStatus}/></Suspense></div>:<div className="live-placeholder"><Monitor size={30}/><strong>{cloud?.browser_ready?'Connecting to Live View…':'Waiting for the agent to open its browser'}</strong><span>The cloud browser will stream here as the agent works.</span></div>}</div>
    <footer className="live-footer"><p>{cloud?.status==='manual'?'The agent runtime is stopped. This browser remains available for manual work. End this cloud session before starting a new agent.':busy?'Taking control stops the running agent and preserves this browser. A new cloud session is required to run an agent afterward.':'Enter sensitive values directly in the browser. Never paste them into chat.'}</p><div><button onClick={()=>takeControl(!control)} disabled={working||!view||!connected}>{working?'Updating…':control?'Release control':busy&&cloud?.status!=='manual'?'Stop agent & take control':'Take control'}</button>{cloud?.status==='needs_input'&&<button className="primary-button" disabled={busy||working||!view||!connected} onClick={()=>onResume(cloud.pending[0].id)}>Done · Continue agent</button>}<button className="end-cloud" disabled={busy||working||!cloud||cloud.status==='ended'} onClick={onEnd}>End cloud session</button></div><small>{control?'You can interact with the page. Release control when finished.':connected?'Connected · reconnect if the picture stops updating.':'Connecting… If the session expired, end it and start a new cloud agent.'}</small></footer>
  </section>
}
