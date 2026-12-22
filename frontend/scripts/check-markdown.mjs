import {build} from 'esbuild'
import {execFileSync} from 'node:child_process'

// Use the existing Vite compiler and Node assertions; no separate test framework.
const result=await build({stdin:{resolveDir:process.cwd(),loader:'tsx',contents:`
import assert from 'node:assert/strict'
import {renderToStaticMarkup} from 'react-dom/server'
import {MessageMarkdown} from './src/MessageMarkdown'
const render=(text:string)=>renderToStaticMarkup(<MessageMarkdown>{text}</MessageMarkdown>)
const output=render('# Result\\n\\n**Ready**\\n\\n|Field|Status|\\n|---|---|\\n|Name|Done|\\n\\n- Reviewed\\n\\n\`safe code\`')
for(const tag of ['<h1>','<strong>','<table>','<ul>','<code>'])assert.ok(output.includes(tag),tag)
const unsafe=render('<script>alert(1)</script>\\n\\n[x](javascript:alert(1))\\n\\n![tracking](https://example.com/pixel)')
assert.ok(!/<script|<img|href="javascript:/i.test(unsafe),unsafe)
console.log('Markdown structure and untrusted-content checks passed')
`},bundle:true,platform:'node',format:'cjs',jsx:'automatic',write:false})
process.stdout.write(execFileSync(process.execPath,['--input-type=commonjs','-'],{input:result.outputFiles[0].text}))
