import { EV, A11Y_ACT, ROLE, A11Y_FLAG, CTRL_OVERLAY, EDIT_OP, STRIDE } from './abi.js'
import { bindEditor } from './editor.js'
import { openWindow } from './window.js'
import { load, renderer } from './render.js'

// Browsers wrap `setTimeout` delays past signed 32-bit int max to 1 ms.
export const MAX_TIMEOUT_MS = 2_147_483_647

export function clampTimeoutMs(delayMs) {
  if (typeof delayMs !== 'number' || Number.isNaN(delayMs) || delayMs <= 0) return 0
  if (!Number.isFinite(delayMs) || delayMs >= MAX_TIMEOUT_MS) return MAX_TIMEOUT_MS
  return Math.ceil(delayMs)
}

function applyOverlayBoxStyle(el) {
  el.style.position = 'absolute'
  el.style.inset = '0'
  el.style.width = '100%'
  el.style.height = '100%'
  el.style.pointerEvents = 'none'
}

// Mounts `#overlay`, `#overlay-labels`, and `#access-overlay` directly after `#access` so
// opaque overlays paint above base HTML inputs while overlay-owned controls stay visible
// above `#overlay-labels` and `pointer-events: none` keeps uncovered controls interactive.
export function ensureOverlayCanvases(surface, access) {
  const createdIds = []
  const placeAfter = (id, tag, ariaHidden, after) => {
    let c = document.getElementById(id)
    if (!c) {
      c = document.createElement(tag)
      c.id = id
      createdIds.push(id)
    }
    if (ariaHidden) c.setAttribute('aria-hidden', 'true')
    applyOverlayBoxStyle(c)
    const next = after?.parentNode === surface ? after.nextSibling : null
    if (next !== c) {
      if (next) surface.insertBefore(c, next)
      else if (c.parentNode !== surface || c.nextSibling !== null) surface.appendChild(c)
    }
    return c
  }
  const overlayBack = placeAfter('overlay', 'canvas', true, access)
  const overlayLabels = placeAfter('overlay-labels', 'canvas', true, overlayBack)
  const accessOverlay = placeAfter('access-overlay', 'div', false, overlayLabels)
  return { overlayBack, overlayLabels, accessOverlay, createdIds }
}

const HOST_STYLE_ID = 'blood-ui-host-style'
const HOST_STYLE_CSS = `@layer blood-ui-host {
  #surface { position: relative; overflow: clip; }
  #surface > :is(canvas, #access, #access-overlay),
  :is(#access, #access-overlay) button { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }
  :is(#access, #access-overlay) button { margin: 0; background: none; border: 0; padding: 0; color: transparent; border-radius: 10px; }
  :is(#access, #access-overlay) button:focus-visible { outline: 2px solid var(--focus); outline-offset: -3px; border-radius: 10px; }
  :is(#access, #access-overlay) input { position: absolute; top: 0; left: 0; margin: 0; pointer-events: auto; user-select: text; touch-action: auto; background: transparent; border: 0; padding: 0 10px; font: 13px system-ui; color: var(--ink); caret-color: var(--accent); border-radius: 10px; min-width: 0; box-sizing: border-box; outline: none; }
  :is(#access, #access-overlay):not(.blood-focus) input:focus-visible,
  :is(#access, #access-overlay).no-shapes input:focus-visible { outline: 2px solid var(--focus); outline-offset: 2px; }
  @media (forced-colors: none) {
    :is(#access, #access-overlay).blood-focus:not(.no-shapes) button:focus-visible { outline: none; }
  }
  @media (forced-colors: active) {
    :is(#access, #access-overlay) input:focus { outline: 2px solid Highlight; }
  }
  :is(#access, #access-overlay).pointer-focus :is(input, button):focus { outline: none; }
  .blood-ui-sr-only { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; border: 0; pointer-events: none; }
}`
const hostStyleState = new WeakMap()

// Prepends layered fallback CSS for the invisible accessibility mirror so host pages do not need
// to duplicate mirror positioning/hiding rules; both later host @layers and unlayered CSS win.
export function ensureHostStyle() {
  if (typeof document === 'undefined' || !document.head) return () => {}
  // Redspine admin pre-serves these rules in admin.css so CSP style-src 'self' needs no inline style.
  if (document.getElementById('redspine-admin-css')) return () => {}
  const doc = document
  const head = doc.head
  let state = hostStyleState.get(doc)
  if (!state) {
    state = { refs: 0, ownedEl: null }
    hostStyleState.set(doc, state)
  }
  const existingStyle = doc.getElementById(HOST_STYLE_ID)
  if (!existingStyle) {
    const styleEl = doc.createElement('style')
    styleEl.id = HOST_STYLE_ID
    styleEl.textContent = HOST_STYLE_CSS
    head.insertBefore(styleEl, head.firstChild ?? null)
    state.ownedEl = styleEl
  } else if (state.ownedEl && existingStyle !== state.ownedEl) {
    state.ownedEl = null
  }
  state.refs++
  let released = false
  return () => {
    if (released) return
    released = true
    state.refs = Math.max(0, state.refs - 1)
    if (state.refs === 0) {
      if (state.ownedEl && state.ownedEl.isConnected !== false) state.ownedEl.remove()
      state.ownedEl = null
      hostStyleState.delete(doc)
    }
  }
}

function applySrOnlyStyle(el) {
  el.style.position = 'absolute'
  el.style.width = '1px'
  el.style.height = '1px'
  el.style.padding = '0'
  el.style.margin = '-1px'
  el.style.overflow = 'hidden'
  el.style.clipPath = 'inset(50%)'
  el.style.whiteSpace = 'nowrap'
  el.style.border = '0'
  el.style.pointerEvents = 'none'
}

// Pre-mounts polite/assertive live regions as siblings before `surface` (outside `#access` and
// `#access-overlay`) so modal `inert` masking never silences announcements and `surface.children`
// ordering stays unchanged.
export function ensureLiveRegions(surface) {
  const parent = surface?.parentNode
  if (typeof document === 'undefined' || !parent) {
    return { polite: null, assertive: null, createdIds: [] }
  }
  const createdIds = []
  const mount = (id, politeness) => {
    let node = document.getElementById(id)
    let created = false
    if (!node) {
      node = document.createElement('div')
      node.id = id
      applySrOnlyStyle(node)
      createdIds.push(id)
      created = true
    }
    if (node.classList && !node.classList.contains('blood-ui-sr-only')) node.classList.add('blood-ui-sr-only')
    if (node.getAttribute?.('aria-live') == null) node.setAttribute?.('aria-live', politeness)
    if (node.getAttribute?.('aria-atomic') == null) node.setAttribute?.('aria-atomic', 'true')
    if ((created || !node.parentNode) && node.parentNode !== parent) parent.insertBefore(node, surface)
    return node
  }
  try {
    const polite = mount('blood-ui-live-polite', 'polite')
    const assertive = mount('blood-ui-live-assertive', 'assertive')
    return { polite, assertive, createdIds }
  } catch (err) {
    for (const id of createdIds) document.getElementById(id)?.remove()
    throw err
  }
}

// Clears synchronously and writes on a 0 ms timer (not requestAnimationFrame, which suspends in
// hidden tabs) so repeated identical messages re-announce and same-tick messages coalesce.
export function createAnnouncer(politeEl, assertiveEl) {
  let destroyed = false
  const makeSlot = el => ({ el, pending: [], timer: null })
  const politeSlot = makeSlot(politeEl)
  const assertiveSlot = makeSlot(assertiveEl)
  const flush = slot => {
    slot.timer = null
    if (destroyed || !slot.el || !slot.pending.length) { slot.pending.length = 0; return }
    const msg = slot.pending.join('\n')
    slot.pending.length = 0
    slot.el.textContent = msg
  }
  const announce = (text, polite = true) => {
    if (destroyed || typeof text !== 'string') return false
    const cleaned = text.replace(/\u200B+$/g, '')
    if (!cleaned.trim()) return false
    const slot = polite ? politeSlot : assertiveSlot
    if (!slot.el) return false
    slot.pending.push(cleaned)
    if (slot.timer === null) {
      slot.el.textContent = ''
      if (typeof setTimeout === 'function') {
        slot.timer = setTimeout(() => flush(slot), 0)
      } else {
        flush(slot)
      }
    }
    return true
  }
  const destroy = () => {
    destroyed = true
    for (const slot of [politeSlot, assertiveSlot]) {
      if (slot.timer !== null && typeof clearTimeout === 'function') clearTimeout(slot.timer)
      slot.timer = null
      slot.pending.length = 0
    }
  }
  return { announce, destroy }
}

const AUTHENTICATED_SCREENS = new Set(['home', 'catalog', 'explore', 'work', 'imports', 'jobs', 'devices', 'options', 'stats', 'history', 'updates', 'sources', 'shell'])
const SHELL_SCREEN_META = {
  home: { label: 'Home', nav: 'Home' },
  catalog: { label: 'Library', nav: 'Library' },
  explore: { label: 'Explore', nav: 'Explore' },
  work: { label: 'Book', nav: 'Library' },
  imports: { label: 'Add books', nav: 'Imports' },
  jobs: { label: 'Activity', nav: 'Activity' },
  devices: { label: 'Devices', nav: 'Devices' },
  options: { label: 'Options', nav: 'Options' },
  stats: { label: 'Reading stats', nav: 'Stats' },
  history: { label: 'History', nav: 'History' },
  updates: { label: 'Updates', nav: 'Updates' },
  sources: { label: 'Sources', nav: 'Explore' },
  setup: { label: 'Set up', nav: '' },
  login: { label: 'Sign in', nav: '' },
  boot: { label: 'Loading', nav: '' },
  shell: { label: '', nav: '' },
  unknown: { label: '', nav: '' },
}
const DEFAULT_DOCUMENT_TITLE = 'Redspine Admin · Blood Web'
const NAV_LABELS = {
  home: 'Home',
  library: 'Library',
  catalog: 'Library',
  explore: 'Explore',
  work: 'Library',
  imports: 'Imports',
  jobs: 'Jobs',
  devices: 'Devices',
  options: 'Options',
}

function navLabelForValue(value) {
  return NAV_LABELS[String(value || '').trim().toLowerCase()] || ''
}

// Derives a stable screen key, human label and active nav label from the rendered frame's
// accessibility text/controls so host.js can keep document title, active nav state and CSS hooks
// in sync without changing the wasm ABI or relying on any fixed screen order.
export function deriveShellState(frame, previousScreen = 'unknown', knownScreen = '') {
  const runs = Array.isArray(frame?.runs) ? frame.runs : []
  let viewing = ''
  for (const run of runs) {
    const text = typeof run?.text === 'string' ? run.text.trim() : ''
    if (!text) continue
    if (text.startsWith('Viewing:')) {
      viewing = text.slice(8).trim()
      if (viewing) break
    }
  }
  const controls = Array.isArray(frame?.controls) ? frame.controls : []
  const names = new Set()
  for (const c of controls) {
    if (typeof c?.name === 'string' && c.name) names.add(c.name)
  }
  let screen = (typeof knownScreen === 'string' && knownScreen) ? knownScreen : 'unknown'
  if (screen !== 'unknown') {
    // Locale-independent screen key reported directly by wasm api_screen().
  } else if (viewing) {
    const key = viewing.toLowerCase()
    if (key === 'home' || key === 'inicio' || key === 'الرئيسية') screen = 'home'
    else if (key === 'library' || key === 'biblioteca' || key === 'المكتبة') screen = 'catalog'
    else if (key === 'explore' || key === 'explorar' || key === 'استكشاف') screen = 'explore'
    else if (key === 'book details' || key === 'detalles' || key === 'تفاصيل') screen = 'work'
    else if (key === 'imports' || key === 'importaciones' || key === 'الاستيراد') screen = 'imports'
    else if (key === 'jobs' || key === 'activity' || key === 'actividad' || key === 'النشاط') screen = 'jobs'
    else if (key === 'devices' || key === 'dispositivos' || key === 'الأجهزة') screen = 'devices'
    else if (key === 'options' || key === 'opciones' || key === 'الإعدادات') screen = 'options'
    else if (key === 'reading stats' || key === 'stats' || key === 'estadísticas' || key === 'الإحصائيات') screen = 'stats'
    else if (key === 'history' || key === 'historial' || key === 'السجل') screen = 'history'
    else if (key === 'updates' || key === 'actualizaciones' || key === 'التحديثات') screen = 'updates'
    else if (key === 'sources' || key === 'fuentes' || key === 'المصادر') screen = 'sources'
    else screen = 'shell'
  } else {
    const allText = runs.map(r => (typeof r?.text === 'string' ? r.text : '')).join(' ').replace(/\s+/g, ' ')
    if (names.has('Create library')) screen = 'setup'
    else if (names.has('Sign in')) screen = 'login'
    else if (names.has('Back to library') || names.has('Save work metadata') || names.has('Add physical copy')) screen = 'work'
    else if (names.has('Search catalog')) screen = 'catalog'
    else if (names.has('Run queued jobs') || names.has('Refresh jobs')) screen = 'jobs'
    else if (names.has('Create pairing code')) screen = 'devices'
    else if (names.has('Save options') || names.has('Enable IRC acquisition') || names.has('Disable IRC acquisition')) screen = 'options'
    else if (names.has('Upload file') || names.has('Request book')) screen = 'imports'
    else if (names.has('Resume reading') || names.has('Add a book')) screen = 'home'
    else if (allText.includes('Browse by format')) screen = 'explore'
    else if (allText.includes('Upload files, request a title')) screen = 'imports'
    else if (allText.includes('Pair your reader and keep reading in sync')) screen = 'devices'
    else if (allText.includes('Book requests and metadata providers')) screen = 'options'
    else if (allText.includes('Background jobs and library activity')) screen = 'jobs'
    else if (allText.includes('Reading progress, your copy and book details')) screen = 'work'
    else if (allText.includes('Every book on your shelves')) screen = 'catalog'
    else if (allText.includes('Your reading life at a glance')) screen = 'home'
    else if (allText.includes('Connecting to the Redspine server')) screen = 'boot'
  }
  // Scrolled views can clip their only screen-identifying controls/labels out of the
  // accessibility snapshot. Keep the last known screen instead of misclassifying the
  // frame as boot (which used to replay the whole-page enter animation on scroll).
  if (screen === 'unknown' && previousScreen && previousScreen !== 'unknown') {
    screen = previousScreen
  }
  const meta = SHELL_SCREEN_META[screen] || SHELL_SCREEN_META.unknown
  const label = meta.label || viewing
  const title = label ? `${label} · Redspine` : DEFAULT_DOCUMENT_TITLE
  return { screen, viewing, label, title, nav: meta.nav }
}

const COVER_FALLBACK_PALETTE = [
  ['#7a2233', '#4d1420'],
  ['#234a6b', '#142b40'],
  ['#2c5a48', '#173528'],
  ['#6b4a22', '#3f2b12'],
]

// CSP-safe inline SVG data URL used when a /covers/ thumbnail fails to load.
function coverFallbackUrl(slot) {
  const index = Math.abs(Number(slot) || 0) % COVER_FALLBACK_PALETTE.length
  const [from, to] = COVER_FALLBACK_PALETTE[index]
  const svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 240" preserveAspectRatio="xMidYMid slice">'
    + `<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${from}"/><stop offset="1" stop-color="${to}"/></linearGradient></defs>`
    + '<rect width="160" height="240" fill="url(#g)"/>'
    + '<rect x="14" y="14" width="132" height="212" rx="8" fill="none" stroke="#fff" stroke-opacity="0.16" stroke-width="1.5"/>'
    + '<path d="M45 92c12-6 23-6 35 0v58c-12-6-23-6-35 0z" fill="#fff" fill-opacity="0.82"/>'
    + '<path d="M115 92c-12-6-23-6-35 0v58c12-6 23-6 35 0z" fill="#fff" fill-opacity="0.66"/>'
    + '</svg>'
  return 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg)
}

function accessibleLabel(raw) {
  const text = typeof raw === 'string' ? raw : (raw == null ? '' : String(raw))
  const trimmed = text.replace(/^[^\p{L}\p{N}]+/u, '').trim()
  return trimmed || text.trim()
}

function setCoverState(img, state) {
  if (img.dataset.coverState === state) return
  img.dataset.coverState = state
  if (!img.classList) return
  img.classList.toggle('is-loading', state === 'loading')
  img.classList.toggle('is-loaded', state === 'loaded')
  img.classList.toggle('is-error', state === 'error')
}

// Host-side progressive polish for the static admin shell: responsive DOM navigation drawer,
// skip links, drag/drop file selection, connection state and screen-derived metadata.
// Every hook is optional; absent markup is skipped without throwing. It never touches #access
// controls' text/values and never installs styles (CSP style-src 'self' stays satisfied).
function initPagePolish({ surface, access, accessOverlay, getState }) {
  const doc = typeof document !== 'undefined' ? document : null
  const win = typeof window !== 'undefined' ? window : null
  const cleanups = []
  const listen = (target, type, fn, opts) => {
    if (!target || typeof target.addEventListener !== 'function') return
    target.addEventListener(type, fn, opts)
    cleanups.push(() => target.removeEventListener(type, fn, opts))
  }
  const focusNode = target => {
    if (!target || typeof target.focus !== 'function') return false
    const tag = target.tagName
    const nativelyFocusable = tag === 'A' || tag === 'BUTTON' || tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA'
    let temporaryTabIndex = false
    if (!nativelyFocusable && target.getAttribute?.('tabindex') == null) {
      target.setAttribute?.('tabindex', '-1')
      temporaryTabIndex = true
    }
    try {
      target.focus({ preventScroll: true })
    } catch {
      try { target.focus() } catch { return false }
    }
    if (temporaryTabIndex) {
      const remove = () => {
        target.removeAttribute?.('tabindex')
        target.removeEventListener?.('blur', remove)
      }
      target.addEventListener?.('blur', remove, { once: true })
    }
    return true
  }

  const skipToContent = () => {
    if (!surface) return false
    try { surface.scrollIntoView?.({ block: 'start', behavior: 'auto' }) } catch {}
    return focusNode(surface)
  }

  // Skip links (#surface / #main / .skip-link / [data-skip-link]) move focus to the wasm surface
  // container instead of only changing the hash.
  if (doc && win) {
    const skipSelector = 'a.skip-link, a[data-skip-link], a[href="#surface"], a[href="#main"]'
    listen(doc, 'click', e => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return
      const target = e.target
      const link = target && typeof target.closest === 'function' ? target.closest(skipSelector) : null
      if (!link) return
      let href = link.getAttribute('href') || ''
      if (link.hasAttribute('data-skip-link')) {
        const custom = (link.getAttribute('data-skip-link') || '').trim()
        if (custom.startsWith('#')) href = custom
      }
      if (!href.startsWith('#')) return
      const id = href.slice(1)
      if (!id) return
      const node = doc.getElementById(id)
      if (!node) return
      e.preventDefault()
      try { node.scrollIntoView?.({ block: 'start', behavior: 'auto' }) } catch {}
      focusNode(node === access || node === accessOverlay ? surface : node)
    })
  }

  // Optional DOM navigation links ([data-nav-screen] / [data-redspine-nav], value home/library/
  // catalog/imports/jobs/devices) mirror clicks onto Blood's accessible mirror buttons and sync
  // active state in applyShellState(). Links render normally if no matching mirror button exists.
  if (doc) {
    const navLinkSelector = '[data-nav-screen], [data-redspine-nav]'
    listen(doc, 'click', e => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return
      const target = e.target
      const link = target && typeof target.closest === 'function' ? target.closest(navLinkSelector) : null
      if (!link || link.disabled || link.getAttribute('aria-disabled') === 'true') return
      const value = link.getAttribute('data-nav-screen') ?? link.getAttribute('data-redspine-nav') ?? ''
      const label = navLabelForValue(value)
      if (!label) return
      let mirror = null
      for (const c of [access, accessOverlay]) {
        if (!c || mirror) continue
        for (const btn of c.querySelectorAll('button')) {
          if (btn.getAttribute('aria-label') === label && !btn.disabled) { mirror = btn; break }
        }
      }
      if (!mirror) return
      e.preventDefault()
      mirror.click()
      navApi.closeNav()
    }, true)
  }

  // Responsive navigation drawer: works with an optional DOM drawer + toggle pair while the
  // Blood view owns the canvas. Contract: toggle ([data-nav-toggle], #nav-toggle, #sidebar-toggle,
  // #menu-toggle, ...) with aria-expanded; drawer (#sidebar, #admin-sidebar, #nav-drawer,
  // [data-nav-drawer], or aria-controls target). CSS hooks: .is-open on the drawer, .nav-open on
  // <body>/<html>, .is-visible on #nav-scrim, .is-active on the toggle; drawer is inert when closed.
  let navOpen = false
  let lastScreen = getState?.()?.screen || ''
  let navMql = null
  const navApi = {
    openNav: () => false,
    closeNav: () => false,
    toggleNav: () => false,
    isNavOpen: () => false,
  }
  if (doc && win) {
    const toggleSelector = '[data-nav-toggle], #nav-toggle, #sidebar-toggle, #menu-toggle, #menu-btn, #admin-menu-toggle, #nav-button, .nav-toggle'
    const drawerSelector = '#sidebar, #admin-sidebar, #nav-drawer, #app-nav, [data-nav-drawer], [data-sidebar]'
    const toggleSet = new Set([...doc.querySelectorAll(toggleSelector)])
    const firstToggle = [...toggleSet][0] || null
    let drawer = null
    if (firstToggle) {
      const controls = firstToggle.getAttribute('aria-controls')
      if (controls) drawer = doc.getElementById(controls)
      if (!drawer) {
        const targetSel = (firstToggle.getAttribute('data-nav-target') || '').trim()
        if (targetSel) {
          try { drawer = doc.querySelector(targetSel) } catch {}
        }
      }
    }
    if (!drawer) drawer = doc.querySelector(drawerSelector)
    if (drawer && drawer.id) {
      for (const btn of doc.querySelectorAll('button[aria-controls], [role="button"][aria-controls]')) {
        if (btn.getAttribute('aria-controls') === drawer.id && !drawer.contains(btn)) toggleSet.add(btn)
      }
    }
    const toggles = [...toggleSet].filter(t => t && t !== drawer && !drawer?.contains(t))
    if (drawer && toggles.length > 0) {
      const body = doc.body
      const docEl = doc.documentElement
      const scrims = [...doc.querySelectorAll('#nav-scrim, [data-nav-scrim]')]
      const closeBtns = [...doc.querySelectorAll('[data-nav-close], #nav-close')]
      const addedControls = []
      if (drawer.id) {
        for (const t of toggles) {
          if (!t.hasAttribute('aria-controls')) {
            t.setAttribute('aria-controls', drawer.id)
            addedControls.push(t)
          }
        }
      }
      const bpRaw = (toggles[0].getAttribute('data-nav-breakpoint') || doc.body?.dataset?.navBreakpoint || '').trim()
      const bp = /^\d+$/.test(bpRaw) && Number(bpRaw) > 0 ? Number(bpRaw) : 900
      navMql = typeof win.matchMedia === 'function' ? win.matchMedia('(min-width: ' + bp + 'px)') : null
      const isWide = () => !!(navMql && navMql.matches)
      const focusables = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
      const emitNav = () => {
        try {
          if (typeof CustomEvent === 'function') doc.dispatchEvent(new CustomEvent('redspine:navchange', { detail: { open: navOpen } }))
        } catch {}
      }
      const syncNavAttrs = () => {
        const open = navOpen && !isWide()
        drawer.classList.toggle('is-open', open)
        try { drawer.inert = !open && !isWide() } catch {}
        for (const t of toggles) {
          const expanded = open ? 'true' : 'false'
          if (t.getAttribute('aria-expanded') !== expanded) t.setAttribute('aria-expanded', expanded)
          t.classList?.toggle('is-active', open)
        }
        body?.classList.toggle('nav-open', open)
        docEl?.classList.toggle('nav-open', open)
        for (const s of scrims) s.classList.toggle('is-visible', open)
      }
      const focusFirst = () => {
        const first = typeof drawer.querySelector === 'function' ? drawer.querySelector(focusables) : null
        if (first && typeof first.focus === 'function') {
          try { first.focus({ preventScroll: true }) } catch {}
        } else if (typeof drawer.focus === 'function') {
          try { drawer.focus({ preventScroll: true }) } catch {}
        }
      }
      const openNav = ({ focus = true } = {}) => {
        if (isWide() || navOpen) return false
        navOpen = true
        syncNavAttrs()
        if (focus) focusFirst()
        emitNav()
        return true
      }
      const closeNav = ({ restoreFocus = false } = {}) => {
        if (!navOpen) return false
        const active = doc.activeElement
        const focusWasInside = !!(active && drawer.contains(active))
        navOpen = false
        syncNavAttrs()
        if (restoreFocus && toggles[0] && typeof toggles[0].focus === 'function') {
          try { toggles[0].focus({ preventScroll: true }) } catch {}
        } else if (focusWasInside && active && typeof active.blur === 'function') {
          try { active.blur() } catch {}
        }
        emitNav()
        return true
      }
      const toggleNav = () => navOpen ? closeNav({ restoreFocus: true }) : openNav()
      navApi.openNav = () => openNav()
      navApi.closeNav = opts => closeNav(opts)
      navApi.toggleNav = () => toggleNav()
      navApi.isNavOpen = () => !!(navOpen && !isWide())
      for (const t of toggles) {
        listen(t, 'click', e => {
          e.preventDefault()
          toggleNav()
        })
      }
      for (const c of closeBtns) {
        listen(c, 'click', e => {
          e.preventDefault()
          closeNav({ restoreFocus: true })
        })
      }
      for (const s of scrims) {
        listen(s, 'click', e => {
          e.preventDefault()
          closeNav()
        })
      }
      listen(doc, 'pointerdown', e => {
        if (!navOpen) return
        const target = e.target
        if (!target) return
        if (drawer.contains(target)) return
        if (toggles.some(t => t === target || t.contains(target))) return
        closeNav()
      })
      listen(drawer, 'click', e => {
        if (!navOpen) return
        const target = e.target
        const action = target && typeof target.closest === 'function'
          ? target.closest('a[href], button, [role="button"], [role="link"]')
          : null
        if (!action || !drawer.contains(action) || closeBtns.includes(action)) return
        closeNav()
      })
      listen(win, 'keydown', e => {
        if (!navOpen || e.key !== 'Escape' || e.isComposing) return
        e.preventDefault()
        e.stopPropagation()
        closeNav({ restoreFocus: true })
      }, true)
      const onWide = () => {
        if (isWide() && navOpen) closeNav()
        syncNavAttrs()
      }
      if (navMql?.addEventListener) {
        navMql.addEventListener('change', onWide)
        cleanups.push(() => navMql.removeEventListener('change', onWide))
      } else if (navMql?.addListener) {
        navMql.addListener(onWide)
        cleanups.push(() => navMql.removeListener(onWide))
      }
      cleanups.push(() => {
        navOpen = false
        drawer.classList.remove('is-open')
        try { drawer.inert = false } catch {}
        for (const t of toggles) t.classList?.remove('is-active')
        for (const t of addedControls) t.removeAttribute?.('aria-controls')
        body?.classList.remove('nav-open')
        docEl?.classList.remove('nav-open')
        for (const s of scrims) s.classList.remove('is-visible')
      })
      syncNavAttrs()
    }
  }

  const notifyScreen = state => {
    if (!state) return
    const prev = lastScreen
    lastScreen = state.screen
    if (prev !== state.screen && navApi.isNavOpen()) navApi.closeNav()
  }

  // Connection state hook for offline styling (body.is-offline).
  if (doc && win && doc.body) {
    const updateOnline = () => {
      const offline = typeof navigator !== 'undefined' && navigator.onLine === false
      doc.body.classList.toggle('is-offline', offline)
    }
    updateOnline()
    listen(win, 'online', updateOnline)
    listen(win, 'offline', updateOnline)
  }

  // Drag/drop selection for the upload bar: assigns the dropped file to the matching file input
  // (image -> cover, anything else -> book) and dispatches change so the existing label hooks run.
  if (doc) {
    const bar = doc.getElementById('upload-bar')
    const bookInput = doc.getElementById('upload-file')
    const coverInput = doc.getElementById('cover-file')
    if (bar && (bookInput || coverInput)) {
      let dragDepth = 0
      const setDragging = on => {
        bar.classList.toggle('is-dragover', !!on)
        doc.body?.classList.toggle('is-dragover', !!on)
      }
      listen(doc, 'dragenter', e => {
        if (!e.dataTransfer) return
        dragDepth++
        e.preventDefault()
        setDragging(true)
      }, true)
      listen(doc, 'dragover', e => {
        if (!e.dataTransfer) return
        e.preventDefault()
        try { e.dataTransfer.dropEffect = 'copy' } catch {}
        setDragging(true)
      }, true)
      listen(doc, 'dragleave', () => {
        dragDepth = Math.max(0, dragDepth - 1)
        if (dragDepth === 0) setDragging(false)
      }, true)
      listen(doc, 'drop', e => {
        dragDepth = 0
        setDragging(false)
        const files = e.dataTransfer?.files
        if (!files || !files.length) return
        e.preventDefault()
        const file = files[0]
        const looksImage = !!((file.type && file.type.startsWith('image/')) || /\.(png|jpe?g|webp)$/i.test(file.name || ''))
        const input = looksImage && coverInput ? coverInput : (bookInput || coverInput)
        if (!input) return
        try {
          if (typeof DataTransfer !== 'function') return
          const dt = new DataTransfer()
          dt.items.add(file)
          input.files = dt.files
          input.dispatchEvent(new Event('change', { bubbles: true }))
        } catch {}
      }, true)
      listen(bar, 'dragenter', e => {
        if (!e.dataTransfer) return
        dragDepth++
        e.preventDefault()
        setDragging(true)
      })
      listen(bar, 'dragover', e => {
        if (!e.dataTransfer) return
        e.preventDefault()
        try { e.dataTransfer.dropEffect = 'copy' } catch {}
        setDragging(true)
      })
      listen(bar, 'dragleave', () => {
        dragDepth = Math.max(0, dragDepth - 1)
        if (dragDepth === 0) setDragging(false)
      })
      listen(bar, 'drop', e => {
        dragDepth = 0
        setDragging(false)
        const files = e.dataTransfer?.files
        if (!files || !files.length) return
        e.preventDefault()
        const file = files[0]
        const looksImage = !!((file.type && file.type.startsWith('image/')) || /\.(png|jpe?g|webp)$/i.test(file.name || ''))
        const input = looksImage && coverInput ? coverInput : (bookInput || coverInput)
        if (!input) return
        try {
          if (typeof DataTransfer !== 'function') return
          const dt = new DataTransfer()
          dt.items.add(file)
          input.files = dt.files
          input.dispatchEvent(new Event('change', { bubbles: true }))
        } catch {}
      })
    }
  }

  // Pointer cursor over every interactive canvas control (a11y mirror buttons/inputs and
  // on_click cards expose their bounds there). Text fields keep the native text caret.
  if (surface && typeof surface.querySelectorAll === 'function' && win && typeof win.requestAnimationFrame === 'function') {
    let cursorRaf = 0
    let lastX = 0
    let lastY = 0
    const applyCursor = () => {
      cursorRaf = 0
      const sr = surface.getBoundingClientRect()
      const px = lastX - sr.left
      const py = lastY - sr.top
      let cur = ''
      const inputs = surface.querySelectorAll('#access input, #access-overlay input')
      for (const n of inputs) {
        const r = n.getBoundingClientRect()
        if (r.width <= 0 || r.height <= 0) continue
        const x = r.left - sr.left, y = r.top - sr.top
        if (px >= x && py >= y && px <= x + r.width && py <= y + r.height) { cur = 'text'; break }
      }
      if (!cur) {
        const buttons = surface.querySelectorAll('#access button, #access-overlay button, #covers a, #covers button')
        for (const n of buttons) {
          const r = n.getBoundingClientRect()
          if (r.width <= 0 || r.height <= 0) continue
          const x = r.left - sr.left, y = r.top - sr.top
          if (px >= x && py >= y && px <= x + r.width && py <= y + r.height) { cur = 'pointer'; break }
        }
      }
      if (surface.style.cursor !== cur) surface.style.cursor = cur
      const canvases = surface.querySelectorAll('canvas')
      for (const c of canvases) if (c.style.cursor !== cur) c.style.cursor = cur
    }
    listen(surface, 'pointermove', e => {
      lastX = e.clientX
      lastY = e.clientY
      if (!cursorRaf) cursorRaf = win.requestAnimationFrame(applyCursor)
    }, { passive: true })
    listen(surface, 'pointerleave', () => {
      if (cursorRaf) { win.cancelAnimationFrame(cursorRaf); cursorRaf = 0 }
      surface.style.cursor = ''
    })
    cleanups.push(() => { if (cursorRaf) win.cancelAnimationFrame(cursorRaf) })
  }

  return {
    cleanup() {
      while (cleanups.length) {
        const fn = cleanups.pop()
        try { fn() } catch {}
      }
    },
    notifyScreen,
    skipToContent,
    openNav: () => navApi.openNav(),
    closeNav: opts => navApi.closeNav(opts),
    toggleNav: () => navApi.toggleNav(),
    isNavOpen: () => navApi.isNavOpen(),
  }
}

const encoder = new TextEncoder()

const ev = { resize: EV.resize, move: EV.move, down: EV.down, up: EV.up, scroll: EV.scroll, key: EV.key, cancel: EV.blur, access: EV.a11yAction }
const press = A11Y_ACT.press, focus = A11Y_ACT.focus
const el = id => document.getElementById(id)
const setText = (id, text) => { const n = el(id); if (n) n.textContent = text }
const posFinite = v => Number.isFinite(v) && v > 0 ? v : 0
const clampI32 = v => v > 0x7fffffff ? 0x7fffffff : v < -0x80000000 ? -0x80000000 : (Math.round(v) || 0)
const isInputElement = node => !!node && (typeof HTMLInputElement !== 'undefined' ? node instanceof HTMLInputElement : node.tagName === 'INPUT')
const isEditableTarget = node => isInputElement(node) || (!!node && (node.tagName === 'TEXTAREA' || !!node.isContentEditable))
const isTextTarget = node => isEditableTarget(node) || (!!node && node.tagName === 'SELECT')
const INTERACTIVE_SELECTOR = 'a,button,summary,details,input,textarea,select,[contenteditable]:not([contenteditable="false"]),[tabindex]:not([tabindex="-1"])'
const INTERACTIVE_TAGS = new Set(['A', 'BUTTON', 'SUMMARY', 'DETAILS', 'INPUT', 'TEXTAREA', 'SELECT'])
const isInteractiveOutside = node => {
  for (let cur = node; cur; cur = cur.parentNode) {
    if (typeof cur.closest === 'function') return !!cur.closest(INTERACTIVE_SELECTOR)
    if (INTERACTIVE_TAGS.has(cur.tagName) || cur.isContentEditable) return true
    const ce = cur.attrs?.contenteditable
    if (ce !== undefined && ce !== 'false') return true
    const ti = cur.attrs?.tabindex ?? (typeof cur.tabIndex === 'number' && cur.tabIndex >= 0 ? String(cur.tabIndex) : undefined)
    if (ti !== undefined && ti !== '' && ti !== '-1') return true
  }
  return false
}
const f32Scratch = new Float32Array(1)
const u32Scratch = new Uint32Array(f32Scratch.buffer)

// Dual 32-bit FNV-1a snapshot of the rendered frame's geometry, text, and metadata planes,
// evaluated only around synchronous `EV.scroll` steps when `captureScroll` is false so unconsumed
// wheel/page-key events fall through to the host page without changing the ABI v2 wire contract.
function frameDigest(frame) {
  let h1 = 0x811c9dc5
  let h2 = 0x01000193
  const mix = v => {
    const x = v >>> 0
    h1 = Math.imul(h1 ^ x, 0x01000193) >>> 0
    h2 = Math.imul(h2 ^ ((x >>> 16) | (x << 16)), 0x85ebca6b) >>> 0
  }
  const mixF32 = v => { f32Scratch[0] = v; mix(u32Scratch[0]) }
  const mixBytes = (view, count, stride) => {
    const n = (count || 0) * stride
    mix(n)
    if (!n || !view) return
    const len = Math.min(n, view.byteLength)
    const u8 = view instanceof Uint8Array ? view : new Uint8Array(view.buffer, view.byteOffset, len)
    let i = 0
    for (; i + 4 <= len; i += 4) {
      mix(u8[i] | (u8[i + 1] << 8) | (u8[i + 2] << 16) | (u8[i + 3] << 24))
    }
    for (; i < len; i++) mix(u8[i])
  }
  const mixStr = s => {
    if (!s) { mix(0); return }
    mix(s.length)
    for (let i = 0; i < s.length; i++) mix(s.charCodeAt(i))
  }
  mixBytes(frame.quads, frame.count, STRIDE.quad)
  mixBytes(frame.tris, frame.triCount, STRIDE.tri)
  mixBytes(frame.icons, frame.iconCount, STRIDE.icon)
  mixBytes(frame.glyphs, frame.glyphCount, STRIDE.glyph)
  mixBytes(frame.strokes, frame.strokeCount, STRIDE.stroke)
  mixBytes(frame.images, frame.imageCount, STRIDE.image)
  mixBytes(frame.clips, frame.clipCount, STRIDE.clip)
  mixBytes(frame.text, frame.textBytes, 1)
  mixBytes(frame.names, frame.nameBytes, 1)
  mixBytes(frame.runBytes, frame.runBytes ? frame.runBytes.byteLength : 0, 1)
  const runs = frame.runs
  mix(runs ? runs.length : 0)
  if (runs) {
    for (let i = 0; i < runs.length; i++) {
      const r = runs[i]
      mixF32(r.x); mixF32(r.y); mixF32(r.w); mixF32(r.h)
      if (r.bounds) { mix(1); mixF32(r.bounds[0]); mixF32(r.bounds[1]); mixF32(r.bounds[2]); mixF32(r.bounds[3]) } else mix(0)
      if (r.radii) { mix(1); mixF32(r.radii[0]); mixF32(r.radii[1]); mixF32(r.radii[2]); mixF32(r.radii[3]) } else mix(0)
      mixF32(r.size); mix(r.face); mix(r.align); mix(r.overlay ? 1 : 0)
      mixStr(r.ink); mixStr(r.text)
    }
  }
  const ctrls = frame.controls
  mix(ctrls ? ctrls.length : 0)
  if (ctrls) {
    for (let i = 0; i < ctrls.length; i++) {
      const c = ctrls[i]
      mix(Number(c.id & 0xffffffffn)); mix(Number((c.id >> 32n) & 0xffffffffn))
      mix(c.role); mix(c.flags); mix(c.posInSet || 0); mix(c.setSize || 0)
      mixF32(c.rect[0]); mixF32(c.rect[1]); mixF32(c.rect[2]); mixF32(c.rect[3])
      mixStr(c.name); mixStr(c.value)
    }
  }
  mix(frame.modal ? 1 : 0)
  const surfs = frame.surfaces
  mix(surfs ? surfs.length : 0)
  if (surfs) {
    for (let i = 0; i < surfs.length; i++) {
      const s = surfs[i]
      mix(s.slotId); mix((s.visible ? 1 : 0) | (s.overlay ? 2 : 0))
      mixF32(s.rect[0]); mixF32(s.rect[1]); mixF32(s.rect[2]); mixF32(s.rect[3])
      mixF32(s.clip[0]); mixF32(s.clip[1]); mixF32(s.clip[2]); mixF32(s.clip[3])
      if (s.radii) { mix(1); mixF32(s.radii[0]); mixF32(s.radii[1]); mixF32(s.radii[2]); mixF32(s.radii[3]) } else mix(0)
    }
  }
  mix(frame.wakeup?.kind === 'now' ? 2 : frame.wakeup?.kind === 'at' ? 1 : 0)
  return `${h1}:${h2}`
}
const isNavKey = key => typeof key === 'string' && (
  key === 'Tab' || key === 'Enter' || key === ' ' ||
  key.startsWith('Arrow') || key === 'Home' || key === 'End' || key === 'PageUp' || key === 'PageDown'
)
const keyCode = key => key === 'Enter' ? 13
  : key === 'Escape' ? 27
  : key === 'Backspace' ? 127
  : key === 'Delete' ? 63272
  : typeof key === 'string' && key.length === 1 ? key.codePointAt(0)
  : 0

// The DOM is a keyboard and accessibility surface split between base (`#access`) and overlay
// (`#access-overlay`) containers. Pointer hits are resolved inside Window.input, even when
// controls cross in the middle of a spring.
export function semantics(access, accessOverlay, send, commit, getPointerMode = null) {
  const containers = accessOverlay ? [access, accessOverlay] : [access]
  const nodes = new Map()
  const pendingMoves = new Map()
  const pendingBlurDrops = new Map()
  const parked = new Set()
  let syncing = false, destroyed = false, lastFocus = 0n, syncedFocus = 0n, blurring = null
  let lastSyncOwned = false, hadExternalBlur = false
  let modalOpen = false, modalReturnId = 0n, modalReturnEl = null
  let prevAccessInert = false, prevAccessAriaHidden = null
  let prevOverlayRole = null, prevOverlayAriaModal = null, prevOverlayTabIndex = null, prevOverlayAriaLabel = null
  const restoreModalAttrs = () => {
    if (!modalOpen || !accessOverlay) return
    modalOpen = false
    access.inert = !!prevAccessInert
    if (prevAccessAriaHidden === null) access.removeAttribute?.('aria-hidden')
    else access.setAttribute?.('aria-hidden', prevAccessAriaHidden)
    if (prevOverlayRole === null) accessOverlay.removeAttribute?.('role')
    else accessOverlay.setAttribute?.('role', prevOverlayRole)
    if (prevOverlayAriaModal === null) accessOverlay.removeAttribute?.('aria-modal')
    else accessOverlay.setAttribute?.('aria-modal', prevOverlayAriaModal)
    if (prevOverlayTabIndex === null) accessOverlay.removeAttribute?.('tabindex')
    else accessOverlay.setAttribute?.('tabindex', prevOverlayTabIndex)
    if (prevOverlayAriaLabel === null) accessOverlay.removeAttribute?.('aria-label')
    else accessOverlay.setAttribute?.('aria-label', prevOverlayAriaLabel)
  }
  const action = (kind, id) => send(ev.access, kind, Number(id & 0xffffffffn), Number(id >> 32n))
  const inAccess = target => !!target && containers.some(c => c.contains(target))
  const setClass = (name, on) => { for (const c of containers) c.classList.toggle(name, on) }
  const parkNode = b => {
    b.dataset.offscreen = '1'
    b.style.position = 'fixed'
    b.style.left = '-9999px'
    b.style.top = '-9999px'
    b.style.width = '1px'
    b.style.height = '1px'
    b.style.opacity = '0'
    b.style.pointerEvents = 'none'
    b.style.overflow = 'hidden'
    b.style.transform = ''
  }
  const unparkNode = b => {
    delete b.dataset.offscreen
    b.style.position = ''
    b.style.left = ''
    b.style.top = ''
    b.style.width = ''
    b.style.height = ''
    b.style.opacity = ''
    b.style.pointerEvents = ''
    b.style.overflow = ''
  }
  const clearBlurDrop = b => {
    const entry = pendingBlurDrops.get(b)
    if (!entry) return undefined
    pendingBlurDrops.delete(b)
    if (entry.timer !== null && typeof clearTimeout === 'function') clearTimeout(entry.timer)
    return entry.id
  }
  const dropNode = (id, b) => {
    parked.delete(id)
    pendingMoves.delete(id)
    clearBlurDrop(b)
    if (nodes.get(id) === b) nodes.delete(id)
    b.remove()
  }
  const scheduleBlurDrop = (id, b) => {
    if (!inAccess(b)) {
      const shouldClear = !syncing && lastFocus === id && !inAccess(document.activeElement)
      dropNode(id, b)
      if (shouldClear) action(focus, 0n)
      return
    }
    clearBlurDrop(b)
    // Keep `b` attached until `focusout` bubbles to `#access` / `#access-overlay` so an
    // external blur emits `action(focus, 0n)` before detaching; sweep on a macrotask (not a
    // microtask, which browsers run between `blur` and `focusout` while `activeElement` is
    // `body`) if a synthetic `blur` fires without a matching `focusout`.
    const entry = { id, timer: null }
    pendingBlurDrops.set(b, entry)
    if (typeof setTimeout === 'function') {
      entry.timer = setTimeout(() => {
        entry.timer = null
        if (destroyed || pendingBlurDrops.get(b) !== entry) return
        pendingBlurDrops.delete(b)
        if (!syncing && parked.has(id) && nodes.get(id) === b && !b.isComposing?.() && document.activeElement !== b) {
          const shouldClear = lastFocus === id && !inAccess(document.activeElement)
          dropNode(id, b)
          if (shouldClear) action(focus, 0n)
        }
      }, 0)
    }
  }
  const dropParked = (id, b) => {
    if (blurring === b) {
      scheduleBlurDrop(id, b)
      return
    }
    const shouldClear = !syncing && lastFocus === id && !inAccess(document.activeElement)
    dropNode(id, b)
    if (shouldClear) action(focus, 0n)
  }

  function insertPreservingFocus(b, host, ref) {
    const wasFocused = document.activeElement === b
    let saved = null, savedScroll = null
    if (wasFocused) {
      if (typeof b.setSelectionRange === 'function' && b.selectionStart != null && b.selectionEnd != null) {
        saved = { start: b.selectionStart, end: b.selectionEnd, dir: b.selectionDirection }
      }
      if (typeof b.scrollLeft === 'number') savedScroll = b.scrollLeft
    }
    b.setReparenting?.(true)
    try {
      host.insertBefore(b, ref)
      if (wasFocused) {
        b.focus({ preventScroll: true })
        if (saved) b.setSelectionRange(saved.start, saved.end, saved.dir)
        if (savedScroll !== null) b.scrollLeft = savedScroll
      }
    } finally {
      b.setReparenting?.(false)
    }
  }

  function flushPendingMove(id, b) {
    const pending = pendingMoves.get(id)
    if (!pending || destroyed || nodes.get(id) !== b || b.isComposing?.()) return
    pendingMoves.delete(id)
    const { host, idx } = pending
    const ref = host.children[idx] ?? null
    if (b.parentNode === host && (ref === b || b.nextSibling === ref)) return
    const prevSyncing = syncing
    syncing = true
    try {
      insertPreservingFocus(b, host, ref === b ? b.nextSibling : ref)
    } finally {
      syncing = prevSyncing
    }
  }

  function create(id, input) {
    const b = document.createElement(input ? 'input' : 'button')
    if (input) {
      b.syncEditor = bindEditor(
        b,
        id,
        (cid, op, anchor, caret, text, basis) => {
          if (destroyed || nodes.get(id) !== b) return
          return commit(cid, op, anchor, caret, text, basis)
        },
        () => {
          if (destroyed || nodes.get(id) !== b) return
          if (parked.has(id) && !b.isComposing?.() && (document.activeElement !== b || lastFocus !== id)) {
            dropParked(id, b)
            return
          }
          flushPendingMove(id, b)
        },
      )
      const prevBlur = b.onblur
      b.onblur = e => {
        const prevBlurring = blurring
        blurring = b
        try {
          prevBlur?.(e)
        } finally {
          blurring = prevBlurring
        }
        if (!syncing && parked.has(id) && nodes.get(id) === b && !b.isComposing?.() && !pendingBlurDrops.has(b)) {
          scheduleBlurDrop(id, b)
        }
      }
    } else b.type = 'button'
    b.dataset.id = id.toString(16).padStart(16, '0')
    b.onfocus = () => {
      if (syncing) return
      hadExternalBlur = false
      clearBlurDrop(b)
      for (const pid of [...parked]) {
        if (pid === id) continue
        const pb = nodes.get(pid)
        if (pb && !pb.isComposing?.()) dropNode(pid, pb)
      }
      setClass('pointer-focus', !!(getPointerMode && getPointerMode()))
      action(focus, id)
      if (input && !b.readOnly) {
        const end = encoder.encode(b.value).length
        commit(id, EDIT_OP.select, end, end, '', b.syncEditor.rev())
      }
    }
    if (!input) b.onclick = () => action(press, id)
    nodes.set(id, b)
    return b
  }

  const onFocusOut = e => {
    const target = e.target
    const dropId = target ? clearBlurDrop(target) : undefined
    if (!syncing && !inAccess(e.relatedTarget) && e.relatedTarget !== access.parentNode) {
      hadExternalBlur = true
    }
    const emitClear = !syncing && !inAccess(e.relatedTarget) && (dropId === undefined || lastFocus === dropId)
    if (dropId !== undefined && !syncing && parked.has(dropId) && !target.isComposing?.() && nodes.get(dropId) === target) {
      dropNode(dropId, target)
    }
    if (emitClear) action(focus, 0n)
  }
  const onKeyDown = e => {
    if (e.defaultPrevented || e.metaKey || e.altKey || e.ctrlKey || e.isComposing) return
    const wasPointer = !!(getPointerMode && getPointerMode())
    if (isTextTarget(e.target)) {
      if (e.target.isComposing?.()) return
      if (e.key === 'Escape' && isEditableTarget(e.target) && inAccess(e.target)) {
        e.preventDefault()
        setClass('pointer-focus', false)
        if (!e.repeat) send(ev.key, e.shiftKey ? 2 : 0, 27)
        else if (wasPointer) send(ev.key, 0, 0)
        return
      }
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault()
        if (!e.repeat) {
          let submit = null
          for (const host of [access, accessOverlay]) {
            if (!host) continue
            for (const btn of host.querySelectorAll('button')) {
              const label = btn.getAttribute('aria-label')
              if (label === 'Sign in' || label === 'Create library') { submit = btn; break }
            }
            if (submit) break
          }
          if (submit) submit.click()
          else send(ev.key, 0, 13)
        }
        return
      }
      if (e.key === 'Tab') {
        setClass('pointer-focus', false)
        if (wasPointer) send(ev.key, 0, 0)
      }
      return
    }
    const code = keyCode(e.key)
    if (code || isNavKey(e.key)) setClass('pointer-focus', false)
    if (!code) {
      // Emit zero-key sentinel when switching from pointer to keyboard so Blood clears
      // pointer modality without preventing native Tab/Shift+Tab or arrow navigation.
      if (wasPointer && isNavKey(e.key)) send(ev.key, 0, 0)
      return
    }
    e.preventDefault()
    if (!e.repeat) send(ev.key, e.shiftKey ? 2 : 0, code)
    else if (wasPointer) send(ev.key, 0, 0)
  }
  for (const c of containers) {
    c.addEventListener('focusout', onFocusOut)
    c.onkeydown = onKeyDown
  }

  const sync = (frame, pointerDown) => {
    const prevSyncing = syncing
    syncing = true
    let clearedParkedFocus = false
    let restoredFocusId = 0n
    const active = document.activeElement
    const prevFocus = lastFocus
    const nextFocus = frame.focus ?? 0n
    const surfaceEl = access.parentNode
    const isSurfaceOwned = node => !!node && (inAccess(node) || (surfaceEl != null && node === surfaceEl))
    const activeWasOwned = isSurfaceOwned(active)
    const activeWasInBase = !!(active && access.contains(active))
    const activeWasInAccess = inAccess(active)
    const activeComposing = !!(activeWasInAccess && active.isComposing?.())
    // Capture the active control's ID before control reconciliation drops occluded/removed nodes.
    let activeId = 0n
    if (activeWasInAccess) {
      for (const [id, b] of nodes) {
        if (b === active) { activeId = id; break }
      }
    }
    if (activeWasOwned) hadExternalBlur = false
    try {
      lastFocus = nextFocus
      const pointerFocus = !!(pointerDown || frame.pointerFocus || (getPointerMode && getPointerMode()))
      setClass('blood-focus', !!frame.ring && !pointerFocus)
      if (pointerFocus) setClass('pointer-focus', true)
      else if (getPointerMode || frame.pointerFocus === false || frame.ring || !frame.focus) setClass('pointer-focus', false)
      const live = new Set()
      let baseIx = 0, ovIx = 0
      for (const c of frame.controls) {
        live.add(c.id)
        const isOverlay = !!(c.flags & CTRL_OVERLAY)
        const host = (isOverlay && accessOverlay) ? accessOverlay : access
        const idx = host === accessOverlay ? ovIx++ : baseIx++
        const input = c.role === ROLE.textField
        let b = nodes.get(c.id)
        if (b && input !== isInputElement(b)) { dropNode(c.id, b); b = null }
        b ??= create(c.id, input)
        if (parked.delete(c.id)) {
          clearBlurDrop(b)
          unparkNode(b)
        }
        const [x, y, w, h] = c.rect
        if (b._rpX !== x || b._rpY !== y) {
          b._rpX = x; b._rpY = y
          b.style.transform = `translate3d(${x}px,${y}px,0)`
        }
        if (b._rpW !== w) { b._rpW = w; b.style.width = `${w}px` }
        if (b._rpH !== h) { b._rpH = h; b.style.height = `${h}px` }
        const disabled = !!(c.flags & A11Y_FLAG.disabled)
        if (b.disabled !== disabled) b.disabled = disabled
        const readOnly = !!(c.flags & A11Y_FLAG.readOnly)
        if (input) {
          if (b.readOnly !== readOnly) b.readOnly = readOnly
        }
        if (b._rpRawName !== c.name) {
          b._rpRawName = c.name
          const label = accessibleLabel(c.name)
          if (b.ariaLabel !== label) b.ariaLabel = label
          if (input) {
            const placeholder = label === 'Search catalog' ? 'Search title, author, or ISBN…'
              : label === 'Search settings' ? 'Search settings…'
              : label === 'Search reading history' ? 'Search reading history…'
              : label === 'Search chapters' ? 'Search chapters…'
              : label === 'Search AniList by title' ? 'Search AniList by title…'
              : ''
            if (placeholder) {
              if (b.placeholder !== placeholder) b.placeholder = placeholder
            } else if (b.hasAttribute?.('placeholder')) {
              b.removeAttribute?.('placeholder')
            }
          }
        }
        if (input) {
          b.syncEditor(c, frame)
        }
        const isPlainButton = !input && c.role !== ROLE.switch
        const wantPressed = isPlainButton && (c.flags & A11Y_FLAG.selectable) ? String(!!(c.flags & A11Y_FLAG.selected)) : ''
        if (b._rpPressed !== wantPressed) {
          b._rpPressed = wantPressed
          if (wantPressed) b.ariaPressed = wantPressed
          else b.removeAttribute('aria-pressed')
        }
        const wantExpanded = isPlainButton && (c.flags & A11Y_FLAG.expanded) ? 'true' : ''
        if (b._rpExpanded !== wantExpanded) {
          b._rpExpanded = wantExpanded
          if (wantExpanded) b.setAttribute('aria-expanded', 'true')
          else b.removeAttribute('aria-expanded')
        }
        const isMixedSwitch = c.role === ROLE.switch && c.value === 'mixed'
        if (c.role === ROLE.switch) {
          const wantRole = isMixedSwitch ? 'checkbox' : 'switch'
          const checked = isMixedSwitch ? 'mixed' : String(!!(c.flags & A11Y_FLAG.checked))
          if (b.role !== wantRole) b.role = wantRole
          if (b.ariaChecked !== checked) b.ariaChecked = checked
        } else if (b.role) {
          b.removeAttribute('role')
          b.removeAttribute('aria-checked')
        }
        const desc = !input && c.value && c.value !== c.name && !isMixedSwitch ? c.value : ''
        if (b._rpDesc !== desc) {
          b._rpDesc = desc
          if (desc) b.setAttribute('aria-description', desc)
          else b.removeAttribute('aria-description')
        }
        const ref = host.children[idx] ?? null
        if (b.parentNode === host && (ref === b || b.nextSibling === ref)) {
          pendingMoves.delete(c.id)
        } else if (b.parentNode && typeof host.moveBefore === 'function' && b.isConnected && host.isConnected && (!b.getRootNode || !host.getRootNode || b.getRootNode() === host.getRootNode())) {
          pendingMoves.delete(c.id)
          b.setReparenting?.(true)
          try {
            host.moveBefore(b, ref === b ? b.nextSibling : ref)
          } finally {
            b.setReparenting?.(false)
          }
        } else if (b.parentNode && b.isComposing?.()) {
          pendingMoves.set(c.id, { host, idx })
        } else {
          pendingMoves.delete(c.id)
          insertPreservingFocus(b, host, ref === b ? b.nextSibling : ref)
        }
      }
      for (const [id, b] of nodes) {
        if (live.has(id)) continue
        if (isInputElement(b) && frame.focus === id && frame.focusValue === null) {
          if (!b.readOnly) b.readOnly = true
          b.cancelComposition?.(false)
        }
        const composing = !!b.isComposing?.()
        if (isEditableTarget(b) && (composing || (document.activeElement === b && frame.focus === id))) {
          pendingMoves.delete(id)
          if (!parked.has(id)) {
            parked.add(id)
            parkNode(b)
          }
          if (frame.focus === id && frame.focusValue !== undefined && frame.focusValue !== null) {
            if (b.readOnly) b.readOnly = false
            b.syncEditor({ value: frame.focusValue }, frame)
          }
          continue
        }
        if (parked.has(id) && !composing && frame.focus === id && !inAccess(document.activeElement)) {
          clearedParkedFocus = true
        }
        dropNode(id, b)
      }
      const activeStillComposing = !!(activeWasInAccess && active.isComposing?.())
      const wantModal = !!(frame.modal && accessOverlay)
      let modalJustOpened = false
      let modalRestoreTarget = null
      let modalRestoreId = 0n
      if (wantModal && !modalOpen) {
        modalOpen = true
        modalJustOpened = true
        prevAccessInert = !!access.inert
        prevAccessAriaHidden = access.getAttribute?.('aria-hidden') ?? null
        prevOverlayRole = accessOverlay.getAttribute?.('role') ?? null
        prevOverlayAriaModal = accessOverlay.getAttribute?.('aria-modal') ?? null
        prevOverlayTabIndex = accessOverlay.getAttribute?.('tabindex') ?? null
        prevOverlayAriaLabel = accessOverlay.getAttribute?.('aria-label') ?? null
        modalReturnId = 0n
        modalReturnEl = null
        if (active && (activeWasInBase || (surfaceEl != null && active === surfaceEl))) {
          modalReturnEl = active
          modalReturnId = activeId
        } else if (activeWasInAccess) {
          modalReturnEl = surfaceEl ?? null
        }
        access.inert = true
        access.setAttribute?.('aria-hidden', 'true')
        accessOverlay.setAttribute?.('role', 'dialog')
        accessOverlay.setAttribute?.('aria-modal', 'true')
        if (prevOverlayAriaLabel === null && accessOverlay.getAttribute?.('aria-labelledby') == null) {
          accessOverlay.setAttribute?.('aria-label', 'Dialog')
        }
      } else if (!wantModal && modalOpen) {
        restoreModalAttrs()
        const savedId = modalReturnId
        const savedEl = modalReturnEl
        modalReturnId = 0n
        modalReturnEl = null
        const body = typeof document !== 'undefined' ? document.body : null
        const docEl = typeof document !== 'undefined' ? document.documentElement : null
        const canRestore = !activeStillComposing && (
          activeWasOwned || (lastSyncOwned && !hadExternalBlur && (active == null || active === body || active === docEl))
        )
        if (canRestore && (nextFocus === 0n || nextFocus === savedId)) {
          const byId = savedId !== 0n && !parked.has(savedId) ? nodes.get(savedId) ?? null : null
          let cand = savedId !== 0n ? byId : savedEl
          if (!cand || cand.dataset?.offscreen === '1' || cand.disabled || cand.isConnected === false || !isSurfaceOwned(cand)) {
            cand = surfaceEl ?? null
          }
          if (cand && typeof cand.focus === 'function') {
            modalRestoreTarget = cand
            if (byId && cand === byId) modalRestoreId = savedId
          }
        }
      }

      const focusMoved = nextFocus !== prevFocus
      if (focusMoved) syncedFocus = 0n
      const target = nextFocus !== 0n && !parked.has(nextFocus) ? nodes.get(nextFocus) ?? null : null
      const targetUsable = !!(target && !target.disabled && (!modalOpen || !access.contains(target)))
      const effectiveComposing = activeStillComposing && !(modalOpen && activeWasInBase)
      const focusDom = el => {
        if (!el || typeof el.focus !== 'function') return
        el.setReparenting?.(true)
        try {
          el.focus({ preventScroll: true })
        } finally {
          el.setReparenting?.(false)
        }
      }
      const focusOverlayFallback = () => {
        if (!accessOverlay) return
        const firstOv = [...(accessOverlay.children ?? [])].find(ch => !ch.disabled && !ch.dataset?.offscreen && typeof ch.focus === 'function')
        if (firstOv) {
          if (document.activeElement !== firstOv) focusDom(firstOv)
          for (const [id, b] of nodes) {
            if (b === firstOv) { syncedFocus = id; if (nextFocus !== id) restoredFocusId = id; break }
          }
        } else if (typeof accessOverlay.focus === 'function') {
          if (prevOverlayTabIndex === null) accessOverlay.setAttribute?.('tabindex', '-1')
          if (document.activeElement !== accessOverlay) focusDom(accessOverlay)
        } else if (surfaceEl && document.activeElement !== surfaceEl) {
          focusDom(surfaceEl)
        }
      }
      if (pointerDown) {
        if (targetUsable) {
          target.focus({ preventScroll: true })
          syncedFocus = nextFocus
        } else if (modalJustOpened && activeWasInBase) {
          focusOverlayFallback()
        }
      } else if (!effectiveComposing) {
        if (targetUsable && syncedFocus !== nextFocus && activeWasOwned) {
          if (document.activeElement !== target) focusDom(target)
          syncedFocus = nextFocus
        } else if (targetUsable && document.activeElement === target) {
          syncedFocus = nextFocus
        } else if (modalJustOpened && activeWasOwned && (!accessOverlay.contains(active) || active.isConnected === false)) {
          focusOverlayFallback()
        } else if (modalRestoreTarget && document.activeElement !== modalRestoreTarget) {
          focusDom(modalRestoreTarget)
          if (modalRestoreId !== 0n) {
            syncedFocus = modalRestoreId
            if (nextFocus === 0n) restoredFocusId = modalRestoreId
          }
        } else if (focusMoved && nextFocus === 0n && activeWasInAccess) {
          if (modalOpen) focusOverlayFallback()
          else if (surfaceEl && typeof surfaceEl.focus === 'function') focusDom(surfaceEl)
          else active.blur?.()
        } else if (modalOpen && activeWasOwned && (!accessOverlay.contains(document.activeElement) || document.activeElement?.isConnected === false)) {
          focusOverlayFallback()
        }
      }
      lastSyncOwned = isSurfaceOwned(document.activeElement)
    } finally {
      syncing = prevSyncing
    }
    if (clearedParkedFocus && !destroyed && !syncing) action(focus, 0n)
    else if (restoredFocusId !== 0n && !destroyed && !syncing) action(focus, restoredFocusId)
  }
  sync.destroy = () => {
    destroyed = true
    restoreModalAttrs()
    lastSyncOwned = false
    hadExternalBlur = false
    modalReturnId = 0n
    modalReturnEl = null
    for (const c of containers) {
      c.removeEventListener('focusout', onFocusOut)
      c.onkeydown = null
    }
    for (const b of [...pendingBlurDrops.keys()]) clearBlurDrop(b)
    for (const id of [...parked]) nodes.get(id)?.remove()
    parked.clear()
    pendingMoves.clear()
    nodes.clear()
  }
  return sync
}

export async function start(opts = {}) {
  const surface = el('surface'), access = el('access'), back = el('back'), labelsEl = el('labels')
  const missing = [
    ['#surface', surface],
    ['#access', access],
    ['#back', back],
    ['#labels', labelsEl],
  ].filter(([, node]) => !node).map(([id]) => id)
  if (missing.length) {
    throw Error(`Missing required surface element: ${missing.join(', ')}`)
  }
  const captureScroll = opts?.captureScroll !== undefined
    ? !!opts.captureScroll : surface.dataset.captureScroll === 'true'
  const fixedHeight = surface.dataset.height && surface.dataset.height !== 'auto'
    ? posFinite(Number(surface.dataset.height)) : 0
  if (fixedHeight > 0) surface.style.height = `${fixedHeight}px`
  const ink = labelsEl.getContext('2d')
  const { overlayBack, overlayLabels, accessOverlay, createdIds: createdOverlayIds } = ensureOverlayCanvases(surface, access)
  let coverLayer = document.getElementById('covers')
  if (!coverLayer) {
    coverLayer = document.createElement('div')
    coverLayer.id = 'covers'
    coverLayer.setAttribute('aria-hidden', 'true')
    surface.insertBefore(coverLayer, access)
    createdOverlayIds.push('covers')
  }
  const coverImgs = new Map()
  let coverMap = new Map()
  let coverMapRaw = null
  const overlayInk = overlayLabels.getContext('2d')
  let releaseHostStyle = () => {}
  let createdLiveIds = []
  let announcer = createAnnouncer(null, null)
  const removeCreatedOverlays = () => {
    announcer.destroy()
    for (const id of createdOverlayIds) el(id)?.remove()
    for (const id of createdLiveIds) el(id)?.remove()
    releaseHostStyle()
  }
  try {
    releaseHostStyle = ensureHostStyle()
    const live = ensureLiveRegions(surface)
    createdLiveIds = live.createdIds
    announcer = createAnnouncer(live.polite, live.assertive)
  } catch (err) {
    removeCreatedOverlays()
    throw err
  }

  let startupLoss = null
  let runtimeReady = false
  const onDeviceLost = err => {
    if (!runtimeReady) {
      startupLoss ??= err
      return
    }
    failRuntime(err, true)
  }
  const [wasmRes, renRes] = await Promise.allSettled([
    load('/admin/surface.wasm').then(r => r.arrayBuffer()),
    renderer(back, onDeviceLost, overlayBack),
  ])
  let destroyRenderer = renRes.status === 'fulfilled' ? renRes.value[2] : () => {}
  if (wasmRes.status === 'rejected') { destroyRenderer(); removeCreatedOverlays(); throw wasmRes.reason }
  if (renRes.status === 'rejected') { removeCreatedOverlays(); throw renRes.reason }
  if (startupLoss) { destroyRenderer(); removeCreatedOverlays(); throw startupLoss }
  const bytes = wasmRes.value
  const [kind, draw] = renRes.value
  let width = 0, height = fixedHeight || posFinite(surface.clientHeight) || 134
  let scale = 1, serial = 0, sendSeq = 0, raf = 0, timer = 0, pointer = null, pointerCaptured = false
  let touchScroll = false, touchDragging = false, touchStartX = 0, touchStartY = 0, touchLastX = 0, touchLastY = 0
  let touchPendingX = 0, touchPendingY = 0, touchPendingPt = null, touchRaf = 0
  let touchVelX = 0, touchVelY = 0, touchLastMoveAt = 0
  let momentumRaf = 0, momentumVx = 0, momentumVy = 0, momentumLastAt = 0
  let momentumActive = false, fastSettleRaf = 0
  let wheelScrolling = false, wheelSettleTimer = 0
  let detachWindowPointer = null, observer = null, sync = null, tornDown = false
  let lastInputWasPointer = false, lastFrame = null, lastStepNow = 0
  let pagePolish = null
  let lastShellKey = ''
  let lastAnnouncedScreen = null
  let historyReady = false
  let suppressHistoryPush = false
  const shellState = { screen: 'unknown', viewing: '', label: '', title: 'Redspine · Your library', nav: '' }
  let showShapes = el('back-toggle')?.checked !== false, showLabels = el('labels-toggle')?.checked !== false, lastInterleaved = false
  function applyShapesVis() {
    const vis = showShapes ? 'visible' : 'hidden'
    const backEl = el('back')
    if (backEl) backEl.style.visibility = vis
    const ov = el('overlay')
    if (ov) ov.style.visibility = vis
    access.classList.toggle('no-shapes', !showShapes)
    accessOverlay.classList.toggle('no-shapes', !showShapes)
  }
  function applyLabelsVis() {
    const vis = showLabels ? 'visible' : 'hidden'
    const lbl = el('labels')
    if (lbl) lbl.style.visibility = vis
    const ovl = el('overlay-labels')
    if (ovl) ovl.style.visibility = vis
  }
  const cleanups = []
  const listen = (target, type, fn, opts) => {
    if (!target) return
    target.addEventListener(type, fn, opts)
    cleanups.push(() => target.removeEventListener(type, fn, opts))
  }
  let ui
  try {
    ui = await openWindow(bytes, posFinite(surface.clientWidth), height, matchMedia('(prefers-reduced-motion: reduce)').matches)
  } catch (err) {
    destroyRenderer()
    removeCreatedOverlays()
    throw err
  }
  if (startupLoss) {
    destroyRenderer()
    removeCreatedOverlays()
    try { ui?.close() } catch {}
    throw startupLoss
  }
  runtimeReady = true

  function clearSchedule() {
    if (raf) { cancelAnimationFrame(raf); raf = 0 }
    if (timer) { clearTimeout(timer); timer = 0 }
  }

  let lastScreenText = ''
  function mirrorScreenText(frame) {
    const node = el('screen-text')
    if (!node) return
    const runs = Array.isArray(frame?.runs) ? frame.runs.filter(r => r && typeof r.text === 'string' && r.text.length > 0 && r.w > 0) : []
    runs.sort((a, b) => (a.y - b.y) || (a.x - b.x))
    const nextText = runs.map(r => r.text).join(' | ')
    if (nextText !== lastScreenText) {
      lastScreenText = nextText
      node.textContent = nextText
    }
  }

  function refreshCoverMap() {
    if (!ui || typeof ui.covers !== 'function') return
    let raw = ''
    try { raw = ui.covers() || '' } catch { raw = '' }
    if (raw === coverMapRaw) return
    coverMapRaw = raw
    const next = new Map()
    for (const part of raw.split(';')) {
      const bar = part.indexOf('|')
      if (bar <= 0) continue
      const slot = Number(part.slice(0, bar))
      const url = part.slice(bar + 1)
      if (!Number.isInteger(slot) || slot <= 0) continue
      if (url.startsWith('/') && !url.startsWith('//')) {
        next.set(slot, url)
      } else {
        try {
          const parsed = new URL(url)
          if (parsed.protocol === 'https:') next.set(slot, parsed.href)
        } catch {}
      }
    }
    coverMap = next
  }

  function syncCovers(frame) {
    if (!coverLayer) return
    const live = new Set()
    const slotSeq = new Map()
    const insts = Array.isArray(frame?.imageInstances) ? frame.imageInstances : []
    for (const im of insts) {
      const raw = im.image >>> 0
      if ((raw & 0x80000000) === 0) continue
      const slot = raw & 0x7fffffff
      const url = coverMap.get(slot)
      if (!url) continue
      const [x, y, w, h] = im.rect
      if (!(w > 0 && h > 0)) continue
      let clipPath = 'none'
      const clip = im.clip
      if (clip && (clip[2] > 0 || clip[3] > 0)) {
        const left = Math.max(0, clip[0] - x)
        const top = Math.max(0, clip[1] - y)
        const right = Math.max(0, (x + w) - (clip[0] + clip[2]))
        const bottom = Math.max(0, (y + h) - (clip[1] + clip[3]))
        if (left + right >= w || top + bottom >= h) continue
        clipPath = 'inset(' + top + 'px ' + right + 'px ' + bottom + 'px ' + left + 'px)'
      }
      const seq = slotSeq.get(slot) || 0
      slotSeq.set(slot, seq + 1)
      const key = slot + '#' + seq
      let img = coverImgs.get(key)
      if (!img) {
        img = document.createElement('img')
        img.alt = ''
        img.decoding = 'async'
        img.draggable = false
        img.className = slot === 30 ? 'redspine-cover redspine-logo is-loading' : 'redspine-cover is-loading'
        img.dataset.coverSlot = String(slot)
        img.dataset.coverState = 'loading'
        img.addEventListener('load', () => {
          if (img.dataset.coverState === 'loading') setCoverState(img, 'loaded')
        })
        img.addEventListener('error', () => {
          if (img.dataset.coverState !== 'loading') return
          setCoverState(img, 'error')
          if (img.classList) img.classList.add('cover-fallback')
          img.setAttribute('src', coverFallbackUrl(slot))
        })
        coverLayer.appendChild(img)
        coverImgs.set(key, img)
      }
      if (img.dataset.coverUrl !== url) {
        img.dataset.coverUrl = url
        if (img.classList) img.classList.remove('cover-fallback')
        setCoverState(img, 'loading')
        img.setAttribute('src', url)
      } else if (img.dataset.coverState === 'loading' && img.complete && img.naturalWidth > 0) {
        setCoverState(img, 'loaded')
      }
      if (img._rpDisplay !== 'block') { img._rpDisplay = 'block'; img.style.display = 'block' }
      if (img._rpX !== x || img._rpY !== y) {
        img._rpX = x; img._rpY = y
        img.style.transform = 'translate3d(' + x + 'px,' + y + 'px,0)'
      }
      if (img._rpW !== w) { img._rpW = w; img.style.width = w + 'px' }
      if (img._rpH !== h) { img._rpH = h; img.style.height = h + 'px' }
      if (img._rpClip !== clipPath) { img._rpClip = clipPath; img.style.clipPath = clipPath }
      live.add(key)
    }
    for (const [key, img] of coverImgs) {
      if (live.has(key)) continue
      img.remove()
      coverImgs.delete(key)
    }
  }

  // Keeps host page metadata (title, screen data attributes, active nav aria-current and
  // cross-component events) in sync with the rendered frame. DOM mutations are diffed and
  // hard-fail-safe so optional/missing elements never break the render loop.
  function applyShellState(frame) {
    const next = deriveShellState(frame, shellState.screen, ui.screen ? ui.screen() : '')
    const prevScreen = shellState.screen
    shellState.screen = next.screen
    shellState.viewing = next.viewing
    shellState.label = next.label
    shellState.title = next.title
    shellState.nav = next.nav
    try {
      const body = document.body
      const docEl = document.documentElement
      if (surface && prevScreen !== next.screen) {
        surface.classList.remove('screen-enter')
        void surface.offsetWidth
        surface.classList.add('screen-enter')
      }
      if (body) {
        if (body.dataset.screen !== next.screen) body.dataset.screen = next.screen
        const authed = AUTHENTICATED_SCREENS.has(next.screen) ? 'true' : 'false'
        if (body.dataset.authenticated !== authed) body.dataset.authenticated = authed
      }
      if (docEl && docEl.dataset.screen !== next.screen) docEl.dataset.screen = next.screen
      if (surface.dataset.screen !== next.screen) surface.dataset.screen = next.screen
      if (document.title !== next.title) document.title = next.title
      for (const container of [access, accessOverlay]) {
        if (!container) continue
        for (const btn of container.querySelectorAll('button')) {
          const active = next.nav !== '' && btn.getAttribute('aria-label') === next.nav
          if (active) {
            if (btn.getAttribute('aria-current') !== 'page') btn.setAttribute('aria-current', 'page')
          } else if (btn.hasAttribute('aria-current')) {
            btn.removeAttribute('aria-current')
          }
        }
      }
      for (const link of document.querySelectorAll('[data-nav-screen], [data-redspine-nav]')) {
        const value = link.getAttribute('data-nav-screen') ?? link.getAttribute('data-redspine-nav') ?? ''
        const want = navLabelForValue(value)
        const active = want !== '' && want === next.nav
        if (active) {
          if (link.getAttribute('aria-current') !== 'page') link.setAttribute('aria-current', 'page')
          if (link.classList && !link.classList.contains('is-active')) link.classList.add('is-active')
        } else {
          if (link.getAttribute('aria-current') === 'page') link.removeAttribute('aria-current')
          if (link.classList && link.classList.contains('is-active')) link.classList.remove('is-active')
        }
      }
      const key = next.screen + '|' + next.viewing + '|' + next.label + '|' + next.nav
      if (key !== lastShellKey) {
        lastShellKey = key
        pagePolish?.notifyScreen?.(shellState)
        if (typeof window !== 'undefined' && window.history && typeof window.history.pushState === 'function' && !suppressHistoryPush) {
          try {
            const state = { redspineScreen: next.screen, viewing: next.viewing }
            if (!historyReady) {
              window.history.replaceState(state, '', window.location.href)
              historyReady = true
            } else if (prevScreen !== next.screen) {
              window.history.pushState(state, '', '#' + encodeURIComponent(next.screen.toLowerCase()))
            }
          } catch {}
        }
        if (lastAnnouncedScreen !== null && lastAnnouncedScreen !== next.screen) {
          try { announcer.announce(next.label || next.title || next.screen, true) } catch {}
          if (typeof CustomEvent === 'function') {
            window.dispatchEvent(new CustomEvent('redspine:screenchange', {
              detail: {
                screen: next.screen,
                label: next.label,
                title: next.title,
                viewing: next.viewing,
                previous: lastAnnouncedScreen,
              },
            }))
          }
        }
        lastAnnouncedScreen = next.screen
      }
    } catch {}
  }

  function isFastScroll() {
    return (touchScroll && touchDragging) || momentumActive || wheelScrolling
  }

  function markWheelScroll() {
    wheelScrolling = true
    if (wheelSettleTimer) clearTimeout(wheelSettleTimer)
    wheelSettleTimer = setTimeout(() => {
      wheelSettleTimer = 0
      wheelScrolling = false
      scheduleFastSettle()
    }, 140)
  }

  // Restores the settled frame (soft shadows, screen text, shell metadata) once a drag/fling ends;
  // fast scroll frames skip those costs so every gesture frame fits in a vsync budget.
  function scheduleFastSettle() {
    if (fastSettleRaf || tornDown || ui.dead || !lastFrame) return
    fastSettleRaf = requestAnimationFrame(() => {
      fastSettleRaf = 0
      if (tornDown || ui.dead || !lastFrame || isFastScroll()) return
      try {
        paint(lastFrame)
        sync(lastFrame, false)
        applyShellState(lastFrame)
      } catch (err) {
        failRuntime(err)
      }
    })
  }

  function paint(frame) {
    const fast = isFastScroll()
    lastInterleaved = !!draw(frame, width, height, scale, { baseInk: ink, overlayInk, showShapes, showLabels, fast })
    if (!fast) {
      mirrorScreenText(frame)
      refreshCoverMap()
    }
    syncCovers(frame)
  }

  function releasePointer() {
    if (detachWindowPointer) {
      const detach = detachWindowPointer
      detachWindowPointer = null
      detach()
    }
    if (pointer === null) return
    const id = pointer
    const wasCaptured = pointerCaptured
    pointer = null
    pointerCaptured = false
    touchScroll = false
    touchDragging = false
    stopTouchFlush()
    stopMomentum()
    if (!wasCaptured || typeof surface.releasePointerCapture !== 'function') return
    try {
      if (typeof surface.hasPointerCapture !== 'function' || surface.hasPointerCapture(id)) {
        surface.releasePointerCapture(id)
      }
    } catch {}
  }

  function teardown() {
    if (tornDown) return
    tornDown = true
    if (wheelSettleTimer) { clearTimeout(wheelSettleTimer); wheelSettleTimer = 0 }
    wheelScrolling = false
    lastFrame = null
    lastInterleaved = false
    if (fastSettleRaf) { cancelAnimationFrame(fastSettleRaf); fastSettleRaf = 0 }
    stopMomentum(false)
    stopTouchFlush()
    releasePointer()
    observer?.disconnect()
    clearSchedule()
    sync?.destroy()
    try { pagePolish?.cleanup() } catch {}
    pagePolish = null
    for (const img of coverImgs.values()) img.remove()
    coverImgs.clear()
    while (cleanups.length) cleanups.pop()()
    destroyRenderer()
    while (access.firstChild) access.firstChild.remove()
    while (accessOverlay.firstChild) accessOverlay.firstChild.remove()
    removeCreatedOverlays()
    try { ui?.close() } catch {}
  }

  function failRuntime(err, forceTeardown = false) {
    lastFrame = null
    lastInterleaved = false
    if (forceTeardown || ui?.dead) teardown()
    else clearSchedule()
    fail(err)
  }

  let apiInFlight = false
  let pendingUpload = null
  let pendingCover = null

  // Finishes one bridge request: unlocks the bridge, hands the response to Blood and
  // triggers a step so any follow-up queued request is polled immediately.
  function deliverApi(id, status, text) {
    apiInFlight = false
    if (typeof document !== 'undefined' && document.body) document.body.classList.toggle('is-offline', status === 0)
    if (tornDown || ui.dead) return
    try { ui.apiDeliver(id, status, text) } catch (err) { failRuntime(err, serial === 0); return }
    if (!tornDown && !ui.dead) send()
  }

  function uploadProblem(code, detail) {
    return JSON.stringify({ code, detail })
  }

  // Upload bridge: Blood queues a request with method UPLOAD and its CSRF envelope; the host
  // reads the browser File from #upload-file and runs the real create -> chunked PUTs ->
  // complete sequence same-origin, then delivers the complete response back into wasm.
  function resetFileInput(input, labelId) {
    try { if (input) input.value = '' } catch {}
    const label = el(labelId)
    if (label) label.textContent = labelId === 'cover-file-name' ? 'No image chosen' : 'No file chosen'
  }

  async function runUpload(id, req) {
    const input = el('upload-file')
    const file = input?.files?.[0] ?? null
    if (!file) {
      if (input) {
        pendingUpload = { id, req }
        try { input.value = ''; input.click(); return } catch {}
        pendingUpload = null
      }
      deliverApi(id, 0, uploadProblem('no_file', 'Choose a book file first')); return
    }
    if (!file.size) { deliverApi(id, 0, uploadProblem('empty_file', 'The selected file is empty')); return }
    if (file.size > 33554432) { deliverApi(id, 0, uploadProblem('too_large', 'File is larger than 32 MiB')); return }
    const csrfHeaders = {}
    if (typeof req?.csrf === 'string' && req.csrf) csrfHeaders['X-CSRF-Token'] = req.csrf
    try {
      let res = await fetch('/api/v1/uploads', {
        method: 'POST',
        credentials: 'same-origin',
        cache: 'no-store',
        headers: { ...csrfHeaders, Accept: 'application/json', 'Content-Type': 'application/json' },
        body: JSON.stringify({ filename: file.name, byte_size: file.size }),
      })
      let text = await res.text()
      if (res.status !== 201) { deliverApi(id, res.status, text); return }
      let created = null
      try { created = JSON.parse(text) } catch {}
      const uploadId = created && typeof created.upload_id === 'string' ? created.upload_id : ''
      if (!uploadId) { deliverApi(id, 201, uploadProblem('bad_response', 'Upload create response had no upload_id')); return }
      let chunkSize = Number(created?.chunk_size) || 524288
      if (!Number.isFinite(chunkSize) || chunkSize <= 0) chunkSize = 524288
      if (chunkSize > 524288) chunkSize = 524288
      const uploadPath = '/api/v1/uploads/' + encodeURIComponent(uploadId)
      let offset = 0
      const cancelled = () => { try { return !!(ui && typeof ui.uploadCancelled === 'function' && ui.uploadCancelled()) } catch { return false } }
      const reportProgress = (pct, phase) => { try { if (ui && typeof ui.uploadProgress === 'function') ui.uploadProgress(pct, phase) } catch {} }
      const abortUpload = async () => {
        try { await fetch(uploadPath, { method: 'DELETE', credentials: 'same-origin', cache: 'no-store', headers: { ...csrfHeaders, Accept: 'application/json' } }) } catch {}
        deliverApi(id, 0, uploadProblem('upload_canceled', 'Upload canceled'))
      }
      if (cancelled()) { await abortUpload(); return }
      reportProgress(1, 1)
      while (offset < file.size) {
        if (cancelled()) { await abortUpload(); return }
        const end = Math.min(offset + chunkSize, file.size)
        res = await fetch(uploadPath, {
          method: 'PUT',
          credentials: 'same-origin',
          cache: 'no-store',
          headers: { ...csrfHeaders, Accept: 'application/json', 'Content-Range': `bytes ${offset}-${end - 1}/${file.size}` },
          body: file.slice(offset, end),
        })
        text = await res.text()
        if (res.status !== 200) {
          try {
            await fetch(uploadPath, {
              method: 'DELETE',
              credentials: 'same-origin',
              cache: 'no-store',
              headers: { ...csrfHeaders, Accept: 'application/json' },
            })
          } catch {}
          deliverApi(id, res.status, text)
          return
        }
        let chunk = null
        try { chunk = JSON.parse(text) } catch {}
        const next = chunk && typeof chunk.next_offset === 'number' && Number.isFinite(chunk.next_offset)
          ? chunk.next_offset : end
        if (!(next > offset) || next > file.size) {
          deliverApi(id, 0, uploadProblem('upload_stalled', 'Upload did not advance past offset ' + offset))
          return
        }
        offset = next
        reportProgress(Math.max(1, Math.min(95, Math.round(offset * 95 / file.size))), 1)
        if (cancelled()) { await abortUpload(); return }
      }
      reportProgress(96, 3)
      const completeBody = typeof req?.body === 'string' ? req.body : ''
      const completeHeaders = { ...csrfHeaders, Accept: 'application/json' }
      if (completeBody) completeHeaders['Content-Type'] = 'application/json'
      res = await fetch(uploadPath + '/complete', {
        method: 'POST',
        credentials: 'same-origin',
        cache: 'no-store',
        headers: completeHeaders,
        body: completeBody || undefined,
      })
      text = await res.text()
      if (res.ok) {
        let complete = null
        try { complete = JSON.parse(text) } catch {}
        if (complete && complete.state === 'awaiting_analysis' && complete.staged_import_id) {
          reportProgress(97, 2)
          const importPath = '/api/v1/imports/' + encodeURIComponent(complete.staged_import_id)
          for (let attempt = 0; attempt < 80; attempt++) {
            await new Promise(resolve => setTimeout(resolve, 250))
            try {
              const poll = await fetch(importPath, {
                method: 'GET',
                credentials: 'same-origin',
                cache: 'no-store',
                headers: { Accept: 'application/json' },
              })
              if (!poll.ok) continue
              const detail = await poll.json()
              if (detail && detail.state && detail.state !== 'awaiting_analysis') {
                complete.state = detail.state
                complete.error_code = detail.error_code || null
                complete.work_id = detail.work_id || ''
                if (detail.job_id && !complete.job_id) complete.job_id = detail.job_id
                text = JSON.stringify(complete)
                break
              }
            } catch {}
          }
        }
      }
      if (res.ok) resetFileInput(input, 'upload-file-name')
      deliverApi(id, res.status, text)
    } catch (err) {
      deliverApi(id, 0, uploadProblem('network_error', 'Upload failed: ' + (err?.message || String(err))))
    }
  }

  // Cover upload bridge: Blood queues COVER_UPLOAD; the host sends the selected #cover-file
  // image bytes to /api/v1/works/{id}/cover/upload with CSRF and delivers the JSON WorkDetail.
  async function runCoverUpload(id, req) {
    const input = el('cover-file')
    const file = input?.files?.[0] ?? null
    if (!file) {
      if (input) {
        pendingCover = { id, req }
        try { input.value = ''; input.click(); return } catch {}
        pendingCover = null
      }
      deliverApi(id, 0, uploadProblem('no_file', 'Choose a cover image first')); return
    }
    if (!file.size) { deliverApi(id, 0, uploadProblem('empty_file', 'The selected cover image is empty')); return }
    if (file.size > 2000000) { deliverApi(id, 0, uploadProblem('too_large', 'Cover image is larger than 2 MB')); return }
    const headers = { Accept: 'application/json', 'Content-Type': file.type || 'application/octet-stream' }
    if (typeof req?.csrf === 'string' && req.csrf) headers['X-CSRF-Token'] = req.csrf
    try {
      const res = await fetch(String(req.path || ''), {
        method: 'POST',
        credentials: 'same-origin',
        cache: 'no-store',
        headers,
        body: file,
      })
      const bodyText = await res.text()
      if (res.ok) resetFileInput(input, 'cover-file-name')
      deliverApi(id, res.status, bodyText)
    } catch (err) {
      deliverApi(id, 0, uploadProblem('network_error', 'Cover upload failed: ' + (err?.message || String(err))))
    }
  }

  // Same-origin API bridge: poll a queued request from Blood, run fetch with the HttpOnly
  // session cookie, then deliver the response body back to Blood and redraw. Requests with
  // method UPLOAD are handled by the chunked upload bridge above.
  function pumpApi() {
    if (tornDown || ui.dead || apiInFlight) return
    let raw
    try { raw = ui.apiPoll() } catch (err) { failRuntime(err, serial === 0); return }
    if (!raw) return
    let req
    try { req = JSON.parse(raw) } catch (err) {
      failRuntime(new Error('Invalid API request envelope: ' + (err?.message || String(err))), false)
      return
    }
    const method = String(req?.method || 'GET').toUpperCase()
    const path = typeof req?.path === 'string' ? req.path : ''
    const id = Number(req?.id)
    if (!Number.isSafeInteger(id) || !path.startsWith('/') || path.startsWith('//')) {
      try { ui.apiDeliver(req?.id ?? 0, 0, JSON.stringify({ code: 'bad_request', detail: 'Invalid API request' })) } catch {}
      return
    }
    apiInFlight = true
    if (method === 'UPLOAD') { runUpload(id, req); return }
    if (method === 'COVER_UPLOAD') { runCoverUpload(id, req); return }
    if (method === 'OFFLINE_PAGE') {
      deliverApi(id, 501, JSON.stringify({ code: 'unsupported_on_web', detail: 'Offline page storage is only available in the Android app.' }))
      return
    }
    if (method === 'DOWNLOAD') {
      try {
        const link = document.createElement('a')
        link.href = path
        link.download = ''
        link.rel = 'noopener'
        link.style.display = 'none'
        document.body.appendChild(link)
        link.click()
        link.remove()
        deliverApi(id, 200, '{}')
      } catch (err) {
        deliverApi(id, 0, JSON.stringify({ code: 'download_failed', detail: 'Could not start download: ' + (err?.message || String(err)) }))
      }
      return
    }
    const headers = { Accept: 'application/json' }
    const csrf = typeof req?.csrf === 'string' ? req.csrf : ''
    if (csrf) headers['X-CSRF-Token'] = csrf
    const init = { method, credentials: 'same-origin', headers, cache: 'no-store' }
    const body = typeof req?.body === 'string' ? req.body : ''
    if (body.length > 0 && method !== 'GET' && method !== 'HEAD') {
      headers['Content-Type'] = 'application/json'
      init.body = body
    }
    const controller = typeof AbortController === 'function' ? new AbortController() : null
    const timeoutId = controller ? setTimeout(() => controller.abort(), 20000) : 0
    if (controller) init.signal = controller.signal
    fetch(path, init).then(async res => {
      const text = await res.text()
      return { status: res.status, text }
    }).catch(err => ({
      status: 0,
      text: JSON.stringify({ code: 'network_error', detail: 'Network request failed: ' + (err?.message || String(err)) }),
    })).then(({ status, text }) => {
      if (timeoutId) clearTimeout(timeoutId)
      deliverApi(id, status, text)
    })
  }

  function send(type = 0, mods = 0, a = 0, b = 0, now = performance.now(), render = true) {
    if (tornDown || ui.dead) return null
    const mySeq = ++sendSeq
    let frame
    lastFrame = null
    if (render) lastInterleaved = false
    try {
      if (type === ev.key) lastInputWasPointer = false
      lastStepNow = now
      frame = ui.step(now, type, mods, a, b)
      if (frame.quit) {
        setText('status', 'Closed')
        const closedStatus = el('status')
        if (closedStatus && closedStatus.dataset) closedStatus.dataset.state = 'error'
        setText('counter', `${++serial} · closed`)
        teardown()
        return null
      }
      lastFrame = frame
      frame.pointerFocus = lastInputWasPointer
      if (render) {
        paint(frame)
        if (!isFastScroll()) {
          sync(frame, type === ev.down)
          applyShellState(frame)
        }
        pumpApi()
      }
    } catch (err) {
      failRuntime(err, serial === 0)
      return null
    }
    if (tornDown || ui.dead) return null
    if (!render) return frame
    if (sendSeq !== mySeq) return lastFrame
    const state = frame.wakeup.kind === 'now' ? 'moving' : frame.wakeup.kind === 'at' ? 'waiting' : 'at rest'
    setText('counter', `${++serial} · ${state}`)
    setText('stats', `${frame.count} shapes · ${frame.runs.length} labels · ${frame.controls.length} HTML controls`)
    clearSchedule()
    if (frame.wakeup.kind === 'now') {
      raf = requestAnimationFrame(() => { raf = 0; send() })
    } else if (frame.wakeup.kind === 'at') {
      const waitMs = clampTimeoutMs(frame.wakeup.deadline - performance.now())
      timer = setTimeout(() => { timer = 0; send() }, waitMs)
    }
    return frame
  }

  function repaintIfInterleaved() {
    if (!lastInterleaved || !lastFrame || tornDown || ui.dead || !(width > 0 && height > 0)) return
    try {
      paint(lastFrame)
    } catch (err) {
      failRuntime(err)
    }
  }

  // Reuses the same timestamp for the preceding `EV.move` and `EV.scroll` so `route_event_tick`
  // never injects a `Tick` between them; the move step updates hover/focus state without painting
  // and only the final scroll frame is drawn (one paint per presented frame, no flicker).
  // Cheap visual-change probe for momentum: text runs and image rects move when scroll is
  // consumed, so we avoid hashing every geometry/text plane on each coasting frame.
  function frameScrollMoved(a, b) {
    if (!a || !b) return true
    const ar = Array.isArray(a.runs) ? a.runs : []
    const br = Array.isArray(b.runs) ? b.runs : []
    if (ar.length !== br.length) return true
    const probe = (i) => {
      const x = ar[i], y = br[i]
      return x.x !== y.x || x.y !== y.y || x.w !== y.w || x.h !== y.h || x.text !== y.text
    }
    const head = Math.min(ar.length, 48)
    for (let i = 0; i < head; i++) if (probe(i)) return true
    for (let i = Math.max(head, ar.length - 24); i < ar.length; i++) if (probe(i)) return true
    const ai = Array.isArray(a.imageInstances) ? a.imageInstances : []
    const bi = Array.isArray(b.imageInstances) ? b.imageInstances : []
    if (ai.length !== bi.length) return true
    for (let i = 0; i < ai.length; i++) {
      const x = ai[i].rect, y = bi[i].rect
      if (!x || !y || x[0] !== y[0] || x[1] !== y[1] || x[2] !== y[2] || x[3] !== y[3]) return true
    }
    return ar.length === 0 && ai.length === 0
  }

  function dispatchScroll(movePt, sx, sy, render = true, checkConsume = false) {
    const now = performance.now()
    if (movePt && !send(ev.move, 0, movePt[0], movePt[1], now, false)) return false
    if (tornDown || ui.dead) return false
    const beforeFrame = checkConsume && !captureScroll && lastFrame ? lastFrame : null
    const before = checkConsume === true && beforeFrame ? frameDigest(beforeFrame) : null
    const after = send(ev.scroll, 0, sx, sy, now, render)
    if (!after) return false
    if (!checkConsume || captureScroll) return true
    if (checkConsume === 'visual') return beforeFrame ? frameScrollMoved(beforeFrame, after) : true
    return before !== null && frameDigest(after) !== before
  }

  function stopTouchFlush() {
    if (touchRaf) { cancelAnimationFrame(touchRaf); touchRaf = 0 }
    touchPendingX = 0
    touchPendingY = 0
    touchPendingPt = null
  }

  function stopMomentum(settle = true) {
    if (momentumRaf) { cancelAnimationFrame(momentumRaf); momentumRaf = 0 }
    momentumVx = 0
    momentumVy = 0
    const wasActive = momentumActive
    momentumActive = false
    if (wasActive && settle) scheduleFastSettle()
  }

  function flushTouchScroll() {
    touchRaf = 0
    if (tornDown || ui.dead) { touchPendingX = 0; touchPendingY = 0; touchPendingPt = null; return }
    const sx = clampI32(touchPendingX * 16)
    const sy = clampI32(touchPendingY * 16)
    const pt = touchPendingPt
    touchPendingX = 0
    touchPendingY = 0
    touchPendingPt = null
    if (pt && (sx !== 0 || sy !== 0)) dispatchScroll(pt, sx, sy)
  }

  // Touch fling inertia: keeps the same content-motion physics as the finger, decaying to rest
  // and stopping immediately when the engine consumes no more scroll (boundary) or a new touch lands.
  function startMomentum(vx, vy) {
    stopMomentum(false)
    const speed = Math.hypot(vx, vy)
    if (!Number.isFinite(speed) || speed < 0.06) return
    const cap = 4.0
    const scale = speed > cap ? cap / speed : 1
    momentumVx = vx * scale
    momentumVy = vy * scale
    momentumActive = true
    momentumLastAt = performance.now()
    const step = () => {
      momentumRaf = 0
      if (tornDown || ui.dead || pointer !== null) { stopMomentum(); return }
      const t = performance.now()
      const dt = Math.min(34, Math.max(8, t - momentumLastAt))
      momentumLastAt = t
      const dx = momentumVx * dt
      const dy = momentumVy * dt
      const sx = clampI32(dx * 16)
      const sy = clampI32(dy * 16)
      // Ask whether the engine actually consumed this step so a fling stops at the content edge
      // instead of spinning rAF frames against a clamped scroll offset.
      if ((sx === 0 && sy === 0) || !dispatchScroll(null, sx, sy, true, 'visual')) { stopMomentum(); return }
      const decay = Math.pow(0.95, dt / 16.667)
      momentumVx *= decay
      momentumVy *= decay
      if (Math.abs(momentumVx) > 0.015 || Math.abs(momentumVy) > 0.015) {
        momentumRaf = requestAnimationFrame(step)
      } else {
        stopMomentum()
      }
    }
    momentumRaf = requestAnimationFrame(step)
  }

  function resize() {
    if (tornDown || ui.dead) return
    const nextW = posFinite(surface.clientWidth)
    const nextH = fixedHeight || posFinite(surface.clientHeight)
    const rawDpr = typeof devicePixelRatio === 'number' ? posFinite(devicePixelRatio) : 0
    const coarse = typeof matchMedia === 'function' && matchMedia('(pointer: coarse)').matches
    let nextS = Math.min(rawDpr || 1, coarse ? 2 : 3)
    const maxPixels = coarse ? 4_500_000 : 8_000_000
    if (nextW && nextH && nextS > 1 && nextW * nextH * nextS * nextS > maxPixels) {
      nextS = Math.max(1, Math.sqrt(maxPixels / (nextW * nextH)))
    }
    if (!nextW || !nextH || (nextW === width && nextH === height && nextS === scale)) return
    width = nextW
    height = nextH
    scale = nextS
    for (const canvas of surface.querySelectorAll('canvas')) {
      canvas.width = Math.round(width * scale)
      canvas.height = Math.round(height * scale)
    }
    send(ev.resize, 0, Math.round(width * 16), Math.round(height * 16))
  }

  function readPoint(e) {
    const box = surface.getBoundingClientRect()
    const bw = posFinite(box?.width)
    const bh = posFinite(box?.height)
    if (!bw || !bh) return null
    const x = Math.round(16 * (e.clientX - box.left) * width / bw)
    const y = Math.round(16 * (e.clientY - box.top) * height / bh)
    return Number.isFinite(x) && Number.isFinite(y) ? [x, y] : null
  }

  function point(type, e) {
    const pt = readPoint(e)
    if (!pt) return false
    send(type, 0, pt[0], pt[1])
    return true
  }

  try {
    const hasTabIndex = (typeof surface.getAttribute === 'function'
      ? surface.getAttribute('tabindex')
      : surface.attrs?.tabindex) != null
    const addAttrOnce = (node, name, val) => {
      const had = (typeof node.getAttribute === 'function' ? node.getAttribute(name) : node.attrs?.[name]) != null
      if (!had && typeof node.setAttribute === 'function') {
        node.setAttribute(name, val)
        cleanups.push(() => node.removeAttribute?.(name))
      }
    }
    if (!hasTabIndex && typeof surface.setAttribute === 'function') {
      surface.setAttribute('tabindex', '-1')
      cleanups.push(() => surface.removeAttribute?.('tabindex'))
    }
    addAttrOnce(back, 'aria-hidden', 'true')
    addAttrOnce(labelsEl, 'aria-hidden', 'true')
    for (const c of [access, accessOverlay]) {
      addAttrOnce(c, 'translate', 'no')
      if (c.classList && !c.classList.contains('notranslate')) {
        c.classList.add('notranslate')
        cleanups.push(() => c.classList.remove('notranslate'))
      }
    }
    sync = semantics(access, accessOverlay, send, (id, op, anchor, caret, text, basis) => {
      if (tornDown || ui.dead) return false
      lastFrame = null
      lastInterleaved = false
      try {
        const ok = ui.edit(performance.now(), id, op, anchor, caret, text, basis)
        send()
        return ok
      } catch (err) {
        failRuntime(err)
        return false
      }
    }, () => lastInputWasPointer)
    const uploadFileInput = el('upload-file')
    if (uploadFileInput) {
      const syncUploadFileLabel = () => {
        const node = el('upload-file-name')
        if (!node) return
        const selected = uploadFileInput.files && uploadFileInput.files[0]
        node.textContent = selected ? `${selected.name} (${selected.size} bytes)` : 'No file chosen'
      }
      listen(uploadFileInput, 'change', () => {
        syncUploadFileLabel()
        if (pendingUpload) { const p = pendingUpload; pendingUpload = null; runUpload(p.id, p.req) }
      })
      listen(uploadFileInput, 'cancel', () => {
        if (pendingUpload) { const p = pendingUpload; pendingUpload = null; deliverApi(p.id, 422, uploadProblem('no_file', 'No file selected')) }
      })
      syncUploadFileLabel()
    }
    const coverFileInput = el('cover-file')
    if (coverFileInput) {
      const syncCoverFileLabel = () => {
        const node = el('cover-file-name')
        if (!node) return
        const selected = coverFileInput.files && coverFileInput.files[0]
        node.textContent = selected ? `${selected.name} (${selected.size} bytes)` : 'No image chosen'
      }
      listen(coverFileInput, 'change', () => {
        syncCoverFileLabel()
        if (pendingCover) { const p = pendingCover; pendingCover = null; runCoverUpload(p.id, p.req) }
      })
      listen(coverFileInput, 'cancel', () => {
        if (pendingCover) { const p = pendingCover; pendingCover = null; deliverApi(p.id, 422, uploadProblem('no_file', 'No image selected')) }
      })
      syncCoverFileLabel()
    }
    setText('status', 'Connected')
    const statusEl = el('status')
    if (statusEl && statusEl.dataset) statusEl.dataset.state = 'connected'
    setText('renderer', kind === 'WebGPU' ? 'WebGPU uses the shared WGSL shader' : 'Canvas 2D draws the shapes here')
    const onPointerUp = e => {
      if (pointer === null || pointer !== e.pointerId) return
      const wasTouchDrag = touchScroll && touchDragging
      const idlePause = performance.now() - touchLastMoveAt
      const flingVx = idlePause > 180 ? 0 : touchVelX
      const flingVy = idlePause > 180 ? 0 : touchVelY
      const pendingX = touchPendingX
      const pendingY = touchPendingY
      const pendingPt = touchPendingPt
      releasePointer()
      if (wasTouchDrag) {
        const sx = clampI32(pendingX * 16)
        const sy = clampI32(pendingY * 16)
        if (pendingPt && (sx !== 0 || sy !== 0)) dispatchScroll(pendingPt, sx, sy)
        startMomentum(flingVx, flingVy)
        return
      }
      if (!point(ev.up, e)) send(ev.cancel)
    }
    const onPointerCancel = e => {
      if (pointer === null || e.pointerId !== pointer) return
      releasePointer()
      send(ev.cancel)
    }
    listen(surface, 'pointerdown', e => {
      if (tornDown) return
      lastInputWasPointer = true
      access.classList.add('pointer-focus')
      accessOverlay.classList.add('pointer-focus')
      if (pointer !== null || e.button !== 0 || !e.isPrimary) return
      if (isInputElement(e.target)) {
        if (point(ev.down, e)) send(ev.cancel)
        return
      }
      e.preventDefault()
      const pt = readPoint(e)
      if (!pt) return
      let captured = false
      if (typeof surface.setPointerCapture === 'function') {
        try {
          surface.setPointerCapture(e.pointerId)
          captured = true
        } catch {}
      }
      pointer = e.pointerId
      pointerCaptured = captured
      stopMomentum(false)
      stopTouchFlush()
      if (e.pointerType === 'touch') {
        touchScroll = true
        touchDragging = false
        touchStartX = e.clientX
        touchStartY = e.clientY
        touchLastX = e.clientX
        touchLastY = e.clientY
        touchVelX = 0
        touchVelY = 0
        touchLastMoveAt = performance.now()
      }
      if (!captured) {
        const capture = { capture: true }
        window.addEventListener('pointerup', onPointerUp, capture)
        window.addEventListener('pointercancel', onPointerCancel, capture)
        detachWindowPointer = () => {
          window.removeEventListener('pointerup', onPointerUp, capture)
          window.removeEventListener('pointercancel', onPointerCancel, capture)
        }
      }
      const frame = send(ev.down, 0, pt[0], pt[1])
      if (frame && !tornDown && !access.contains(e.target) && !accessOverlay.contains(e.target)
          && (!frame.focus || (!access.contains(document.activeElement) && !accessOverlay.contains(document.activeElement)))
          && document.activeElement !== surface) {
        surface.focus?.({ preventScroll: true })
      }
    })
    let moveRaf = 0
    let pendingMoveEvent = null
    const flushPointerMove = () => {
      moveRaf = 0
      const e = pendingMoveEvent
      pendingMoveEvent = null
      if (!e || tornDown || ui.dead) return
      if (pointer === null || e.pointerId === pointer) point(ev.move, e)
    }
    listen(surface, 'pointermove', e => {
      if (isInputElement(e.target)) return
      if (!e.isPrimary || (pointer !== null && e.pointerId !== pointer)) return
      if (touchScroll && pointer !== null && e.pointerId === pointer) {
        const nowMs = performance.now()
        if (!touchDragging) {
          const totalX = Math.abs(e.clientX - touchStartX)
          const totalY = Math.abs(e.clientY - touchStartY)
          if (totalX + totalY > 10) {
            touchDragging = true
            send(ev.cancel)
            touchLastX = touchStartX
            touchLastY = touchStartY
            touchLastMoveAt = nowMs
          } else {
            return
          }
        }
        const dx = e.clientX - touchLastX
        const dy = e.clientY - touchLastY
        const dt = Math.max(1, nowMs - touchLastMoveAt)
        touchLastMoveAt = nowMs
        touchLastX = e.clientX
        touchLastY = e.clientY
        touchVelX = touchVelX * 0.65 + (dx / dt) * 0.35
        touchVelY = touchVelY * 0.65 + (dy / dt) * 0.35
        touchPendingX += dx
        touchPendingY += dy
        touchPendingPt = readPoint(e)
        if (!touchRaf) touchRaf = requestAnimationFrame(flushTouchScroll)
        return
      }
      if (pointer === null || e.pointerId === pointer) {
        pendingMoveEvent = e
        if (!moveRaf) moveRaf = requestAnimationFrame(flushPointerMove)
      }
    })
    listen(surface, 'pointerup', onPointerUp)
    listen(surface, 'pointerleave', () => {
      if (moveRaf) { cancelAnimationFrame(moveRaf); moveRaf = 0; pendingMoveEvent = null }
      if (pointer === null) send(ev.move, 0, -16, -16)
    })
    listen(surface, 'lostpointercapture', onPointerCancel)
    listen(surface, 'pointercancel', onPointerCancel)
    listen(surface, 'wheel', e => {
      if (tornDown || ui.dead || e.defaultPrevented || e.ctrlKey || e.metaKey) return
      stopMomentum()
      if (!Number.isFinite(e.deltaX) || !Number.isFinite(e.deltaY)) return
      const mult = e.deltaMode === 1 ? 24 : e.deltaMode === 2 ? (height || 600) : 1
      // EV_SCROLL uses content-motion sign (+a content right, +b content down); DOM wheel is viewport-offset.
      const dx = -e.deltaX * mult
      const dy = -e.deltaY * mult
      if (!Number.isFinite(dx) || !Number.isFinite(dy)) return
      const sx = clampI32(dx * 16)
      const sy = clampI32(dy * 16)
      if ((dx === 0 && dy === 0) || (sx === 0 && sy === 0)) return
      markWheelScroll()
      if (dispatchScroll(readPoint(e), sx, sy, true, 'visual')) e.preventDefault()
    }, { passive: false })
    const isRootTarget = node => !node || node === window || node === document
      || (document.body != null && node === document.body)
      || (document.documentElement != null && node === document.documentElement)
    const inSurface = node => !!node && (surface.contains(node) || access.contains(node) || accessOverlay.contains(node))
    listen(window, 'keydown', e => {
      if (tornDown || ui.dead) return
      if (!e.defaultPrevented && !e.isComposing && (e.metaKey || e.ctrlKey) && !e.altKey && !e.shiftKey
          && typeof e.key === 'string' && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        if (!e.repeat) send(ev.key, 1, 107)
        return
      }
      const noMod = !e.metaKey && !e.ctrlKey && !e.altKey
      let needKeyModeSync = false
      if (noMod && !e.isComposing && !e.defaultPrevented && (e.key === 'Tab' || (!isTextTarget(e.target) && isNavKey(e.key)))) {
        needKeyModeSync = lastInputWasPointer
        lastInputWasPointer = false
        access.classList.remove('pointer-focus')
        accessOverlay.classList.remove('pointer-focus')
      }
      const syncKeyMode = () => {
        if (needKeyModeSync && !tornDown && !ui.dead) {
          needKeyModeSync = false
          send(ev.key, 0, 0)
        }
      }
      if (e.defaultPrevented || !noMod || e.isComposing) return
      if (isTextTarget(e.target)) { syncKeyMode(); return }
      if (e.key === 'PageDown' || e.key === 'PageUp') {
        syncKeyMode()
        if (e.shiftKey) return
        const active = document.activeElement
        if (active && !isRootTarget(active) && !inSurface(active)) return
        if (!inSurface(e.target) && !(captureScroll && isRootTarget(e.target))) return
        // PageDown scrolls the viewport down -> negative EV_SCROLL content-motion delta.
        const delta = (e.key === 'PageDown' ? -1 : 1) * Math.round((height || 600) * 0.85)
        const sy = clampI32(delta * 16)
        if (sy === 0) return
        markWheelScroll()
        if (dispatchScroll([Math.round(width * 8), Math.round(height * 8)], 0, sy, true, 'visual')) {
          e.preventDefault()
        }
        return
      }
      if (access.contains(e.target) || accessOverlay.contains(e.target)) { syncKeyMode(); return }
      const active = document.activeElement
      const targetIn = inSurface(e.target)
      const activeIn = inSurface(active)
      const ownsKeys = (targetIn || (captureScroll && isRootTarget(e.target)))
        && (!active || activeIn || (captureScroll && isRootTarget(active)))
        && (targetIn || !isInteractiveOutside(e.target))
        && (!active || activeIn || !isInteractiveOutside(active))
      if (!ownsKeys) { syncKeyMode(); return }
      if (e.key === 'Escape') {
        e.preventDefault()
        if (!e.repeat) send(ev.key, e.shiftKey ? 2 : 0, 27)
        else syncKeyMode()
      } else if (e.key === 'Enter') {
        e.preventDefault()
        if (!e.repeat) send(ev.key, 0, 13)
        else syncKeyMode()
      } else if (typeof e.key === 'string' && e.key.length === 1) {
        e.preventDefault()
        if (!e.repeat) send(ev.key, e.shiftKey ? 2 : 0, e.key.codePointAt(0))
        else syncKeyMode()
      } else {
        syncKeyMode()
      }
    })
    listen(window, 'popstate', () => {
      if (tornDown || ui.dead) return
      suppressHistoryPush = true
      send(ev.key, 0, 27)
      setTimeout(() => { suppressHistoryPush = false }, 120)
    })
    listen(window, 'blur', () => { releasePointer(); send(ev.cancel) })
    observer = new ResizeObserver(resize)
    observer.observe(surface)
    listen(window, 'resize', resize)
    listen(window, 'pagehide', e => {
      if (e.persisted) return
      teardown()
    })
    listen(el('back-toggle'), 'change', e => {
      showShapes = !!e.target.checked
      applyShapesVis()
      repaintIfInterleaved()
    })
    listen(el('labels-toggle'), 'change', e => {
      showLabels = !!e.target.checked
      applyLabelsVis()
      repaintIfInterleaved()
    })
    showShapes = el('back-toggle')?.checked !== false
    showLabels = el('labels-toggle')?.checked !== false
    listen(el('inspect'), 'change', e => {
      access.classList.toggle('inspect', e.target.checked)
      accessOverlay.classList.toggle('inspect', e.target.checked)
    })
    try {
      pagePolish = initPagePolish({ surface, access, accessOverlay, getState: () => shellState })
    } catch {
      pagePolish = null
    }
    const publicApi = Object.freeze({
      openNav: () => pagePolish?.openNav?.() ?? false,
      closeNav: opts => pagePolish?.closeNav?.(opts) ?? false,
      toggleNav: () => pagePolish?.toggleNav?.() ?? false,
      isNavOpen: () => pagePolish?.isNavOpen?.() ?? false,
      skipToContent: () => pagePolish?.skipToContent?.() ?? false,
      getScreen: () => ({
        screen: shellState.screen,
        label: shellState.label,
        title: shellState.title,
        viewing: shellState.viewing,
      }),
    })
    if (typeof window !== 'undefined') {
      const hadApi = Object.prototype.hasOwnProperty.call(window, 'RedspineAdmin')
      const previousApi = hadApi ? window.RedspineAdmin : undefined
      window.RedspineAdmin = publicApi
      cleanups.push(() => {
        if (window.RedspineAdmin !== publicApi) return
        if (hadApi) window.RedspineAdmin = previousApi
        else {
          try { delete window.RedspineAdmin } catch { window.RedspineAdmin = undefined }
        }
      })
    }
    teardown.announce = announcer.announce
    if (!showShapes) applyShapesVis()
    if (!showLabels) applyLabelsVis()
    resize()
    return teardown
  } catch (err) {
    teardown()
    throw err
  }
}

function fail(err) {
  setText('status', 'Preview unavailable')
  const statusEl = el('status')
  if (statusEl && statusEl.dataset) statusEl.dataset.state = 'error'
  const errEl = el('error')
  if (errEl) {
    errEl.hidden = false
    errEl.textContent = err?.message ?? String(err)
  }
}

if (typeof document !== 'undefined' && document.getElementById('surface')) {
  start().catch(fail)
}
