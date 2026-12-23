import { create } from 'zustand'
import type { GameEvent, Lobby, Role } from './types'

interface Session {
  code: string
  token: string
  role: Role
  playerId?: string
}

interface AppState {
  session: Session | null
  lobby: Lobby | null
  events: GameEvent[]
  lastEventId: number
  setSession: (session: Session) => void
  restoreSession: (code?: string) => boolean
  clearSession: () => void
  setLobby: (lobby: Lobby) => void
  addEvents: (events: GameEvent[], lastId: number) => void
}

const STORAGE_KEY = 'skazogran.session'

export const useAppStore = create<AppState>((set, get) => ({
  session: null,
  lobby: null,
  events: [],
  lastEventId: 0,
  setSession: (session) => {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(session))
    set({ session, lobby: null, events: [], lastEventId: 0 })
  },
  restoreSession: (code) => {
    try {
      const session = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? 'null') as Session | null
      if (!session || (code && session.code !== code)) return false
      set({ session })
      return true
    } catch { return false }
  },
  clearSession: () => {
    localStorage.removeItem(STORAGE_KEY)
    set({ session: null, lobby: null, events: [], lastEventId: 0 })
  },
  setLobby: (lobby) => set({ lobby }),
  addEvents: (incoming, lastId) => {
    const known = new Set(get().events.map((event) => event.id))
    set({ events: [...get().events, ...incoming.filter((event) => !known.has(event.id))], lastEventId: Math.max(get().lastEventId, lastId) })
  },
}))

