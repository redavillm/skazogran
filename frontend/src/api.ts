import type { GameEvent, Lobby, MemoryDraft, UniverseMemory } from './types'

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
    try { message = (await response.json()).detail ?? message } catch { /* response is not JSON */ }
    throw new ApiError(message, response.status)
  }
  return response.json() as Promise<T>
}

export const api = {
  createLobby: (body: object, creationKey = '') => request<{host_token: string; player_id: string; code: string; invite_url: string}>('/api/lobbies', { method: 'POST', headers: creationKey ? { 'X-Creation-Key': creationKey } : {}, body: JSON.stringify(body) }),
  joinInfo: (code: string) => request<Record<string, unknown>>(`/api/join/${code}`),
  join: (code: string, body: object) => request<{player_token: string; player_id: string; status: string}>(`/api/join/${code}`, { method: 'POST', body: JSON.stringify(body) }),
  lobby: (code: string, token: string) => request<Lobby>(`/api/lobbies/${code}`, {}, token),
  decide: (code: string, playerId: string, approved: boolean, token: string) => request(`/api/lobbies/${code}/players/${playerId}/decision`, { method: 'POST', body: JSON.stringify({ approved }) }, token),
  character: (code: string, body: object, token: string) => request(`/api/lobbies/${code}/character`, { method: 'POST', body: JSON.stringify(body) }, token),
  start: (code: string, token: string) => request(`/api/lobbies/${code}/start`, { method: 'POST' }, token),
  control: (code: string, action: string, token: string) => request(`/api/lobbies/${code}/control`, { method: 'POST', body: JSON.stringify({ action }) }, token),
  action: (code: string, text: string, idempotencyKey: string, token: string) => request(`/api/lobbies/${code}/actions`, { method: 'POST', body: JSON.stringify({ text, idempotency_key: idempotencyKey }) }, token),
  events: (code: string, after: number, token: string) => request<{events: GameEvent[]; last_id: number}>(`/api/lobbies/${code}/events?after=${after}`, {}, token),
  memory: (code: string, token: string) => request<UniverseMemory>(`/api/lobbies/${code}/memory`, {}, token),
  draftScene: (code: string, token: string) => request<MemoryDraft>(`/api/lobbies/${code}/memory/scenes`, { method: 'POST' }, token),
  approveDraft: (code: string, id: string, summary: string, facts: string[], token: string) => request(`/api/lobbies/${code}/memory/drafts/${id}/approve`, { method: 'POST', body: JSON.stringify({ summary, facts }) }, token),
  rejectDraft: (code: string, id: string, token: string) => request(`/api/lobbies/${code}/memory/drafts/${id}/reject`, { method: 'POST' }, token),
}

