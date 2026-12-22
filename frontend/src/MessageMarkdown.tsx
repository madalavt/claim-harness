import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

// Render untrusted model output without raw HTML or automatic remote image loads.
export function MessageMarkdown({children}:{children:string}) {
  return <Markdown remarkPlugins={[remarkGfm]} skipHtml components={{
    a:({href,children})=><a href={href} target="_blank" rel="noopener noreferrer">{children}</a>,
    img:({alt})=><span className="markdown-image">{alt||'Image'}</span>,
  }}>{children}</Markdown>
}
