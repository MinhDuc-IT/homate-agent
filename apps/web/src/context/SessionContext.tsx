import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { fetchHome, fetchHomes, type HomeSummary, type HomeMember, type HomeRoom } from '@/api/home'
import { loginRequest, logoutRequest, refreshRequest } from '@/api/auth'

export type UserRole = 'member' | 'admin'

export interface Session {
  homeId: string
  memberId: string
  memberName: string
  role: UserRole
}

interface SessionContextValue {
  session: Session | null
  isAdmin: boolean
  authReady: boolean
  homeId: string
  homes: HomeSummary[]
  selectHome: (id: string) => Promise<void>
  houseName: string
  members: HomeMember[]
  rooms: HomeRoom[]
  homeLoading: boolean
  homeError: string | null
  reloadHome: () => Promise<void>
  login: (memberId: string, pin: string) => Promise<void>
  logout: () => Promise<void>
}

const SessionContext = createContext<SessionContextValue | null>(null)

function sessionFromUser(user: { id: string; home_id: string; name: string; role: UserRole }): Session {
  return { homeId: user.home_id, memberId: user.id, memberName: user.name, role: user.role }
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null)
  const [authReady, setAuthReady] = useState(false)
  const [homeId, setHomeId] = useState('')
  const [homes, setHomes] = useState<HomeSummary[]>([])
  const [houseName, setHouseName] = useState('')
  const [members, setMembers] = useState<HomeMember[]>([])
  const [rooms, setRooms] = useState<HomeRoom[]>([])
  const [homeLoading, setHomeLoading] = useState(true)
  const [homeError, setHomeError] = useState<string | null>(null)

  const reloadHome = useCallback(async () => {
    const home = await fetchHome()
    setHomeId(home.id)
    setHomes(await fetchHomes())
    setHouseName(home.name)
    setMembers(home.members)
    setRooms(home.rooms ?? [])
    setHomeError(null)
  }, [])

  useEffect(() => {
    let cancelled = false
    setHomeLoading(true)
    Promise.all([
      fetchHome(),
      fetchHomes(),
      refreshRequest().catch(() => null),
    ])
      .then(([home, houses, tokens]) => {
        if (cancelled) return
        setHomeId(home.id)
        setHomes(houses)
        setHouseName(home.name)
        setMembers(home.members)
        setRooms(home.rooms ?? [])
        setHomeError(null)
        if (tokens?.user) {
          setSession(sessionFromUser(tokens.user))
        }
      })
      .catch((err: unknown) => {
        if (cancelled) return
        setHomeError(err instanceof Error ? err.message : 'Không tải được thông tin nhà')
      })
      .finally(() => {
        if (cancelled) return
        setHomeLoading(false)
        setAuthReady(true)
      })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    const refresh = () => { void reloadHome().catch(() => undefined) }
    window.addEventListener('inventory.changed', refresh)
    return () => window.removeEventListener('inventory.changed', refresh)
  }, [reloadHome])

  const login = useCallback(async (memberId: string, pin: string) => {
    const data = await loginRequest(memberId, pin, homeId)
    setSession(sessionFromUser(data.user))
  }, [homeId])

  const selectHome = useCallback(async (id: string) => {
    if (session) return
    const home = await fetchHome(id)
    setHomeId(home.id)
    setHouseName(home.name)
    setMembers(home.members)
    setRooms(home.rooms ?? [])
  }, [session])

  const logout = useCallback(async () => {
    await logoutRequest()
    setSession(null)
  }, [])

  useEffect(() => {
    const update = () => {
      void refreshRequest().then(data => { if (data?.user) setSession(sessionFromUser(data.user)) }).catch(() => undefined)
      void reloadHome().catch(() => undefined)
    }
    window.addEventListener('profile.changed', update)
    return () => window.removeEventListener('profile.changed', update)
  }, [reloadHome])

  const value = useMemo(
    () => ({
      session,
      isAdmin: session?.role === 'admin',
      authReady,
      homeId, homes, selectHome,
      houseName,
      members,
      rooms,
      homeLoading,
      homeError,
      reloadHome,
      login,
      logout,
    }),
    [session, authReady, homeId, homes, selectHome, houseName, members, rooms, homeLoading, homeError, reloadHome, login, logout],
  )

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>
}

export function useSession() {
  const context = useContext(SessionContext)
  if (!context) {
    throw new Error('useSession must be used within SessionProvider')
  }
  return context
}
