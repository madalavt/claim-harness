import {defineConfig} from 'vite'
import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'
import {fileURLToPath} from 'node:url'
const sdk=fileURLToPath(new URL('./node_modules/bedrock-agentcore/dist/src/tools/browser/live-view/nice-dcv-web-client-sdk/',import.meta.url))
export default defineConfig({
  resolve:{alias:{dcv:sdk+'dcvjs-esm/dcv.js'}},
  plugins:[react(),tailwind()],
  server:{port:5175,strictPort:true,proxy:{'/api':'http://127.0.0.1:8787'}},
})
