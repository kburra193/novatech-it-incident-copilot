import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { logout, refreshSession, watchSession, type Profile } from './api'

interface Session {
  status: 'loading' | 'signed-out' | 'signed-in' | 'unreachable'
  user?: Profile
  notice?: string
  can: (permission: string) => boolean
  signOut: () => Promise<void>
  restore: () => void
}

const Context = createContext<Session | null>(null)

export function useSession(): Session {
  const session = useContext(Context)
  if (!session) throw new Error('useSession must be used inside SessionProvider')
  return session
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<{ status: Session['status']; user?: Profile; notice?: string }>({ status: 'loading' })
  const signedIn = useRef(false)

  function restore() {
    refreshSession()
      .then((ok) => { if (!ok) setState({ status: 'signed-out' }) })
      .catch(() => setState({ status: 'unreachable' }))
  }

  useEffect(() => {
    watchSession((user) => {
      if (user) {
        signedIn.current = true
        setState({ status: 'signed-in', user })
      } else if (signedIn.current) {
        signedIn.current = false
        setState({ status: 'signed-out', notice: 'Your session ended. Sign in again to continue.' })
      }
    })
    restore()
  }, [])

  const value: Session = {
    ...state,
    restore,
    can: (permission) => state.user?.permissions.includes(permission) ?? false,
    signOut: async () => {
      signedIn.current = false
      try {
        await logout()
        window.history.replaceState(null, '', '/')
        setState({ status: 'signed-out', notice: 'You have signed out.' })
      } catch {
        // The server could not be told: say so rather than pretend the session ended.
        setState({ status: 'signed-out', notice: 'Signed out on this screen, but the server could not be reached. The session will expire on its own.' })
      }
    },
  }
  return <Context.Provider value={value}>{children}</Context.Provider>
}
