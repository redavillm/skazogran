import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  BookOpen, Check, ChevronRight, CirclePause, Copy, Crown, Dices, DoorOpen,
  Feather, Loader2, LockKeyhole, MessageSquareText, Mic2, Play, Shield,
  Sparkles, Swords, UserRoundCheck, Users, Volume2, VolumeX, X,
} from 'lucide-react'
import { api, ApiError } from './api'
import { useAppStore } from './store'
import type { GameEvent, Lobby, Player } from './types'

const classNames: Record<string, string> = { fighter: 'Воин', rogue: 'Плут', cleric: 'Жрец', wizard: 'Волшебник' }
const ancestryNames: Record<string, string> = { human: 'Человек', dwarf: 'Дварф', elf: 'Эльф' }
const backgroundNames: Record<string, string> = { acolyte: 'Прислужник', criminal: 'Преступник', folk_hero: 'Народный герой', sage: 'Мудрец', soldier: 'Солдат' }

function pathCode() {
  const match = window.location.pathname.match(/\/(?:join|lobby)\/([A-Z0-9]+)/i)
  return match?.[1]?.toUpperCase()
}

function friendlyError(error: unknown) {
  return error instanceof ApiError ? error.message : 'Не удалось связаться с сервером'
}

function Brand({ compact = false }: { compact?: boolean }) {
  return <div className="brand">
    <div className="brand-mark"><Feather size={compact ? 18 : 24} /></div>
    <div><div className="brand-name">СКАЗОГРАНЬ</div>{!compact && <div className="brand-caption">истории по ту сторону выбора</div>}</div>
  </div>
}

function Landing() {
  const setSession = useAppStore((s) => s.setSession)
  const [mode, setMode] = useState<'home' | 'host' | 'join'>(pathCode() ? 'join' : 'home')
  const [code, setCode] = useState(pathCode() ?? '')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function createLobby(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError('')
    const form = new FormData(event.currentTarget)
    try {
      const result = await api.createLobby({
        name: form.get('name'), description: form.get('description'), max_players: Number(form.get('max_players')),
        difficulty: form.get('difficulty'), tone: form.get('tone'), lore_public: form.get('lore_public'),
        lore_secret: form.get('lore_secret'), password: form.get('password'), stop_word: form.get('stop_word'),
        pvp_allowed: false, fade_to_black: true,
      })
      setSession({ code: result.code, token: result.host_token, role: 'host' })
      window.history.pushState({}, '', `/lobby/${result.code}`)
    } catch (e) { setError(friendlyError(e)) } finally { setBusy(false) }
  }

  async function joinLobby(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError('')
    const form = new FormData(event.currentTarget)
    const normalized = code.trim().toUpperCase()
    try {
      const result = await api.join(normalized, { name: form.get('name'), password: form.get('password') })
      setSession({ code: normalized, token: result.player_token, role: 'player', playerId: result.player_id })
      window.history.pushState({}, '', `/lobby/${normalized}`)
    } catch (e) { setError(friendlyError(e)) } finally { setBusy(false) }
  }

  return <main className="landing-shell">
    <nav className="landing-nav"><Brand /><span className="local-badge"><Shield size={14} /> Данные остаются у вас</span></nav>
    {mode === 'home' ? <section className="hero-grid">
      <div className="hero-copy">
        <div className="eyebrow"><Sparkles size={15} /> Локальный ИИ-Ведущий</div>
        <h1>Мир помнит.<br/><em>Вы выбираете.</em></h1>
        <p>Текстовые кампании с живыми NPC, честными правилами и полной свободой действий. Ваш компьютер — ваш игровой стол.</p>
        <div className="hero-actions">
          <button className="button primary large" onClick={() => setMode('host')}><Crown size={18} /> Создать кампанию</button>
          <button className="button ghost large" onClick={() => setMode('join')}><DoorOpen size={18} /> Войти по коду</button>
        </div>
        <div className="feature-row">
          <span><LockKeyhole /> Без облака</span><span><Users /> 1–8 игроков</span><span><Dices /> SRD 5.1</span>
        </div>
      </div>
      <div className="hero-art" aria-hidden="true">
        <div className="moon"/><div className="arch arch-one"/><div className="arch arch-two"/>
        <div className="quote-card"><span>ВЕДУЩИЙ</span><p>Колокол звучит снова — но башни на горизонте нет.</p><i>Ваш ход.</i></div>
      </div>
    </section> : <section className="form-stage">
      <button className="text-button" onClick={() => { setMode('home'); setError('') }}>← На главную</button>
      <div className="form-card">
        <div className="form-heading">
          <div className="icon-well">{mode === 'host' ? <Crown /> : <DoorOpen />}</div>
          <div><span className="kicker">{mode === 'host' ? 'НОВАЯ ИСТОРИЯ' : 'ПРИСОЕДИНЕНИЕ'}</span><h2>{mode === 'host' ? 'Создать лобби' : 'Войти в игру'}</h2></div>
        </div>
        {mode === 'host' ? <form onSubmit={createLobby} className="stack-form">
          <label>Название кампании<input name="name" required minLength={2} placeholder="Серебро под чёрным снегом" /></label>
          <div className="split"><label>Мест<select name="max_players" defaultValue="5"><option>1</option><option>2</option><option>3</option><option>4</option><option>5</option><option>6</option><option>7</option><option>8</option></select></label><label>Сложность<select name="difficulty" defaultValue="hard"><option value="normal">Normal</option><option value="hard">Hard</option><option value="nightmare">Nightmare</option></select></label></div>
          <label>Короткое описание<input name="description" placeholder="Опасная экспедиция на границе мира" /></label>
          <label>Тон<input name="tone" defaultValue="Мрачное героическое фэнтези" /></label>
          <label>Что игроки знают о мире<textarea name="lore_public" rows={3} placeholder="Публичная вводная..." /></label>
          <details><summary>Секреты и безопасность</summary><div className="details-body"><label>Скрытая правда<textarea name="lore_secret" rows={3} placeholder="Только для Ведущего и хоста" /></label><div className="split"><label>Пароль<input name="password" type="password" /></label><label>Стоп-слово<input name="stop_word" defaultValue="стоп" /></label></div></div></details>
          {error && <div className="error-box">{error}</div>}
          <button className="button primary full" disabled={busy}>{busy ? <Loader2 className="spin" /> : <Sparkles />} Создать комнату</button>
        </form> : <form onSubmit={joinLobby} className="stack-form join-form">
          <label>Код комнаты<input className="code-input" value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} required minLength={6} maxLength={6} placeholder="A7K9QP" /></label>
          <label>Как вас называть<input name="name" required minLength={2} placeholder="Олег" /></label>
          <label>Пароль, если нужен<input name="password" type="password" placeholder="Необязательно" /></label>
          {error && <div className="error-box">{error}</div>}
          <button className="button primary full" disabled={busy}>{busy ? <Loader2 className="spin" /> : <DoorOpen />} Войти в зал ожидания</button>
        </form>}
      </div>
    </section>}
    <footer>Независимый проект · Совместимость с SRD 5.1 (CC BY 4.0) · Не связан с Wizards of the Coast</footer>
  </main>
}

function CharacterBuilder({ code, token, onDone }: { code: string; token: string; onDone: () => void }) {
  const [step, setStep] = useState(1)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [data, setData] = useState({ name: '', ancestry: 'human', character_class: 'fighter', background: 'folk_hero', concept: '', goal: '', fear: '', secret: '' })
  const [abilities, setAbilities] = useState<Record<string, number>>({ str: 15, dex: 13, con: 14, int: 10, wis: 12, cha: 8 })
  const abilityNames: Record<string, string> = { str: 'Сила', dex: 'Ловкость', con: 'Телосложение', int: 'Интеллект', wis: 'Мудрость', cha: 'Харизма' }
  function setField(key: string, value: string) { setData((old) => ({ ...old, [key]: value })) }
  async function submit() {
    setBusy(true); setError('')
    try { await api.character(code, { ...data, abilities }, token); onDone() }
    catch (e) { setError(friendlyError(e)) } finally { setBusy(false) }
  }
  return <div className="center-stage"><div className="builder-card">
    <div className="progress"><span style={{ width: `${step * 33.3}%` }} /></div>
    <div className="form-heading"><div className="icon-well"><Swords /></div><div><span className="kicker">ШАГ {step} ИЗ 3</span><h2>Ваш персонаж</h2></div></div>
    {step === 1 && <div className="stack-form">
      <label>Имя персонажа<input value={data.name} onChange={(e) => setField('name', e.target.value)} placeholder="Имя, которое запомнит мир" /></label>
      <div className="choice-grid">
        {Object.entries(ancestryNames).map(([id, name]) => <button key={id} className={`choice ${data.ancestry === id ? 'selected' : ''}`} onClick={() => setField('ancestry', id)}><span>{name}</span><small>{id === 'human' ? 'Гибкость' : id === 'dwarf' ? 'Стойкость' : 'Острые чувства'}</small></button>)}
      </div>
      <label>Класс<select value={data.character_class} onChange={(e) => setField('character_class', e.target.value)}>{Object.entries(classNames).map(([id, name]) => <option value={id} key={id}>{name}</option>)}</select></label>
    </div>}
    {step === 2 && <div className="stack-form">
      <label>Предыстория<select value={data.background} onChange={(e) => setField('background', e.target.value)}>{Object.entries(backgroundNames).map(([id, name]) => <option value={id} key={id}>{name}</option>)}</select></label>
      <label>Концепция<textarea rows={3} value={data.concept} onChange={(e) => setField('concept', e.target.value)} placeholder="Кто вы и почему отправились в путь?" /></label>
      <label>Цель<input value={data.goal} onChange={(e) => setField('goal', e.target.value)} placeholder="Чего вы хотите добиться?" /></label>
      <div className="split"><label>Страх<input value={data.fear} onChange={(e) => setField('fear', e.target.value)} /></label><label>Тайна<input value={data.secret} onChange={(e) => setField('secret', e.target.value)} /></label></div>
    </div>}
    {step === 3 && <div><p className="muted">Распределите стандартный набор. Каждое значение используется один раз.</p><div className="ability-grid">
      {Object.entries(abilityNames).map(([id, name]) => <label key={id}>{name}<select value={abilities[id]} onChange={(e) => setAbilities((old) => ({ ...old, [id]: Number(e.target.value) }))}>{[15,14,13,12,10,8].map((n) => <option key={n}>{n}</option>)}</select></label>)}
    </div><div className="sheet-preview"><Shield /><span>{data.name || 'Безымянный герой'}</span><small>{ancestryNames[data.ancestry]} · {classNames[data.character_class]} 1 уровня</small></div></div>}
    {error && <div className="error-box">{error}</div>}
    <div className="builder-actions">{step > 1 && <button className="button ghost" onClick={() => setStep(step - 1)}>Назад</button>}<button className="button primary" disabled={busy || (step === 1 && data.name.length < 2) || (step === 2 && data.goal.length < 2)} onClick={() => step < 3 ? setStep(step + 1) : submit()}>{step < 3 ? <>Продолжить <ChevronRight /></> : busy ? <Loader2 className="spin" /> : <><Check /> Готово</>}</button></div>
  </div></div>
}

function WaitingRoom({ lobby, me, role, refresh }: { lobby: Lobby; me?: Player; role: 'host'|'player'; refresh: () => void }) {
  const session = useAppStore((s) => s.session)!
  const [error, setError] = useState('')
  const invite = `${window.location.origin}/join/${lobby.code}`
  async function decide(id: string, approved: boolean) { try { await api.decide(lobby.code, id, approved, session.token); refresh() } catch (e) { setError(friendlyError(e)) } }
  async function start() { try { await api.start(lobby.code, session.token); refresh() } catch (e) { setError(friendlyError(e)) } }
  return <div className="waiting-layout">
    <section className="waiting-main">
      <span className="kicker">ЗАЛ ОЖИДАНИЯ</span><h1>{lobby.name}</h1><p>{lobby.description || lobby.lore_public || 'Мир ждёт своих героев.'}</p>
      {role === 'player' && me?.status === 'pending' && <div className="status-panel"><Loader2 className="spin" /><div><strong>Хост получил вашу заявку</strong><span>Ожидаем одобрения. Эту страницу можно оставить открытой.</span></div></div>}
      {role === 'host' && <div className="invite-card"><div><span>КОД КОМНАТЫ</span><strong>{lobby.code}</strong></div><button className="copy-button" onClick={() => navigator.clipboard.writeText(invite)}><Copy /> Скопировать ссылку</button></div>}
      <div className="section-title"><Users /><span>Участники</span><small>{lobby.players.filter((p) => p.status !== 'denied').length}/{lobby.max_players}</small></div>
      <div className="player-list">{lobby.players.filter((p) => p.status !== 'denied').map((player) => <div className="player-row" key={player.id}>
        <div className="avatar">{player.name.slice(0, 1).toUpperCase()}</div><div className="player-meta"><strong>{player.character?.name || player.name}</strong><span>{player.character ? `${ancestryNames[player.character.ancestry]} · ${classNames[player.character.character_class]}` : player.status === 'pending' ? 'Ожидает решения' : 'Создаёт персонажа'}</span></div>
        <div className={`status-pill ${player.status}`}>{player.status === 'ready' ? 'Готов' : player.status === 'pending' ? 'Новый' : 'Одобрен'}</div>
        {role === 'host' && player.status === 'pending' && <div className="row-actions"><button onClick={() => decide(player.id, true)} title="Одобрить"><Check /></button><button onClick={() => decide(player.id, false)} title="Отклонить"><X /></button></div>}
      </div>)}</div>
      {error && <div className="error-box">{error}</div>}
      {role === 'host' && <button className="button primary large" onClick={start} disabled={!lobby.players.some((p) => p.status === 'ready')}><Play /> Начать кампанию</button>}
    </section>
    <aside className="lore-panel"><BookOpen /><span className="kicker">О МИРЕ</span><h3>{lobby.tone}</h3><p>{lobby.lore_public || 'Старые дороги снова открыты, но не все, кто ступает на них, возвращаются прежними.'}</p><dl><div><dt>Сложность</dt><dd>{lobby.difficulty}</dd></div><div><dt>ИИ-Ведущий</dt><dd>{lobby.provider === 'mock' ? 'Mock · локально' : 'Подключён'}</dd></div></dl></aside>
  </div>
}

function EventCard({ event, speak }: { event: GameEvent; speak: (text: string) => void }) {
  const p = event.payload
  if (event.kind === 'player_action') return <div className="action-card"><div className="avatar small">{String(p.character_name ?? p.player_name).slice(0,1)}</div><div><span>{String(p.character_name ?? p.player_name)}</span><p>{String(p.text)}</p></div></div>
  if (event.kind === 'narration') return <article className="narration-card"><div className="narrator-label"><Feather /> ВЕДУЩИЙ <button onClick={() => speak(String(p.text))}><Volume2 /></button></div>{String(p.text).split('\n').map((line, i) => <p key={i}>{line}</p>)}</article>
  if (event.kind === 'roll') return <div className={`roll-card ${p.success ? 'success' : 'fail'}`}><Dices /><div><strong>{String(p.check).toUpperCase()}</strong><span>d20: {String(p.die)} {Number(p.modifier) >= 0 ? '+' : ''}{String(p.modifier)} = <b>{String(p.total)}</b> · СЛ {String(p.dc)}</span></div><i>{p.success ? 'УСПЕХ' : 'НЕУДАЧА'}</i></div>
  if (event.kind === 'safety_pause') return <div className="safety-card"><CirclePause />{String(p.text)}</div>
  if (event.kind === 'game_started') return <div className="system-line"><Sparkles /> Кампания «{String(p.campaign_title)}» начинается</div>
  return null
}

function GameView({ lobby, me, refresh }: { lobby: Lobby; me?: Player; refresh: () => void }) {
  const { session, events } = useAppStore()
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [voice, setVoice] = useState(false)
  const feedRef = useRef<HTMLDivElement>(null)
  const myTurn = session?.role === 'player' && lobby.current_turn_player_id === session.playerId
  useEffect(() => { feedRef.current?.scrollTo({ top: feedRef.current.scrollHeight, behavior: 'smooth' }) }, [events.length])
  function speak(value: string) { if (!voice || !('speechSynthesis' in window)) return; speechSynthesis.cancel(); const utterance = new SpeechSynthesisUtterance(value); utterance.lang = 'ru-RU'; utterance.rate = .94; speechSynthesis.speak(utterance) }
  async function send(event: FormEvent) { event.preventDefault(); if (!text.trim() || !session) return; setBusy(true); setError(''); const value = text.trim(); setText(''); try { await api.action(lobby.code, value, crypto.randomUUID(), session.token); refresh() } catch (e) { setError(friendlyError(e)); setText(value) } finally { setBusy(false) } }
  async function control(action: string) { if (!session) return; try { await api.control(lobby.code, action, session.token); refresh() } catch (e) { setError(friendlyError(e)) } }
  const current = lobby.players.find((p) => p.id === lobby.current_turn_player_id)
  return <div className="game-shell">
    <header className="game-header"><Brand compact /><div className="campaign-name"><span>{lobby.name}</span><small>{lobby.status === 'paused' ? 'ПАУЗА' : `СЦЕНА 1 · ${lobby.tone}`}</small></div><div className="header-actions"><button className={`icon-button ${voice ? 'active' : ''}`} onClick={() => setVoice(!voice)} title="Озвучка">{voice ? <Volume2 /> : <VolumeX />}</button>{session?.role === 'host' && <button className="button ghost small" onClick={() => control(lobby.status === 'paused' ? 'resume' : 'pause')}>{lobby.status === 'paused' ? <Play /> : <CirclePause />}{lobby.status === 'paused' ? 'Продолжить' : 'Пауза'}</button>}</div></header>
    <aside className="party-sidebar"><span className="kicker">ОТРЯД</span>{lobby.players.filter((p) => p.status === 'ready').map((player) => <div className={`party-member ${player.id === lobby.current_turn_player_id ? 'turn' : ''}`} key={player.id}><div className="avatar">{(player.character?.name || player.name).slice(0,1)}</div><div><strong>{player.character?.name}</strong><span>{classNames[player.character?.character_class ?? '']} · ур. 1</span>{player.character?.hp && <div className="hp"><i style={{width: `${(player.character.hp/(player.character.max_hp || 1))*100}%`}}/></div>}</div>{player.id === lobby.current_turn_player_id && <ChevronRight />}</div>)}</aside>
    <main className="story-column"><div className="scene-top"><span>ЗАСТАВА НА СТАРОЙ ДОРОГЕ</span><small>Сумерки · сырой ветер</small></div><div className="event-feed" ref={feedRef}>{events.map((event) => <EventCard key={event.id} event={event} speak={speak} />)}{events.length === 0 && <div className="loading-story"><Loader2 className="spin"/> Ведущий раскрывает сцену…</div>}</div>
      <div className="composer-wrap">{error && <div className="composer-error">{error}</div>}<div className={`turn-banner ${myTurn ? 'mine' : ''}`}>{lobby.status === 'paused' ? 'Игра на паузе' : session?.role === 'host' ? `Сейчас действует: ${current?.character?.name || current?.name || '—'}` : myTurn ? 'Ваш ход' : `Ход: ${current?.character?.name || current?.name || '—'}`}</div>{session?.role === 'player' ? <form className="composer" onSubmit={send}><MessageSquareText/><textarea value={text} onChange={(e) => setText(e.target.value)} placeholder={myTurn ? 'Опишите любое действие…' : 'Дождитесь своего хода…'} disabled={!myTurn || busy || lobby.status !== 'active'} rows={2}/><button disabled={!myTurn || !text.trim() || busy}>{busy ? <Loader2 className="spin"/> : <ChevronRight/>}</button></form> : <div className="host-observer"><Crown /> Вы наблюдаете как хост. Управление правилами и паузой доступно сверху.</div>}<small className="composer-hint">Свободный ввод · Сервер сам определит, нужен ли бросок · Стоп-слово ставит игру на паузу</small></div>
    </main>
    <aside className="scene-sidebar"><span className="kicker">СЦЕНА</span><div className="scene-stat"><Mic2/><div><strong>Звучит вдалеке</strong><span>Колокол без башни</span></div></div><div className="scene-stat"><Shield/><div><strong>Угроза</strong><span>{lobby.difficulty === 'nightmare' ? 'Смертельная' : lobby.difficulty === 'hard' ? 'Высокая' : 'Умеренная'}</span></div></div><div className="rule-note"><strong>Честная игра</strong><p>Опасность телеграфируется заранее. Броски и модификаторы видны группе.</p></div></aside>
  </div>
}

function SessionApp() {
  const { session, lobby, setLobby, events, lastEventId, addEvents, clearSession } = useAppStore()
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const eventCursor = useRef(lastEventId)
  useEffect(() => { eventCursor.current = lastEventId }, [lastEventId])
  const refresh = useCallback(async () => {
    if (!session) return
    try {
      const [nextLobby, nextEvents] = await Promise.all([api.lobby(session.code, session.token), api.events(session.code, eventCursor.current, session.token)])
      setLobby(nextLobby); addEvents(nextEvents.events, nextEvents.last_id); setError('')
    } catch (e) { setError(friendlyError(e)); if (e instanceof ApiError && [401,403].includes(e.status)) clearSession() }
    finally { setLoading(false) }
  }, [session, setLobby, addEvents, clearSession])
  useEffect(() => { refresh(); const timer = window.setInterval(refresh, 4000); return () => clearInterval(timer) }, [refresh])
  useEffect(() => {
    if (!session) return
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:'
    const ws = new WebSocket(`${proto}//${location.host}/ws/${session.code}?token=${encodeURIComponent(session.token)}`)
    ws.onmessage = refresh
    const ping = window.setInterval(() => { if (ws.readyState === WebSocket.OPEN) ws.send('ping') }, 20000)
    return () => { clearInterval(ping); ws.close() }
  }, [session, refresh])
  if (loading) return <div className="fullscreen-loader"><Brand/><Loader2 className="spin"/></div>
  if (!lobby || !session) return <div className="fullscreen-loader"><div className="error-box">{error || 'Сессия не найдена'}</div></div>
  const me = lobby.players.find((p) => p.id === session.playerId)
  if (session.role === 'player' && me?.status === 'approved' && !me.character) return <CharacterBuilder code={session.code} token={session.token} onDone={refresh} />
  if (lobby.status === 'active' || lobby.status === 'paused') return <GameView lobby={lobby} me={me} refresh={refresh} />
  return <WaitingRoom lobby={lobby} me={me} role={session.role} refresh={refresh} />
}

export default function App() {
  const { session, restoreSession } = useAppStore()
  const [checked, setChecked] = useState(false)
  useEffect(() => { restoreSession(pathCode()); setChecked(true) }, [restoreSession])
  if (!checked) return null
  return session ? <SessionApp /> : <Landing />
}
