import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  BookOpen, Check, ChevronRight, CirclePause, Copy, Crown, Dices, DoorOpen,
  Feather, Loader2, LockKeyhole, MessageSquareText, Mic2, Play, Shield,
  Sparkles, Swords, UserRoundCheck, Users, Volume2, VolumeX, X, Info,
  Map as MapIcon, ScrollText, Backpack, Coins,
} from 'lucide-react'
import { api, ApiError } from './api'
import { useAppStore } from './store'
import type { Discovery, GameEvent, Lobby, MapPlace, Player, UniverseMemory } from './types'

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
  const savedSessions = useAppStore((s) => s.savedSessions)
  const [mode, setMode] = useState<'home' | 'host' | 'join'>(pathCode() ? 'join' : 'home')
  const [code, setCode] = useState(pathCode() ?? '')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [creationKey, setCreationKey] = useState('')
  const [model, setModel] = useState<{ provider: string; model: string; available: boolean } | null>(null)
  const [availableWorlds, setAvailableWorlds] = useState<{ world_id: string; title: string; public_intro: string }[]>([])
  const [worldChoice, setWorldChoice] = useState('')
  const [worldFile, setWorldFile] = useState<File | null>(null)
  const worldFileInput = useRef<HTMLInputElement>(null)
  useEffect(() => {
    let active = true
    const check = () => api.model().then((result) => { if (active) setModel(result) }).catch(() => { if (active) setModel(null) })
    check()
    const timer = window.setInterval(check, 15000)
    return () => { active = false; clearInterval(timer) }
  }, [])
  useEffect(() => { if (mode === 'host') api.worlds().then((result) => setAvailableWorlds(result.worlds)).catch(() => setAvailableWorlds([])) }, [mode])

  async function createLobby(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError('')
    const form = new FormData(event.currentTarget)
    try {
      let worldPack: unknown = undefined
      if (worldFile) {
        if (worldFile.size > 128 * 1024) throw new Error('Файл мира больше 128 КиБ')
        try { worldPack = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(await worldFile.arrayBuffer())) } catch { throw new Error('Файл мира должен быть корректным JSON в UTF-8') }
        if (!worldPack || typeof worldPack !== 'object' || Array.isArray(worldPack)) throw new Error('Корень файла мира должен быть объектом JSON')
      }
      const result = await api.createLobby({
        name: form.get('name'), host_name: form.get('host_name'), description: form.get('description'), max_players: Number(form.get('max_players')),
        difficulty: form.get('difficulty'), tone: form.get('tone'), lore_public: form.get('lore_public'),
        lore_secret: form.get('lore_secret'), password: form.get('password'), stop_word: form.get('stop_word'),
        pvp_allowed: false, fade_to_black: true,
        ...(worldPack ? { world_pack: worldPack } : worldChoice ? { world_id: worldChoice } : {}),
      }, String(form.get('creation_key') ?? ''))
      setSession({ code: result.code, token: result.host_token, role: 'host', playerId: result.player_id })
      window.history.pushState({}, '', `/lobby/${result.code}`)
    } catch (e) { setError(e instanceof Error ? e.message : friendlyError(e)) } finally { setBusy(false) }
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

  async function generateCreationKey() {
    setError('')
    try { setCreationKey((await api.creationTicket()).key) } catch (e) { setError(friendlyError(e)) }
  }

  function reopen(code: string) {
    const saved = savedSessions.find((item) => item.code === code)
    if (!saved) return
    setSession(saved)
    window.history.pushState({}, '', `/lobby/${code}`)
  }

  return <main className="landing-shell">
    <nav className="landing-nav"><Brand /><span className="local-badge"><Shield size={14} /> Данные остаются у вас</span></nav>
    {mode === 'home' ? <section className="hero-grid">
      <div className="hero-copy">
        <div className="eyebrow"><Sparkles size={15} /> Локальный ИИ-Ведущий</div>
        <h1>Мир помнит.<br/><em>Вы выбираете.</em></h1>
        <p>Текстовые кампании с живыми NPC, честными правилами и полной свободой действий. Ваш компьютер — ваш игровой стол.</p>
        <div className="model-card"><Sparkles size={17} /><div><strong>Ведущий сейчас: {model?.model ?? 'Проверяем подключение…'}</strong><span>{model ? model.provider === 'mock' ? 'Демонстрационный режим' : model.available ? 'Модель отвечает' : 'Модель недоступна — возможен запасной ответ' : 'Состояние сервера неизвестно'}</span></div></div>
        <div className="hero-actions">
          <button className="button primary large" onClick={() => setMode('host')}><Crown size={18} /> Создать кампанию</button>
          <button className="button ghost large" onClick={() => setMode('join')}><DoorOpen size={18} /> Войти по коду</button>
        </div>
        {savedSessions.length > 0 && <div className="recent-campaigns"><strong>Ваши кампании</strong>{savedSessions.map((item) => <button key={item.code} className="button ghost" onClick={() => reopen(item.code)}>{item.name || item.code} · продолжить</button>)}</div>}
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
          <label>Ваше имя за игровым столом<input name="host_name" required minLength={2} placeholder="Олег" /></label>
          <div className="split"><label>Мест<select name="max_players" defaultValue="5"><option>1</option><option>2</option><option>3</option><option>4</option><option>5</option><option>6</option><option>7</option><option>8</option></select></label><label>Сложность<select name="difficulty" defaultValue="hard"><option value="normal">Normal</option><option value="hard">Hard</option><option value="nightmare">Nightmare</option></select></label></div>
          <label>Короткое описание<input name="description" placeholder="Опасная экспедиция на границе мира" /></label>
          <label>Мир кампании<select value={worldChoice} onChange={(event) => { setWorldChoice(event.target.value); if (event.target.value) { setWorldFile(null); if (worldFileInput.current) worldFileInput.current.value = '' } }}><option value="">Встроенный мир</option>{availableWorlds.map((world) => <option key={world.world_id} value={world.world_id}>{world.title}</option>)}</select></label>
          <label>Или загрузите свой JSON мира<input ref={worldFileInput} type="file" accept=".json,application/json" onChange={(event) => { const selected = event.target.files?.[0] ?? null; setWorldFile(selected); if (selected) setWorldChoice('') }} /></label>
          <p className="muted">Формат и пример: <a href="/api/worlds/guide" target="_blank" rel="noreferrer">инструкция по миру</a>. Файлы из папки data/worlds появятся в списке.</p>
          <label>Ключ создания кампании, если задан на сервере<input name="creation_key" type="text" autoComplete="off" value={creationKey} onChange={(event) => setCreationKey(event.target.value)} placeholder="Только для владельца сервера" /></label>
          {(location.hostname === '127.0.0.1' || location.hostname === 'localhost') && <button className="button ghost small" type="button" onClick={generateCreationKey}>Сгенерировать одноразовый ключ</button>}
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

function CampaignMenu({ code, role }: { code: string; role: 'host' | 'player' }) {
  const { session, clearSession, forgetSession } = useAppStore()
  const [error, setError] = useState('')
  function leave() { clearSession(); window.history.pushState({}, '', '/') }
  async function remove() {
    if (!session || !window.confirm('Удалить кампанию и все её данные без возможности восстановления?')) return
    try { await api.deleteLobby(code, session.token); forgetSession(code); window.history.pushState({}, '', '/') }
    catch (e) { setError(friendlyError(e)) }
  }
  return <details className="campaign-menu"><summary>Меню</summary><div><button onClick={leave}>Выйти из кампании</button>{role === 'host' && <button className="danger-action" onClick={remove}>Удалить кампанию</button>}{error && <small>{error}</small>}</div></details>
}

function WaitingRoom({ lobby, me, role, refresh }: { lobby: Lobby; me?: Player; role: 'host'|'player'; refresh: () => void }) {
  const session = useAppStore((s) => s.session)!
  const [error, setError] = useState('')
  const invite = lobby.invite_url || `${window.location.origin}/join/${lobby.code}`
  async function decide(id: string, approved: boolean) { try { await api.decide(lobby.code, id, approved, session.token); refresh() } catch (e) { setError(friendlyError(e)) } }
  async function start() { try { await api.start(lobby.code, session.token); refresh() } catch (e) { setError(friendlyError(e)) } }
  return <div className="waiting-layout">
    <section className="waiting-main">
      <CampaignMenu code={lobby.code} role={role} /><span className="kicker">ЗАЛ ОЖИДАНИЯ</span><h1>{lobby.name}</h1><p>{lobby.description || lobby.lore_public || 'Мир ждёт своих героев.'}</p>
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

function EventCard({ event, speak, onSuggestion }: { event: GameEvent; speak: (text: string) => void; onSuggestion: (text: string) => void }) {
  const p = event.payload
  if (event.kind === 'player_action') return <div className="action-card"><div className="avatar small">{String(p.character_name ?? p.player_name).slice(0,1)}</div><div><span>{String(p.character_name ?? p.player_name)}</span><p>{String(p.text)}</p></div></div>
  if (event.kind === 'narration') return <article className="narration-card"><div className="narrator-label"><Feather /> ВЕДУЩИЙ <button onClick={() => speak(String(p.text))} title="Озвучить этот текст"><Volume2 /></button></div>{String(p.text).split('\n').map((line, i) => <p key={i}>{line}</p>)}{Array.isArray(p.suggestions) && p.suggestions.length > 0 && <div className="narration-hints"><small>МОЖНО ПОПРОБОВАТЬ</small>{p.suggestions.slice(0, 3).map((hint, i) => <button type="button" key={i} onClick={() => onSuggestion(String(hint))}>{String(hint)}</button>)}</div>}</article>
  if (event.kind === 'roll') return <div className={`roll-card ${p.success ? 'success' : 'fail'}`}><Dices /><div><strong>{String(p.check).toUpperCase()}</strong><span>d20: {String(p.die)} {Number(p.modifier) >= 0 ? '+' : ''}{String(p.modifier)} = <b>{String(p.total)}</b> · СЛ {String(p.dc)}</span></div><i>{p.success ? 'УСПЕХ' : 'НЕУДАЧА'}</i></div>
  if (event.kind === 'safety_pause') return <div className="safety-card"><CirclePause />{String(p.text)}</div>
  if (event.kind === 'provider_warning') return <div className="provider-notice"><Info />{String(p.text)}</div>
  if (event.kind === 'game_started') return <div className="system-line"><Sparkles /> Кампания «{String(p.campaign_title)}» начинается</div>
  if (event.kind === 'world_intro') return <article className="intro-card"><span className="kicker">ПРЕЖДЕ ЧЕМ НАЧАТЬ</span><p>{String(p.text)}</p></article>
  if (event.kind === 'game_finished') return <div className="system-line"><BookOpen /> {String(p.text)}</div>
  if (event.kind === 'inventory') return <div className="system-line"><Backpack /> {String(p.character_name)}: {p.operation === 'take' ? 'взял' : p.operation === 'drop' ? 'оставил' : p.operation === 'buy' ? 'купил' : p.operation === 'sell' ? 'продал' : p.success ? 'украл' : 'не смог украсть'} {String(p.item)}</div>
  if (event.kind === 'gm_thinking') return <div className="thinking-line"><span className="thinking-orb" /> Ведущий обдумывает продолжение <span className="thinking-dots">•••</span></div>
  if (event.kind === 'scene_image') return <SceneIllustration imageId={String(p.image_id)} caption={String(p.caption)} />
  return null
}

function SceneIllustration({ imageId, caption }: { imageId: string; caption: string }) {
  const session = useAppStore((state) => state.session)
  const [url, setUrl] = useState('')
  useEffect(() => {
    if (!session) return
    let active = true
    let objectUrl = ''
    api.sceneImage(session.code, imageId, session.token).then((blob) => { objectUrl = URL.createObjectURL(blob); if (active) setUrl(objectUrl); else URL.revokeObjectURL(objectUrl) }).catch(() => undefined)
    return () => { active = false; if (objectUrl) URL.revokeObjectURL(objectUrl) }
  }, [session, imageId])
  return url ? <figure className="scene-illustration"><img src={url} alt={caption} /><figcaption>{caption}</figcaption></figure> : null
}

function MemoryPanel({ code, token, close }: { code: string; token: string; close: () => void }) {
  const [memory, setMemory] = useState<UniverseMemory | null>(null)
  const [summary, setSummary] = useState('')
  const [facts, setFacts] = useState('')
  const [selected, setSelected] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const reload = useCallback(async () => { try { setMemory(await api.memory(code, token)) } catch (e) { setError(friendlyError(e)) } }, [code, token])
  useEffect(() => { reload() }, [reload])
  function choose(id: string, value: string, lines: string[]) { setSelected(id); setSummary(value); setFacts(lines.join('\n')) }
  async function draft() { setBusy(true); setError(''); try { const result = await api.draftScene(code, token); await reload(); choose(result.id, result.summary, result.facts) } catch (e) { setError(friendlyError(e)) } finally { setBusy(false) } }
  async function resolve(approve: boolean) { if (!selected) return; setBusy(true); setError(''); try { if (approve) await api.approveDraft(code, selected, summary, facts.split('\n').map((x) => x.trim()).filter(Boolean), token); else await api.rejectDraft(code, selected, token); setSelected(''); await reload() } catch (e) { setError(friendlyError(e)) } finally { setBusy(false) } }
  return <div className="memory-backdrop" onClick={close}><section className="memory-panel" onClick={(event) => event.stopPropagation()} aria-label="Летопись мира">
    <div className="memory-heading"><div><span className="kicker">ЛЕТОПИСЬ</span><h2>Память мира</h2></div><button className="icon-button" onClick={close} title="Закрыть"><X /></button></div>
    <p className="muted">После сцены создайте черновик. В общий канон попадёт только утверждённый вами текст.</p>
    <button className="button primary" onClick={draft} disabled={busy}><BookOpen /> Завершить сцену и создать черновик</button>
    {error && <div className="error-box">{error}</div>}
    <div className="memory-columns"><div><h3>Черновики</h3>{memory?.drafts.filter((item) => item.status === 'pending').map((item) => <button key={item.id} className={`memory-entry ${selected === item.id ? 'selected' : ''}`} onClick={() => choose(item.id, item.summary, item.facts)}>{item.summary.slice(0, 130)}</button>)}{!memory?.drafts.some((item) => item.status === 'pending') && <p className="muted">Пока нет черновиков.</p>}</div><div><h3>Общий канон</h3>{memory?.universe.entries.slice(-12).reverse().map((entry) => <div className="canon-entry" key={entry.id}><small>{entry.campaign}</small><p>{entry.summary}</p></div>)}{!memory?.universe.entries.length && <p className="muted">Мир ещё не записан.</p>}</div></div>
    {selected && <div className="memory-editor"><h3>Проверить и утвердить</h3><label>Итог сцены<textarea rows={4} value={summary} onChange={(event) => setSummary(event.target.value)} /></label><label>Устойчивые факты, по одному в строке<textarea rows={4} value={facts} onChange={(event) => setFacts(event.target.value)} /></label><div className="memory-actions"><button className="button ghost" onClick={() => resolve(false)} disabled={busy}>Отклонить</button><button className="button primary" onClick={() => resolve(true)} disabled={busy || summary.trim().length < 2}><Check /> Утвердить в канон</button></div></div>}
  </section></div>
}

function WorldPanel({ code, token, mode, role, close }: { code: string; token: string; mode: 'map' | 'journal'; role: 'host' | 'player'; close: () => void }) {
  const [places, setPlaces] = useState<MapPlace[]>([])
  const [discoveries, setDiscoveries] = useState<Discovery[]>([])
  const [summaries, setSummaries] = useState<string[]>([])
  const [error, setError] = useState('')
  const reload = useCallback(async () => {
    try { const [map, journal] = await Promise.all([api.map(code, token), api.journal(code, token)]); setPlaces(map.places); setDiscoveries(journal.discoveries); setSummaries(journal.summaries) }
    catch (e) { setError(friendlyError(e)) }
  }, [code, token])
  useEffect(() => { reload() }, [reload])
  async function addPlace(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const data = new FormData(event.currentTarget)
    try { await api.addMapPlace(code, { name: String(data.get('name')), description: String(data.get('description')), x: Number(data.get('x')), y: Number(data.get('y')) }, token); await reload(); event.currentTarget.reset() }
    catch (e) { setError(friendlyError(e)) }
  }
  return <div className="memory-backdrop" onClick={close}><section className="memory-panel world-panel" onClick={(event) => event.stopPropagation()}>
    <div className="memory-heading"><div><span className="kicker">{mode === 'map' ? 'ПУТИ И МЕСТА' : 'ЗАПИСИ ОТРЯДА'}</span><h2>{mode === 'map' ? 'Карта мира' : 'Дневник путешествия'}</h2></div><button className="icon-button" onClick={close} title="Закрыть"><X /></button></div>
    {error && <div className="error-box">{error}</div>}
    {mode === 'map' ? <><div className="map-board"><div className="map-road" />{places.map((place) => <div key={place.name} className="map-pin" style={{ left: `${place.x}%`, top: `${place.y}%` }} title={place.description}><span>✦</span><strong>{place.name}</strong></div>)}</div><p className="muted">Схематичная карта известных путей. Наведите на место для описания.</p>{role === 'host' && <form className="map-form" onSubmit={addPlace}><h3>Добавить место</h3><input name="name" required minLength={2} placeholder="Название" /><input name="description" required minLength={2} placeholder="Краткое описание" /><div className="split"><label>Позиция слева, %<input name="x" type="number" min="5" max="95" defaultValue="50" /></label><label>Позиция сверху, %<input name="y" type="number" min="5" max="95" defaultValue="50" /></label></div><button className="button primary">Отметить на карте</button></form>}</> : <><h3>Важные тезисы</h3>{summaries.map((summary, index) => <div className="canon-entry" key={index}><p>{summary}</p></div>)}{summaries.length === 0 && <p className="muted">Здесь появятся итоги сцен, утверждённые хостом.</p>}<h3>Открытые места, персонажи и подсказки</h3>{discoveries.map((entry) => <div className="canon-entry" key={`${entry.kind}-${entry.name}`}><small>{entry.kind === 'place' ? 'МЕСТО' : entry.kind === 'person' ? 'ПЕРСОНАЖ' : 'ПОДСКАЗКА'}</small><strong>{entry.name}</strong><p>{entry.description}</p></div>)}</>}
  </section></div>
}

function CharacterPanel({ lobby, me, token, close, refresh }: { lobby: Lobby; me?: Player; token: string; close: () => void; refresh: () => void }) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [placedItem, setPlacedItem] = useState('Факел')
  const host = useAppStore((state) => state.session?.role === 'host')
  const hero = me?.character
  if (!hero) return null
  const weight = (hero.inventory ?? []).reduce((total, item) => total + (lobby.item_catalog?.[item]?.weight ?? 1), 0)
  async function place() { setBusy(true); setError(''); try { await api.placeSceneItem(lobby.code, placedItem, token); await refresh() } catch (e) { setError(friendlyError(e)) } finally { setBusy(false) } }
  return <div className="memory-backdrop" onClick={close}><section className="memory-panel character-panel" onClick={(event) => event.stopPropagation()}>
    <div className="memory-heading"><div><span className="kicker">ЛИСТ ГЕРОЯ</span><h2>{hero.name}</h2></div><button className="icon-button" onClick={close}><X /></button></div>
    <p className="muted">{ancestryNames[hero.ancestry]} · {classNames[hero.character_class]} · уровень {hero.level}</p><p>{hero.concept || hero.goal}</p>
    <div className="character-vitals"><span>Здоровье <b>{hero.hp}/{hero.max_hp}</b></span><span>Защита <b>{hero.armor_class}</b></span><span>Монеты <b>{hero.gold ?? 10}</b></span></div>
    <div className="ability-grid">{Object.entries(hero.abilities ?? {}).map(([key, value]) => <div className="ability-chip" key={key}><small>{key.toUpperCase()}</small><strong>{value}</strong></div>)}</div>
    <h3>Рюкзак · вес {weight}/8</h3>{(hero.inventory ?? []).map((item, index) => <div className="item-row" key={`${item}-${index}`}><span>{item}</span><small>вес {lobby.item_catalog?.[item]?.weight ?? 1}</small></div>)}
    <h3>Рядом</h3><p className="muted">Окружение: {(lobby.surroundings ?? []).join(' · ') || 'ничего примечательного'}</p><p className="muted">Доступные предметы: {(lobby.scene_items ?? []).join(' · ') || 'нет'}</p>
    {host && <div className="item-grant"><select value={placedItem} onChange={(event) => setPlacedItem(event.target.value)}>{Object.keys(lobby.item_catalog ?? {}).map((item) => <option key={item}>{item}</option>)}</select><button className="button ghost small" disabled={busy} onClick={place}>Положить рядом</button></div>}
    {lobby.merchant_present && <><h3>У торговца</h3>{lobby.shop_items?.map((item) => <div className="item-row" key={item}><span>{item}</span><small>{lobby.item_catalog?.[item]?.price} монет</small></div>)}</>}
    {error && <div className="error-box">{error}</div>}<p className="muted">Чтобы взять, выбросить, купить, продать или украсть, напишите действие в поле хода.</p>
  </section></div>
}

function GameView({ lobby, me, refresh }: { lobby: Lobby; me?: Player; refresh: () => void }) {
  const { session, events } = useAppStore()
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [voice, setVoice] = useState(false)
  const [memoryOpen, setMemoryOpen] = useState(false)
  const [worldOpen, setWorldOpen] = useState<'map' | 'journal' | null>(null)
  const [characterOpen, setCharacterOpen] = useState(false)
  const [imageBusy, setImageBusy] = useState(false)
  const [discoveries, setDiscoveries] = useState<Discovery[]>([])
  const feedRef = useRef<HTMLDivElement>(null)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const lastSpokenId = useRef(0)
  const submitted = !!session?.playerId && lobby.submitted_player_ids?.includes(session.playerId)
  const myTurn = !!session?.playerId && (lobby.turn_mode === 'combat' ? lobby.current_turn_player_id === session.playerId : !submitted)
  useEffect(() => { if (session) api.journal(lobby.code, session.token).then((result) => setDiscoveries(result.discoveries)).catch(() => undefined) }, [lobby.code, session, events.length])
  const thinking = events.length > 0 && events[events.length - 1].kind === 'gm_thinking'
  useEffect(() => { feedRef.current?.scrollTo({ top: feedRef.current.scrollHeight, behavior: 'smooth' }) }, [events.length])
  function speak(value: string) {
    if (!window.speechSynthesis || !window.SpeechSynthesisUtterance) { setError('Этот браузер не поддерживает озвучку текста'); return }
    const synth = window.speechSynthesis
    synth.cancel()
    if (synth.paused) synth.resume()
    const utterance = new SpeechSynthesisUtterance(value)
    utterance.lang = 'ru-RU'; utterance.rate = .94
    const russian = synth.getVoices().find((item) => item.lang.toLowerCase().startsWith('ru'))
    if (russian) utterance.voice = russian
    utterance.onerror = (event) => { if (event.error !== 'interrupted' && event.error !== 'canceled') setError('Не удалось озвучить текст. Проверьте голосовые пакеты браузера и звук.') }
    synth.speak(utterance)
  }
  function toggleVoice() {
    if (voice) { window.speechSynthesis?.cancel(); setVoice(false); return }
    setVoice(true)
    const latest = [...events].reverse().find((item) => item.kind === 'narration')
    if (latest) { lastSpokenId.current = latest.id; speak(String(latest.payload.text)) }
  }
  useEffect(() => {
    if (!voice) return
    const latest = [...events].reverse().find((item) => item.kind === 'narration')
    if (latest && latest.id > lastSpokenId.current) { lastSpokenId.current = latest.id; speak(String(latest.payload.text)) }
  }, [voice, events.length])
  function chooseSuggestion(value: string) { setText(value); textareaRef.current?.focus() }
  async function send(event: FormEvent) { event.preventDefault(); if (!text.trim() || !session) return; setBusy(true); setError(''); const value = text.trim(); setText(''); try { await api.action(lobby.code, value, crypto.randomUUID(), session.token); refresh() } catch (e) { setError(friendlyError(e)); setText(value) } finally { setBusy(false) } }
  async function control(action: string) { if (!session) return; try { await api.control(lobby.code, action, session.token); refresh() } catch (e) { setError(friendlyError(e)) } }
  async function skipRound() { if (!session) return; try { await api.skipRound(lobby.code, session.token); refresh() } catch (e) { setError(friendlyError(e)) } }
  async function illustrate() { if (!session) return; setImageBusy(true); setError(''); try { await api.generateSceneImage(lobby.code, session.token); await refresh() } catch (e) { setError(friendlyError(e)) } finally { setImageBusy(false) } }
  const current = lobby.players.find((p) => p.id === lobby.current_turn_player_id)
  return <div className="game-shell">
    <header className="game-header"><Brand compact /><div className="campaign-name"><span>{lobby.name}</span><small>{lobby.status === 'paused' ? 'ПАУЗА' : lobby.status === 'finished' ? 'КАМПАНИЯ ЗАВЕРШЕНА' : lobby.tone}</small></div><div className="header-actions"><button className="icon-button" onClick={() => setCharacterOpen(true)} title="Герой"><Backpack /></button><button className="icon-button" onClick={() => setWorldOpen('map')} title="Карта"><MapIcon /></button><button className="icon-button" onClick={() => setWorldOpen('journal')} title="Дневник"><ScrollText /></button><button className={`icon-button ${voice ? 'active' : ''}`} onClick={toggleVoice} title="Автоматическая озвучка">{voice ? <Volume2 /> : <VolumeX />}</button>{session?.role === 'host' && <><button className="button ghost small" onClick={illustrate} disabled={imageBusy} title="Создать иллюстрацию сцены">{imageBusy ? <Loader2 className="spin" /> : <Sparkles />} Иллюстрация</button><button className="button ghost small" onClick={() => setMemoryOpen(true)}><BookOpen /> Летопись</button>{lobby.status !== 'finished' && <button className="button ghost small" onClick={() => control(lobby.status === 'paused' ? 'resume' : 'pause')}>{lobby.status === 'paused' ? <Play /> : <CirclePause />}{lobby.status === 'paused' ? 'Продолжить' : 'Пауза'}</button>}{lobby.status === 'paused' && <button className="button ghost small" onClick={() => control('finish')}>Завершить</button>}</>}<CampaignMenu code={lobby.code} role={session?.role ?? 'player'} /></div></header>
    <aside className="party-sidebar"><span className="kicker">ОТРЯД</span>{lobby.players.filter((p) => p.status === 'ready').map((player) => <div className={`party-member ${player.id === lobby.current_turn_player_id ? 'turn' : ''}`} key={player.id}><div className="avatar">{(player.character?.name || player.name).slice(0,1)}</div><div><strong>{player.character?.name}</strong><span>{classNames[player.character?.character_class ?? '']} · ур. 1</span>{player.character?.hp && <div className="hp"><i style={{width: `${(player.character.hp/(player.character.max_hp || 1))*100}%`}}/></div>}</div>{player.id === lobby.current_turn_player_id && <ChevronRight />}</div>)}{session?.role === 'host' && lobby.status === 'active' && (lobby.turn_mode === 'combat' || lobby.submitted_player_ids?.length > 0) && <button className="sidebar-link" onClick={skipRound}>Пропустить ожидающих →</button>}<div className="sidebar-divider"/><span className="kicker">ЗАПОМНИЛИ</span>{discoveries.slice(-10).reverse().map((entry) => <div className="discovery-tip" key={`${entry.kind}-${entry.name}`} tabIndex={0}><span>{entry.kind === 'person' ? '♟' : entry.kind === 'place' ? '⌂' : '✦'} {entry.name}</span><div className="discovery-popover">{entry.description}</div></div>)}<button className="sidebar-link" onClick={() => setWorldOpen('journal')}>Весь дневник →</button></aside>
    <main className="story-column"><div className="scene-top"><span>{lobby.turn_mode === 'combat' ? 'БОЕВАЯ СЦЕНА' : 'ОБЩИЙ РАУНД'}</span><small>{thinking ? 'Ведущий думает…' : lobby.turn_mode === 'combat' ? 'Действуйте по очереди' : 'Каждый описывает действие'}</small></div><div className="event-feed" ref={feedRef}>{events.filter((event) => event.kind !== 'gm_thinking' || event.id === events[events.length - 1]?.id).map((event) => <EventCard key={event.id} event={event} speak={speak} onSuggestion={chooseSuggestion} />)}{events.length === 0 && <div className="loading-story"><Loader2 className="spin"/> Ведущий раскрывает сцену…</div>}</div>
      <div className="composer-wrap">{error && <div className="composer-error">{error}</div>}<div className={`turn-banner ${myTurn ? 'mine' : ''}`}>{lobby.status === 'finished' ? 'Кампания завершена — начните новую историю в той же вселенной' : lobby.status === 'paused' ? 'Игра на паузе' : lobby.turn_mode === 'combat' ? myTurn ? 'Ваш боевой ход' : `Ход: ${current?.character?.name || current?.name || '—'}` : submitted ? 'Действие записано — ждём остальных' : 'Опишите своё действие'}</div><form className="composer" onSubmit={send}><MessageSquareText/><textarea ref={textareaRef} value={text} onChange={(e) => setText(e.target.value)} placeholder={lobby.status === 'finished' ? 'История завершена' : myTurn ? 'Опишите действие, покупку или предмет…' : 'Дождитесь следующего раунда…'} disabled={!myTurn || busy || lobby.status !== 'active'} rows={2}/><button disabled={!myTurn || !text.trim() || busy || lobby.status !== 'active'}>{busy ? <Loader2 className="spin"/> : <ChevronRight/>}</button></form><small className="composer-hint">Покупку, кражу и предметы описывайте словами · Стоп-слово ставит игру на паузу</small></div>
    </main>
    <aside className="scene-sidebar"><span className="kicker">ВАШ ГЕРОЙ</span><button className="hero-sheet-button" onClick={() => setCharacterOpen(true)}><div className="avatar">{me?.character?.name.slice(0,1) || '•'}</div><div><strong>{me?.character?.name || 'Герой'}</strong><span>{classNames[me?.character?.character_class ?? '']}</span></div><ChevronRight /></button><div className="scene-stat"><Shield/><div><strong>Здоровье и защита</strong><span>{me?.character?.hp}/{me?.character?.max_hp} ОЗ · КД {me?.character?.armor_class}</span></div></div><div className="scene-stat"><Coins/><div><strong>Монеты</strong><span>{me?.character?.gold ?? 10}</span></div></div><button className="sidebar-link" onClick={() => setCharacterOpen(true)}><Backpack size={15}/> Инвентарь и характеристики →</button><div className="rule-note"><strong>Честная игра</strong><p>Опасность видна заранее. Предметы и монеты меняет только сервер.</p></div></aside>
    {memoryOpen && session?.role === 'host' && <MemoryPanel code={lobby.code} token={session.token} close={() => setMemoryOpen(false)} />}
    {worldOpen && session && <WorldPanel code={lobby.code} token={session.token} role={session.role} mode={worldOpen} close={() => setWorldOpen(null)} />}
    {characterOpen && session && <CharacterPanel lobby={lobby} me={me} token={session.token} close={() => setCharacterOpen(false)} refresh={refresh} />}
  </div>
}

function SessionApp() {
  const { session, lobby, setLobby, events, lastEventId, addEvents, forgetSession } = useAppStore()
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const eventCursor = useRef(lastEventId)
  useEffect(() => { eventCursor.current = lastEventId }, [lastEventId])
  const refresh = useCallback(async () => {
    if (!session) return
    try {
      const [nextLobby, nextEvents] = await Promise.all([api.lobby(session.code, session.token), api.events(session.code, eventCursor.current, session.token)])
      setLobby(nextLobby); addEvents(nextEvents.events, nextEvents.last_id); setError('')
    } catch (e) { setError(friendlyError(e)); if (e instanceof ApiError && [401,403].includes(e.status)) forgetSession(session.code) }
    finally { setLoading(false) }
  }, [session, setLobby, addEvents, forgetSession])
  useEffect(() => { refresh(); const timer = window.setInterval(refresh, 4000); return () => clearInterval(timer) }, [refresh])
  useEffect(() => {
    if (!session) return
    const activeSession = session
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:'
    let active = true
    let ws: WebSocket | null = null
    let retry: number | undefined
    function connect() {
      if (!active) return
      ws = new WebSocket(`${proto}//${location.host}/ws/${activeSession.code}?token=${encodeURIComponent(activeSession.token)}`)
      ws.onopen = () => { refresh() }
      ws.onmessage = refresh
      ws.onclose = () => { if (active) retry = window.setTimeout(connect, 3000) }
    }
    connect()
    const ping = window.setInterval(() => { if (ws?.readyState === WebSocket.OPEN) ws.send('ping') }, 20000)
    return () => { active = false; clearInterval(ping); clearTimeout(retry); ws?.close() }
  }, [session, refresh])
  if (loading) return <div className="fullscreen-loader"><Brand/><Loader2 className="spin"/></div>
  if (!lobby || !session) return <div className="fullscreen-loader"><div className="error-box">{error || 'Сессия не найдена'}</div></div>
  const me = lobby.players.find((p) => p.id === session.playerId)
  if (me?.status === 'approved' && !me.character) return <CharacterBuilder code={session.code} token={session.token} onDone={refresh} />
  if (lobby.status === 'active' || lobby.status === 'paused' || lobby.status === 'finished') return <GameView lobby={lobby} me={me} refresh={refresh} />
  return <WaitingRoom lobby={lobby} me={me} role={session.role} refresh={refresh} />
}

export default function App() {
  const { session, restoreSession } = useAppStore()
  const [checked, setChecked] = useState(false)
  useEffect(() => { restoreSession(pathCode()); setChecked(true) }, [restoreSession])
  if (!checked) return null
  return session ? <SessionApp /> : <Landing />
}
