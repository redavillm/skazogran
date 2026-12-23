import { create } from 'zustand'
import type { GameEvent, Lobby, Role } from './types'

export interface Session {
  code: string
  token: string
  role: Role
  playerId?: string
  name?: string
}

interface AppState {
  session: Session | null
  savedSessions: Session[]
  lobby: Lobby | null
  events: GameEvent[]
  lastEventId: number
  setSession: (session: Session) => void
  restoreSession: (code?: string) => boolean
  clearSession: () => void
  forgetSession: (code: string) => void
  setLobby: (lobby: Lobby) => void
  addEvents: (events: GameEvent[], lastId: number) => void
}

const STORAGE_KEY = 'skazogran.session'
const SAVED_KEY = 'skazogran.savedSessions'

function readSaved(): Session[] {
  try {
    const value = JSON.parse(localStorage.getItem(SAVED_KEY) ?? '[]')
    const current = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? 'null') as Session | null
    const saved: Session[] = Array.isArray(value) ? value : []
    return current && !saved.some((item) => item.code === current.code) ? [...saved, current] : saved
  } catch { return [] }
}

export const useAppStore = create<AppState>((set, get) => ({
  session: null,
  savedSessions: readSaved(),
  lobby: null,
  events: [],
  lastEventId: 0,
  setSession: (session) => {
    const savedSessions = [...get().savedSessions.filter((item) => item.code !== session.code), session]
    localStorage.setItem(SAVED_KEY, JSON.stringify(savedSessions))
    localStorage.setItem(STORAGE_KEY, JSON.stringify(session))
    set({ session, savedSessions, lobby: null, events: [], lastEventId: 0 })
  },
  restoreSession: (code) => {
    try {
      const session = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? 'null') as Session | null
      const selected = code ? get().savedSessions.find((item) => item.code === code) : session
      if (!selected) return false
      set({ session: selected })
      return true
    } catch { return false }
  },
  clearSession: () => {
    localStorage.removeItem(STORAGE_KEY)
    set({ session: null, lobby: null, events: [], lastEventId: 0 })
  },
  forgetSession: (code) => {
    const savedSessions = get().savedSessions.filter((item) => item.code !== code)
    localStorage.setItem(SAVED_KEY, JSON.stringify(savedSessions))
    if (get().session?.code === code) localStorage.removeItem(STORAGE_KEY)
    set({ savedSessions, session: get().session?.code === code ? null : get().session, lobby: null, events: [], lastEventId: 0 })
  },
  setLobby: (lobby) => {
    const savedSessions = get().savedSessions.map((item) => item.code === lobby.code ? { ...item, name: lobby.name } : item)
    localStorage.setItem(SAVED_KEY, JSON.stringify(savedSessions))
    set({ lobby, savedSessions })
  },
  addEvents: (incoming, lastId) => {
    const known = new Set(get().events.map((event) => event.id))
    set({ events: [...get().events, ...incoming.filter((event) => !known.has(event.id))], lastEventId: Math.max(get().lastEventId, lastId) })
  },
}))

