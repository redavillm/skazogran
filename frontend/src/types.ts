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
  inventory?: string[]
  gold?: number
  fear?: string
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
  world_id: string
  world_title: string
  lore_secret?: string
  status: 'waiting' | 'ready' | 'active' | 'paused' | 'finished'
  invite_open: boolean
  current_turn_player_id: string | null
  turn_mode: 'exploration' | 'combat'
  submitted_player_ids: string[]
  players: Player[]
  campaign?: Record<string, unknown> | null
  provider?: string
  invite_url?: string
  scene_items?: string[]
  surroundings?: string[]
  shop_items?: string[]
  merchant_present?: boolean
  item_catalog?: Record<string, { price: number; weight: number }>
}

export interface Discovery { kind: 'place' | 'person' | 'clue'; name: string; description: string }
export interface MapPlace { name: string; description: string; x: number; y: number }

export interface MemoryDraft {
  id: string
  summary: string
  facts: string[]
  status: string
  created_at: string
}

export interface UniverseMemory {
  universe: { version: number; entries: { id: string; campaign: string; summary: string; facts: string[] }[] }
  drafts: MemoryDraft[]
}

export interface GameEvent {
  id: number
  kind: string
  payload: Record<string, unknown>
  created_at: string
}

