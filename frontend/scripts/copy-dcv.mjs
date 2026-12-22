import {cpSync,mkdirSync} from 'node:fs'
const source=new URL('../node_modules/bedrock-agentcore/dist/src/tools/browser/live-view/nice-dcv-web-client-sdk/dcvjs-esm',import.meta.url)
const target=new URL('../public/nice-dcv-web-client-sdk',import.meta.url)
mkdirSync(target,{recursive:true})
cpSync(source,new URL('dcvjs-esm',target.href+'/'),{recursive:true})
