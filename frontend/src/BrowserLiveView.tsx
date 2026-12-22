import { memo, useEffect, useId, useRef, useState } from 'react'
import dcv, { type Connection } from 'dcv'

// Scale a fixed remote display locally. Never request remote resolution changes
// from resize/style observers: that competes with DCV's own display layout.
export const BrowserLiveView = memo(function BrowserLiveView({
  signedUrl,
  remoteWidth,
  remoteHeight,
  zoom,
  interactive,
  onStatus,
}: {
  signedUrl: string
  remoteWidth: number
  remoteHeight: number
  zoom: number
  interactive: boolean
  onStatus: (status: 'connecting'|'connected'|'disconnected') => void
}) {
  const id = `live-display-${useId().replace(/:/g, '')}`
  const container = useRef<HTMLDivElement>(null)
  const surface = useRef<HTMLDivElement>(null)
  const stage = useRef<HTMLDivElement>(null)
  const scaleChoice = useRef(zoom)
  const inputScroll = useRef({top:0,left:0})
  const refit = useRef<() => void>(() => {})
  const statusCallback = useRef(onStatus)
  statusCallback.current = onStatus
  const [error, setError] = useState('')
  useEffect(() => {scaleChoice.current=zoom;refit.current()}, [zoom])

  useEffect(() => {
    let disposed = false
    let connecting = false
    let connection: Connection | undefined
    let width = remoteWidth
    let height = remoteHeight
    let frame = 0
    const fit = () => {
      if (!container.current || !surface.current || !stage.current) return
      const bounds = {width:container.current.clientWidth,height:container.current.clientHeight}
      if (bounds.width <= 0 || bounds.height <= 0) return
      const scale = scaleChoice.current || Math.min(bounds.width / width, bounds.height / height)
      const stageWidth = Math.max(bounds.width,width*scale)
      const stageHeight = Math.max(bounds.height,height*scale)
      const applyStyle = (element: HTMLElement, values: Record<string,string>) => {
        for (const [key, value] of Object.entries(values)) {
          if (element.style.getPropertyValue(key) !== value) element.style.setProperty(key,value)
        }
      }
      applyStyle(stage.current,{width:`${stageWidth}px`,height:`${stageHeight}px`})
      applyStyle(surface.current, {
        width: `${width}px`,
        height: `${height}px`,
        transform: `translate(${Math.max(0, (stageWidth - width * scale) / 2)}px, ${Math.max(0, (stageHeight - height * scale) / 2)}px) scale(${scale})`,
      })
    }
    // DCV layout events and ResizeObserver can arrive in bursts when restoring
    // full screen. Apply only the final geometry once per animation frame.
    const scheduleFit = () => {
      if (!disposed && !frame) frame = requestAnimationFrame(() => {frame = 0;fit()})
    }
    refit.current=scheduleFit
    statusCallback.current('connecting')
    setError('')
    const failed=(message:string)=>{if(!disposed){setError(message);statusCallback.current('disconnected')}}
    const resize = new ResizeObserver(scheduleFit)
    if (container.current) resize.observe(container.current)
    fit()
    const searchParams = () => new URL(signedUrl).searchParams
    dcv.setLogLevel(dcv.LogLevel.INFO)
    dcv.authenticate(signedUrl, {
      promptCredentials: () => {
        failed('Live View authorization expired. Use Reconnect to get a fresh connection.')
      },
      httpExtraSearchParams: searchParams,
      error: (_auth, failure) => {
        // DCV can close its short-lived auth channel after the stream connects.
        if (!connecting) failed(failure.message ?? 'Unable to authorize Live View.')
      },
      success: (_auth, sessions) => {
        if (disposed || connecting) return
        const session = sessions[0]
        if (!session) {
          failed('No Live View session was returned. Use Reconnect.')
          return
        }
        connecting = true
        setError('')
        void dcv.connect({
          url: signedUrl,
          sessionId: session.sessionId,
          authToken: session.authToken,
          divId: id,
          baseUrl: '/nice-dcv-web-client-sdk/dcvjs-esm',
          observers: {
            httpExtraSearchParams: searchParams,
            displayLayout: (serverWidth, serverHeight) => {
              if (disposed || serverWidth <= 0 || serverHeight <= 0) return
              width = serverWidth
              height = serverHeight
              scheduleFit()
            },
            disconnect: () => {
              failed('Live View disconnected. Reconnecting; use Reconnect if it does not recover.')
            },
          },
        }).then((connected) => {
          if (disposed) connected.disconnect()
          else {connection = connected;statusCallback.current('connected')}
        }).catch((failure: Error) => {
          failed(failure.message)
        })
      },
    })
    return () => {
      disposed = true
      cancelAnimationFrame(frame)
      resize.disconnect()
      connection?.disconnect()
    }
  }, [signedUrl, remoteWidth, remoteHeight, id])

  return (
    <div ref={container} className="browser-viewport" style={{ width: '100%', height: '100%', minWidth:0, minHeight:0, position: 'relative', overflow: zoom ? 'auto' : 'hidden',overflowAnchor:'none',contain:'strict' }}
      onPointerDownCapture={()=>{if(container.current)inputScroll.current={top:container.current.scrollTop,left:container.current.scrollLeft}}}
      onFocusCapture={event=>{
        // DCV focuses a full-display hidden input, which otherwise jumps a zoomed
        // viewport to its origin. Keep the user's scroll position while typing.
        if(event.target.id==='dcv-input'){
          const position=inputScroll.current
          requestAnimationFrame(()=>container.current?.scrollTo(position))
        }
      }}>
      <div ref={stage} style={{position:'relative'}}>
      <div ref={surface} inert={!interactive} style={{ position: 'absolute', top: 0, left: 0, transformOrigin: 'top left' }}>
        <div id={id} style={{ width: '100%', height: '100%' }} />
      </div>
      </div>
      {error && <div role="alert" style={{ position: 'absolute', padding: 16, background: '#fff', color: '#b91c1c' }}>{error}</div>}
    </div>
  )
})
