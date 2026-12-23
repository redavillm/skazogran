export type Role = 'host' | 'player'

export interface Character {
  name: string
  ancestry: string
  character_class: string
  background?: string
  concept?: string
  goal?: string
  level: number
  hp?: number
  max_hp?: number
  armor_class?: number
  abilities?: Record<string, number>
}

export interface Player {
  id: string
  name: string
  status: 'pending' | 'approved' | 'ready' | 'denied' | 'kicked'
  character: Character | null
  joined_at: string
}

export interface Lobby {
  id: string
  code: string
  name: string
  description: string
  max_players: number
  difficulty: string
  tone: string
  lore_public: string
  lore_secret?: string
  status: 'waiting' | 'ready' | 'active' | 'paused' | 'finished'
  invite_open: boolean
  current_turn_player_id: string | null
  players: Player[]
  campaign?: Record<string, unknown> | null
  provider?: string
}

export interface GameEvent {
  id: number
  kind: string
  payload: Record<string, unknown>
  created_at: string
}

