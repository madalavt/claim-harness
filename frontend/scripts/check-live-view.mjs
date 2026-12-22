// Run with Playwright available through NODE_PATH or installed in this workspace.
import assert from 'node:assert/strict'
import {build} from 'esbuild'
import {createRequire} from 'node:module'
import {mkdtemp,readFile,writeFile,rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
const {chromium}=createRequire(import.meta.url)('playwright')
const temporary=await mkdtemp(join(tmpdir(),'harness-live-view-'))
const result=await build({stdin:{resolveDir:process.cwd(),loader:'tsx',contents:`
import React,{useState} from 'react'
import {createRoot} from 'react-dom/client'
import {LiveView} from './src/LiveView'
const base={runtime_session_id:'runtime-1',browser_session_id:'old',name:'Billing agent',status:'needs_input',pending:[{id:'handoff',reason:'Sign in'}],browser_ready:true}
window.fetch=async(url,init)=>{
 if(String(url).includes('browser-control'))return new Response(JSON.stringify({cloud:{...base,browser_session_id:JSON.parse(init.body).browser_session_id}}))
 const id=new URL(String(url),'https://test.invalid').searchParams.get('browser_session_id')
 window.viewRequests=(window.viewRequests||0)+1
 return new Response(JSON.stringify({signedUrl:'https://test.invalid/?browser='+id,remoteWidth:1456,remoteHeight:819,runtimeSessionId:'runtime-1',browserSessionId:id}))
}
function App(){const [cloud,setCloud]=useState(base);window.changeBrowser=()=>setCloud({...base,browser_session_id:'new'});return <LiveView sessionId="conversation-1" cloud={cloud} busy={false} onCloud={setCloud} onClose={()=>{}} onResume={()=>{}} onEnd={()=>{}}/>}
createRoot(document.getElementById('root')).render(<App/>);
`},bundle:true,format:'iife',jsx:'automatic',write:false,plugins:[{name:'mock-dcv',setup(build){
 build.onResolve({filter:/^dcv$/},()=>({path:'dcv',namespace:'fixture'}))
 build.onLoad({filter:/.*/,namespace:'fixture'},()=>({contents:`
const stats=window.dcvTest={connects:0,disconnects:0};
export default {LogLevel:{INFO:1},setLogLevel(){},authenticate(url,callbacks){callbacks.success(null,[{sessionId:'display',authToken:'fixture'}])},async connect(config){stats.connects++;stats.layout=(width=1456)=>config.observers.displayLayout(width,819);return {disconnect(){stats.disconnects++}}}};
`}))
}}]})
const css=(await readFile('src/style.css','utf8')).replace('@import "tailwindcss";','')
await writeFile(join(temporary,'index.html'),`<style>${css}body{height:900px}#root{height:900px;width:820px}</style><div id="root"></div><script>${result.outputFiles[0].text}</script>`)
const browser=await chromium.launch({headless:true})
try{
 const page=await browser.newPage({viewport:{width:1500,height:1000}})
 await page.goto('file://'+join(temporary,'index.html'))
 await page.waitForFunction(()=>window.dcvTest?.connects===1)
 await page.getByRole('button',{name:'Take control',exact:true}).click()
 for(let i=0;i<8;i++){
   await page.getByRole('button',{name:'Expand Live View'}).click()
   await page.getByRole('button',{name:'Restore Live View'}).click()
 }
 assert.equal(await page.evaluate(()=>window.dcvTest.connects),1,'Changing display size reconnected the stream')
 assert.equal(await page.getByRole('button',{name:'Release control'}).count(),1,'Expansion lost human control')
 await page.waitForTimeout(100)
 await page.evaluate(()=>{
   window.displayWrites=0
   window.displayObserver=new MutationObserver(records=>window.displayWrites+=records.length)
   window.displayObserver.observe(document.querySelector('.browser-viewport'),{subtree:true,attributes:true,attributeFilter:['style']})
   for(let i=0;i<30;i++)window.dcvTest.layout(i%2?1456:1455)
 })
 await page.waitForTimeout(100)
 assert.ok(await page.evaluate(()=>window.displayWrites)<=6,'A display-layout burst keeps repainting the viewer after full-screen changes')
 await page.evaluate(()=>{window.displayObserver.disconnect();window.changeBrowser()})
 await page.waitForFunction(()=>window.dcvTest.connects===2)
 assert.equal(await page.evaluate(()=>window.viewRequests),2,'A changed browser in the same runtime did not refresh Live View')
 assert.equal(await page.getByRole('button',{name:'Take control',exact:true}).count(),1,'Human control leaked into the replacement browser')
 console.log('Live View resize stability, control preservation and same-runtime browser replacement checks passed')
}finally{await browser.close();await rm(temporary,{recursive:true,force:true})}
