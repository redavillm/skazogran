import type { Discovery, GameEvent, Lobby, MapPlace, MemoryDraft, UniverseMemory } from './types'

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, options: RequestInit = {}, token?: string): Promise<T> {
  const headers = new Headers(options.headers)
  if (options.body) headers.set('Content-Type', 'application/json')
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const response = await fetch(path, { ...options, headers })
  if (!response.ok) {
    let message = `Ошибка ${response.status}`
    try {
      const detail = (await response.json()).detail
      if (typeof detail === 'string') message = detail
      else if (Array.isArray(detail)) message = detail.slice(0, 3).map((issue) => `${issue.loc?.slice(1).join('.') || 'Файл'}: ${issue.msg}`).join('; ')
    } catch { /* response is not JSON */ }
    throw new ApiError(message, response.status)
  }
  return response.json() as Promise<T>
}

export const api = {
  model: () => request<{ provider: string; model: string; available: boolean }>('/api/model'),
  worlds: () => request<{ worlds: { world_id: string; title: string; public_intro: string }[] }>('/api/worlds'),
  creationTicket: () => request<{ key: string }>('/api/creation-ticket', { method: 'POST' }),
  createLobby: (body: object, creationKey = '') => request<{host_token: string; player_id: string; code: string; invite_url: string}>('/api/lobbies', { method: 'POST', headers: creationKey ? { 'X-Creation-Key': creationKey } : {}, body: JSON.stringify(body) }),
  joinInfo: (code: string) => request<Record<string, unknown>>(`/api/join/${code}`),
  join: (code: string, body: object) => request<{player_token: string; player_id: string; status: string}>(`/api/join/${code}`, { method: 'POST', body: JSON.stringify(body) }),
  lobby: (code: string, token: string) => request<Lobby>(`/api/lobbies/${code}`, {}, token),
  decide: (code: string, playerId: string, approved: boolean, token: string) => request(`/api/lobbies/${code}/players/${playerId}/decision`, { method: 'POST', body: JSON.stringify({ approved }) }, token),
  character: (code: string, body: object, token: string) => request(`/api/lobbies/${code}/character`, { method: 'POST', body: JSON.stringify(body) }, token),
  start: (code: string, token: string) => request(`/api/lobbies/${code}/start`, { method: 'POST' }, token),
  control: (code: string, action: string, token: string) => request(`/api/lobbies/${code}/control`, { method: 'POST', body: JSON.stringify({ action }) }, token),
  deleteLobby: (code: string, token: string) => request<{ deleted: boolean }>(`/api/lobbies/${code}`, { method: 'DELETE' }, token),
  action: (code: string, text: string, idempotencyKey: string, token: string) => request(`/api/lobbies/${code}/actions`, { method: 'POST', body: JSON.stringify({ text, idempotency_key: idempotencyKey }) }, token),
  skipRound: (code: string, token: string) => request(`/api/lobbies/${code}/round/skip`, { method: 'POST' }, token),
  events: (code: string, after: number, token: string) => request<{events: GameEvent[]; last_id: number}>(`/api/lobbies/${code}/events?after=${after}`, {}, token),
  memory: (code: string, token: string) => request<UniverseMemory>(`/api/lobbies/${code}/memory`, {}, token),
  draftScene: (code: string, token: string) => request<MemoryDraft>(`/api/lobbies/${code}/memory/scenes`, { method: 'POST' }, token),
  approveDraft: (code: string, id: string, summary: string, facts: string[], token: string) => request(`/api/lobbies/${code}/memory/drafts/${id}/approve`, { method: 'POST', body: JSON.stringify({ summary, facts }) }, token),
  rejectDraft: (code: string, id: string, token: string) => request(`/api/lobbies/${code}/memory/drafts/${id}/reject`, { method: 'POST' }, token),
  journal: (code: string, token: string) => request<{ discoveries: Discovery[]; clues: Discovery[]; summaries: string[] }>(`/api/lobbies/${code}/journal`, {}, token),
  map: (code: string, token: string) => request<{ places: MapPlace[] }>(`/api/lobbies/${code}/map`, {}, token),
  addMapPlace: (code: string, place: MapPlace, token: string) => request<MapPlace>(`/api/lobbies/${code}/map`, { method: 'POST', body: JSON.stringify(place) }, token),
  inventory: (code: string, operation: string, item: string, token: string) => request(`/api/lobbies/${code}/inventory`, { method: 'POST', body: JSON.stringify({ operation, item }) }, token),
  placeSceneItem: (code: string, item: string, token: string) => request(`/api/lobbies/${code}/scene-items`, { method: 'POST', body: JSON.stringify({ item }) }, token),
  generateSceneImage: (code: string, token: string) => request(`/api/lobbies/${code}/scene-image`, { method: 'POST' }, token),
  sceneImage: async (code: string, id: string, token: string): Promise<Blob> => {
    const response = await fetch(`/api/lobbies/${code}/scene-image/${id}`, { headers: { Authorization: `Bearer ${token}` } })
    if (!response.ok) throw new ApiError(`Ошибка ${response.status}`, response.status)
    return response.blob()
  },
}

