declare module 'dcv' {
  export type Connection = { disconnect(): void }
  type Failure = { message?: string }
  const dcv: {
    LogLevel: { INFO: number }
    setLogLevel(level: number): void
    authenticate(url: string, callbacks: {
      promptCredentials(): void
      httpExtraSearchParams(): URLSearchParams
      error(auth: unknown, error: Failure): void
      success(auth: unknown, sessions: { sessionId: string; authToken: string }[]): void
    }): unknown
    connect(config: {
      url: string
      sessionId: string
      authToken: string
      divId: string
      baseUrl: string
      observers: {
        httpExtraSearchParams(): URLSearchParams
        displayLayout(width: number, height: number): void
        disconnect(): void
      }
    }): Promise<Connection>
  }
  export default dcv
}
