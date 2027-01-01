// Redspine browser bridge: the only Redspine-specific browser JS. Upstream pkg/ui/web
// owns host.js (rendering, accessibility mirror, input, focus); this module adds the
// HTTP/upload/file/covers/screen metadata seams that a browser cannot get from wasm.
import { EV } from './abi.js'

const el = id => document.getElementById(id)
const setText = (id, text) => { const n = el(id); if (n) n.textContent = text }
const AUTHENTICATED_SCREENS = new Set(['home', 'catalog', 'explore', 'work', 'imports', 'jobs', 'devices', 'options', 'stats', 'history', 'updates', 'sources', 'shell'])
const SHELL_SCREEN_META = {
  home: { label: 'Home' }, catalog: { label: 'Library' }, explore: { label: 'Explore' },
  work: { label: 'Book' }, imports: { label: 'Add books' }, jobs: { label: 'Activity' },
  devices: { label: 'Devices' }, options: { label: 'Options' }, stats: { label: 'Reading stats' },
  history: { label: 'History' }, updates: { label: 'Updates' }, sources: { label: 'Sources' },
  setup: { label: 'Set up' }, login: { label: 'Sign in' }, boot: { label: 'Loading' },
  shell: { label: '' }, unknown: { label: '' },
}
const DEFAULT_DOCUMENT_TITLE = 'Redspine Admin · Blood Web'
const COVER_FALLBACK_PALETTE = [
  ['#7a2233', '#4d1420'], ['#234a6b', '#142b40'],
  ['#2c5a48', '#173528'], ['#6b4a22', '#3f2b12'],
]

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

function setCoverState(img, state) {
  if (img.dataset.coverState === state) return
  img.dataset.coverState = state
  if (!img.classList) return
  img.classList.toggle('is-loading', state === 'loading')
  img.classList.toggle('is-loaded', state === 'loaded')
  img.classList.toggle('is-error', state === 'error')
}

function deriveShellState(frame, previousScreen = 'unknown', knownScreen = '') {
  const runs = Array.isArray(frame?.runs) ? frame.runs : []
  let viewing = ''
  for (const run of runs) {
    const text = typeof run?.text === 'string' ? run.text.trim() : ''
    if (text.startsWith('Viewing:')) { viewing = text.slice(8).trim(); if (viewing) break }
  }
  let screen = (typeof knownScreen === 'string' && knownScreen) ? knownScreen : 'unknown'
  if (screen === 'unknown' && previousScreen && previousScreen !== 'unknown') screen = previousScreen
  const meta = SHELL_SCREEN_META[screen] || SHELL_SCREEN_META.unknown
  const label = meta.label || viewing
  return { screen, viewing, label, title: label ? `${label} · Redspine` : DEFAULT_DOCUMENT_TITLE }
}

const state = {
  ui: null, send: null, attached: false,
  apiInFlight: false, pendingUpload: null, pendingCover: null,
  coverLayer: null, coverImgs: new Map(), coverMap: new Map(), coverMapRaw: null,
  lastScreenText: '', shell: { screen: 'unknown', viewing: '', label: '', title: DEFAULT_DOCUMENT_TITLE },
  lastShellKey: '', historyReady: false, suppressHistoryPush: false, polish: null,
}

function fail(err) {
  setText('status', 'Preview unavailable')
  const statusEl = el('status')
  if (statusEl && statusEl.dataset) statusEl.dataset.state = 'error'
  const errEl = el('error')
  if (errEl) { errEl.hidden = false; errEl.textContent = err?.message ?? String(err) }
}

function mirrorScreenText(frame) {
  const node = el('screen-text')
  if (!node) return
  const runs = Array.isArray(frame?.runs) ? frame.runs.filter(r => r && typeof r.text === 'string' && r.text.length > 0 && r.w > 0) : []
  runs.sort((a, b) => (a.y - b.y) || (a.x - b.x))
  const nextText = runs.map(r => r.text).join(' | ')
  if (nextText !== state.lastScreenText) {
    state.lastScreenText = nextText
    node.textContent = nextText
  }
}

function refreshCoverMap() {
  if (!state.ui || typeof state.ui.covers !== 'function') return
  let raw = ''
  try { raw = state.ui.covers() || '' } catch { raw = '' }
  if (raw === state.coverMapRaw) return
  state.coverMapRaw = raw
  const next = new Map()
  for (const part of raw.split(';')) {
    const bar = part.indexOf('|')
    if (bar <= 0) continue
    const slot = Number(part.slice(0, bar))
    const url = part.slice(bar + 1)
    if (!Number.isInteger(slot) || slot <= 0) continue
    if (url.startsWith('/') && !url.startsWith('//')) next.set(slot, url)
    else { try { const parsed = new URL(url); if (parsed.protocol === 'https:') next.set(slot, parsed.href) } catch {} }
  }
  state.coverMap = next
}

function ensureCoverLayer() {
  if (state.coverLayer && state.coverLayer.isConnected) return
  const surface = el('surface')
  if (!surface) return
  let layer = el('covers')
  if (!layer) {
    layer = document.createElement('div')
    layer.id = 'covers'
    layer.setAttribute('aria-hidden', 'true')
    surface.insertBefore(layer, el('access'))
  }
  state.coverLayer = layer
}

function coverSliceCrop(url) {
  const m = /[?&]y=(\d+)&h=(\d+)/.exec(url || '')
  if (!m) return null
  const y = Number(m[1])
  const h = Number(m[2])
  if (!(y >= 0 && h > 0)) return null
  return { y, h }
}

function updateCoverSliceCrop(img) {
  const crop = img._rpCrop
  if (!crop || !(img.naturalWidth > 0) || !(img.naturalHeight > 0)) {
    if (img._rpCropPos) { img._rpCropPos = ''; img.style.objectPosition = '' }
    return
  }
  const w = img._rpW || 0
  const h = img._rpH || 0
  if (!(w > 0 && h > 0)) return
  const nw = img.naturalWidth
  const nh = img.naturalHeight
  const scale = Math.max(w / nw, h / nh)
  const renderedH = nh * scale
  const excess = renderedH - h
  let frac = 0
  if (excess > 0) frac = Math.min(1, Math.max(0, (crop.y * scale) / excess))
  const value = '50% ' + (frac * 100).toFixed(3) + '%'
  if (img._rpCropPos !== value) {
    img._rpCropPos = value
    img.style.objectPosition = value
  }
}

function syncCovers(frame) {
  const layer = state.coverLayer
  if (!layer) return
  const live = new Set()
  const slotSeq = new Map()
  const insts = Array.isArray(frame?.imageInstances) ? frame.imageInstances : []
  for (const im of insts) {
    const raw = im.image >>> 0
    if ((raw & 0x80000000) === 0) continue
    const slot = raw & 0x7fffffff
    const url = state.coverMap.get(slot)
    if (!url) continue
    const [x, y, w, h] = im.rect
    if (!(w > 0 && h > 0)) continue
    let clipPath = 'none'
    const clip = im.clip
    if (clip && (clip[2] > 0 || clip[3] > 0)) {
      const left = Math.max(0, clip[0] - x), top = Math.max(0, clip[1] - y)
      const right = Math.max(0, (x + w) - (clip[0] + clip[2])), bottom = Math.max(0, (y + h) - (clip[1] + clip[3]))
      if (left + right >= w || top + bottom >= h) continue
      clipPath = 'inset(' + top + 'px ' + right + 'px ' + bottom + 'px ' + left + 'px)'
    }
    const seq = slotSeq.get(slot) || 0
    slotSeq.set(slot, seq + 1)
    const key = slot + '#' + seq
    let img = state.coverImgs.get(key)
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
        updateCoverSliceCrop(img)
      })
      img.addEventListener('error', () => {
        if (img.dataset.coverState !== 'loading') return
        setCoverState(img, 'error')
        if (img.classList) img.classList.add('cover-fallback')
        img.setAttribute('src', coverFallbackUrl(slot))
      })
      layer.appendChild(img)
      state.coverImgs.set(key, img)
    }
    if (img.dataset.coverUrl !== url) {
      img.dataset.coverUrl = url
      img._rpCrop = coverSliceCrop(url)
      img._rpCropPos = ''
      img.style.objectPosition = ''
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
    if (img._rpCrop) updateCoverSliceCrop(img)
    if (img._rpClip !== clipPath) { img._rpClip = clipPath; img.style.clipPath = clipPath }
    live.add(key)
  }
  for (const [key, img] of state.coverImgs) {
    if (live.has(key)) continue
    img.remove()
    state.coverImgs.delete(key)
  }
}

function applyShellState(frame) {
  if (!state.ui) return
  const next = deriveShellState(frame, state.shell.screen, typeof state.ui.screen === 'function' ? state.ui.screen() : '')
  const prevScreen = state.shell.screen
  state.shell.screen = next.screen
  state.shell.viewing = next.viewing
  state.shell.label = next.label
  state.shell.title = next.title
  const surface = el('surface')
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
    if (surface && surface.dataset.screen !== next.screen) surface.dataset.screen = next.screen
    if (document.title !== next.title) document.title = next.title
    const key = next.screen + '|' + next.viewing + '|' + next.label
    if (key !== state.lastShellKey) {
      state.lastShellKey = key
      if (window.history && typeof window.history.pushState === 'function' && !state.suppressHistoryPush) {
        try {
          const histState = { redspineScreen: next.screen, viewing: next.viewing }
          if (!state.historyReady) { window.history.replaceState(histState, '', window.location.href); state.historyReady = true }
          else if (prevScreen !== next.screen) window.history.pushState(histState, '', '#' + encodeURIComponent(next.screen.toLowerCase()))
        } catch {}
      }
      if (typeof CustomEvent === 'function') {
        window.dispatchEvent(new CustomEvent('redspine:screenchange', {
          detail: { screen: next.screen, label: next.label, title: next.title, viewing: next.viewing, previous: prevScreen },
        }))
      }
    }
  } catch {}
}

function deliverApi(id, status, text) {
  state.apiInFlight = false
  if (typeof document !== 'undefined' && document.body) document.body.classList.toggle('is-offline', status === 0)
  if (!state.attached || !state.ui || state.ui.dead) return
  try { state.ui.apiDeliver(id, status, text) } catch (err) { fail(err); return }
  if (state.attached && state.ui && !state.ui.dead) state.send()
}

function uploadProblem(code, detail) { return JSON.stringify({ code, detail }) }

function syncFileLabel(input, labelId, empty) {
  const node = el(labelId)
  if (!node) return
  const selected = input?.files?.[0]
  node.textContent = selected ? `${selected.name} (${selected.size} bytes)` : empty
}

function resetFileInput(input, labelId, empty) {
  try { if (input) input.value = '' } catch {}
  syncFileLabel(input, labelId, empty)
}

async function runUpload(id, req) {
  const input = el('upload-file')
  const file = input?.files?.[0] ?? null
  if (!file) {
    if (input) { state.pendingUpload = { id, req }; try { input.value = ''; input.click(); return } catch {} state.pendingUpload = null }
    deliverApi(id, 0, uploadProblem('no_file', 'Choose a book file first')); return
  }
  if (!file.size) { deliverApi(id, 0, uploadProblem('empty_file', 'The selected file is empty')); return }
  if (file.size > 33554432) { deliverApi(id, 0, uploadProblem('too_large', 'File is larger than 32 MiB')); return }
  const csrfHeaders = {}
  if (typeof req?.csrf === 'string' && req.csrf) csrfHeaders['X-CSRF-Token'] = req.csrf
  try {
    let res = await fetch('/api/v1/uploads', {
      method: 'POST', credentials: 'same-origin', cache: 'no-store',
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
    const cancelled = () => { try { return !!(state.ui && typeof state.ui.uploadCancelled === 'function' && state.ui.uploadCancelled()) } catch { return false } }
    const reportProgress = (pct, phase) => { try { if (state.ui && typeof state.ui.uploadProgress === 'function') state.ui.uploadProgress(pct, phase) } catch {} }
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
        method: 'PUT', credentials: 'same-origin', cache: 'no-store',
        headers: { ...csrfHeaders, Accept: 'application/json', 'Content-Range': `bytes ${offset}-${end - 1}/${file.size}` },
        body: file.slice(offset, end),
      })
      text = await res.text()
      if (res.status !== 200) {
        try { await fetch(uploadPath, { method: 'DELETE', credentials: 'same-origin', cache: 'no-store', headers: { ...csrfHeaders, Accept: 'application/json' } }) } catch {}
        deliverApi(id, res.status, text); return
      }
      let chunk = null
      try { chunk = JSON.parse(text) } catch {}
      const next = chunk && typeof chunk.next_offset === 'number' && Number.isFinite(chunk.next_offset) ? chunk.next_offset : end
      if (!(next > offset) || next > file.size) { deliverApi(id, 0, uploadProblem('upload_stalled', 'Upload did not advance past offset ' + offset)); return }
      offset = next
      reportProgress(Math.max(1, Math.min(95, Math.round(offset * 95 / file.size))), 1)
      if (cancelled()) { await abortUpload(); return }
    }
    reportProgress(96, 3)
    const completeBody = typeof req?.body === 'string' ? req.body : ''
    const completeHeaders = { ...csrfHeaders, Accept: 'application/json' }
    if (completeBody) completeHeaders['Content-Type'] = 'application/json'
    res = await fetch(uploadPath + '/complete', {
      method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: completeHeaders, body: completeBody || undefined,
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
            const poll = await fetch(importPath, { method: 'GET', credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/json' } })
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
    if (res.ok) resetFileInput(input, 'upload-file-name', 'No file chosen')
    deliverApi(id, res.status, text)
  } catch (err) { deliverApi(id, 0, uploadProblem('network_error', 'Upload failed: ' + (err?.message || String(err)))) }
}

async function runCoverUpload(id, req) {
  const input = el('cover-file')
  const file = input?.files?.[0] ?? null
  if (!file) {
    if (input) { state.pendingCover = { id, req }; try { input.value = ''; input.click(); return } catch {} state.pendingCover = null }
    deliverApi(id, 0, uploadProblem('no_file', 'Choose a cover image first')); return
  }
  if (!file.size) { deliverApi(id, 0, uploadProblem('empty_file', 'The selected cover image is empty')); return }
  if (file.size > 2000000) { deliverApi(id, 0, uploadProblem('too_large', 'Cover image is larger than 2 MB')); return }
  const headers = { Accept: 'application/json', 'Content-Type': file.type || 'application/octet-stream' }
  if (typeof req?.csrf === 'string' && req.csrf) headers['X-CSRF-Token'] = req.csrf
  try {
    const res = await fetch(String(req.path || ''), { method: 'POST', credentials: 'same-origin', cache: 'no-store', headers, body: file })
    const bodyText = await res.text()
    if (res.ok) resetFileInput(input, 'cover-file-name', 'No image chosen')
    deliverApi(id, res.status, bodyText)
  } catch (err) { deliverApi(id, 0, uploadProblem('network_error', 'Cover upload failed: ' + (err?.message || String(err)))) }
}

function pumpApi() {
  if (!state.attached || !state.ui || state.ui.dead || state.apiInFlight) return
  let raw
  try { raw = state.ui.apiPoll() } catch (err) { fail(err); return }
  if (!raw) return
  let req
  try { req = JSON.parse(raw) } catch (err) { fail(new Error('Invalid API request envelope: ' + (err?.message || String(err)))); return }
  const method = String(req?.method || 'GET').toUpperCase()
  const path = typeof req?.path === 'string' ? req.path : ''
  const id = Number(req?.id)
  if (!Number.isSafeInteger(id) || !path.startsWith('/') || path.startsWith('//')) {
    try { state.ui.apiDeliver(req?.id ?? 0, 0, JSON.stringify({ code: 'bad_request', detail: 'Invalid API request' })) } catch {}
    return
  }
  state.apiInFlight = true
  if (method === 'UPLOAD') { runUpload(id, req); return }
  if (method === 'COVER_UPLOAD') { runCoverUpload(id, req); return }
  if (method === 'OFFLINE_PAGE') { deliverApi(id, 501, JSON.stringify({ code: 'unsupported_on_web', detail: 'Offline page storage is only available in the Android app.' })); return }
  if (method === 'DOWNLOAD') {
    try {
      const link = document.createElement('a')
      link.href = path; link.download = ''; link.rel = 'noopener'; link.style.display = 'none'
      document.body.appendChild(link); link.click(); link.remove()
      deliverApi(id, 200, '{}')
    } catch (err) { deliverApi(id, 0, JSON.stringify({ code: 'download_failed', detail: 'Could not start download: ' + (err?.message || String(err)) })) }
    return
  }
  const headers = { Accept: 'application/json' }
  const csrf = typeof req?.csrf === 'string' ? req.csrf : ''
  if (csrf) headers['X-CSRF-Token'] = csrf
  const init = { method, credentials: 'same-origin', headers, cache: 'no-store' }
  const body = typeof req?.body === 'string' ? req.body : ''
  if (body.length > 0 && method !== 'GET' && method !== 'HEAD') { headers['Content-Type'] = 'application/json'; init.body = body }
  const controller = typeof AbortController === 'function' ? new AbortController() : null
  const timeoutId = controller ? setTimeout(() => controller.abort(), 20000) : 0
  if (controller) init.signal = controller.signal
  fetch(path, init).then(async res => ({ status: res.status, text: await res.text() }))
    .catch(err => ({ status: 0, text: JSON.stringify({ code: 'network_error', detail: 'Network request failed: ' + (err?.message || String(err)) }) }))
    .then(({ status, text }) => { if (timeoutId) clearTimeout(timeoutId); deliverApi(id, status, text) })
}

function wireFileInputs() {
  const uploadFileInput = el('upload-file')
  if (uploadFileInput) {
    if (!uploadFileInput._redspineWired) {
      uploadFileInput._redspineWired = true
      uploadFileInput.addEventListener('change', () => {
        syncFileLabel(uploadFileInput, 'upload-file-name', 'No file chosen')
        if (state.pendingUpload) { const p = state.pendingUpload; state.pendingUpload = null; runUpload(p.id, p.req) }
      })
      uploadFileInput.addEventListener('cancel', () => {
        if (state.pendingUpload) { const p = state.pendingUpload; state.pendingUpload = null; deliverApi(p.id, 422, uploadProblem('no_file', 'No file selected')) }
      })
    }
    syncFileLabel(uploadFileInput, 'upload-file-name', 'No file chosen')
  }
  const coverFileInput = el('cover-file')
  if (coverFileInput) {
    if (!coverFileInput._redspineWired) {
      coverFileInput._redspineWired = true
      coverFileInput.addEventListener('change', () => {
        syncFileLabel(coverFileInput, 'cover-file-name', 'No image chosen')
        if (state.pendingCover) { const p = state.pendingCover; state.pendingCover = null; runCoverUpload(p.id, p.req) }
      })
      coverFileInput.addEventListener('cancel', () => {
        if (state.pendingCover) { const p = state.pendingCover; state.pendingCover = null; deliverApi(p.id, 422, uploadProblem('no_file', 'No image selected')) }
      })
    }
    syncFileLabel(coverFileInput, 'cover-file-name', 'No image chosen')
  }
}

function initPagePolish() {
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
    if (!nativelyFocusable && target.getAttribute?.('tabindex') == null) { target.setAttribute?.('tabindex', '-1'); temporaryTabIndex = true }
    try { target.focus({ preventScroll: true }) } catch { try { target.focus() } catch { return false } }
    if (temporaryTabIndex) {
      const remove = () => { target.removeAttribute?.('tabindex'); target.removeEventListener?.('blur', remove) }
      target.addEventListener?.('blur', remove, { once: true })
    }
    return true
  }
  const skipSelector = 'a.skip-link, a[data-skip-link], a[href="#surface"], a[href="#main"]'
  listen(document, 'click', e => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return
    const target = e.target
    const link = target && typeof target.closest === 'function' ? target.closest(skipSelector) : null
    if (!link) return
    let href = link.getAttribute('href') || ''
    if (link.hasAttribute('data-skip-link')) { const custom = (link.getAttribute('data-skip-link') || '').trim(); if (custom.startsWith('#')) href = custom }
    if (!href.startsWith('#')) return
    const node = document.getElementById(href.slice(1))
    if (!node) return
    e.preventDefault()
    try { node.scrollIntoView?.({ block: 'start', behavior: 'auto' }) } catch {}
    focusNode(node === el('access') || node === el('access-overlay') ? el('surface') : node)
  })
  const updateOnline = () => { if (document.body) document.body.classList.toggle('is-offline', typeof navigator !== 'undefined' && navigator.onLine === false) }
  updateOnline()
  listen(window, 'online', updateOnline)
  listen(window, 'offline', updateOnline)
  const bar = el('upload-bar'), bookInput = el('upload-file'), coverInput = el('cover-file')
  if (bar && (bookInput || coverInput)) {
    let dragDepth = 0
    const setDragging = on => { bar.classList.toggle('is-dragover', !!on); document.body?.classList.toggle('is-dragover', !!on) }
    const onDragEnter = e => { if (!e.dataTransfer) return; dragDepth++; e.preventDefault(); setDragging(true) }
    const onDragOver = e => { if (!e.dataTransfer) return; e.preventDefault(); try { e.dataTransfer.dropEffect = 'copy' } catch {}; setDragging(true) }
    const onDragLeave = () => { dragDepth = Math.max(0, dragDepth - 1); if (dragDepth === 0) setDragging(false) }
    const onDrop = e => {
      dragDepth = 0; setDragging(false)
      const files = e.dataTransfer?.files
      if (!files || !files.length) return
      e.preventDefault()
      const file = files[0]
      const looksImage = !!((file.type && file.type.startsWith('image/')) || /\.(png|jpe?g|webp)$/i.test(file.name || ''))
      const input = looksImage && coverInput ? coverInput : (bookInput || coverInput)
      if (!input) return
      try {
        if (typeof DataTransfer !== 'function') return
        const dt = new DataTransfer(); dt.items.add(file); input.files = dt.files
        input.dispatchEvent(new Event('change', { bubbles: true }))
      } catch {}
    }
    listen(document, 'dragenter', onDragEnter, true)
    listen(document, 'dragover', onDragOver, true)
    listen(document, 'dragleave', onDragLeave, true)
    listen(document, 'drop', onDrop, true)
    listen(bar, 'dragenter', onDragEnter)
    listen(bar, 'dragover', onDragOver)
    listen(bar, 'dragleave', onDragLeave)
    listen(bar, 'drop', onDrop)
  }
  const surface = el('surface')
  if (surface) {
    let cursorRaf = 0, lastX = 0, lastY = 0
    const applyCursor = () => {
      cursorRaf = 0
      const sr = surface.getBoundingClientRect()
      const px = lastX - sr.left, py = lastY - sr.top
      let cur = ''
      for (const n of surface.querySelectorAll('#access input, #access-overlay input')) {
        const r = n.getBoundingClientRect()
        if (r.width <= 0 || r.height <= 0) continue
        if (px >= r.left - sr.left && py >= r.top - sr.top && px <= r.left - sr.left + r.width && py <= r.top - sr.top + r.height) { cur = 'text'; break }
      }
      if (!cur) {
        for (const n of surface.querySelectorAll('#access button, #access-overlay button, #covers a, #covers button')) {
          const r = n.getBoundingClientRect()
          if (r.width <= 0 || r.height <= 0) continue
          if (px >= r.left - sr.left && py >= r.top - sr.top && px <= r.left - sr.left + r.width && py <= r.top - sr.top + r.height) { cur = 'pointer'; break }
        }
      }
      if (surface.style.cursor !== cur) surface.style.cursor = cur
      for (const c of surface.querySelectorAll('canvas')) if (c.style.cursor !== cur) c.style.cursor = cur
    }
    listen(surface, 'pointermove', e => { lastX = e.clientX; lastY = e.clientY; if (!cursorRaf) cursorRaf = requestAnimationFrame(applyCursor) }, { passive: true })
    listen(surface, 'pointerleave', () => { if (cursorRaf) { cancelAnimationFrame(cursorRaf); cursorRaf = 0 } surface.style.cursor = '' })
    cleanups.push(() => { if (cursorRaf) cancelAnimationFrame(cursorRaf) })
  }
  return { cleanup() { while (cleanups.length) { try { cleanups.pop()() } catch {} } } }
}

function onPopState() {
  if (!state.attached || !state.ui || state.ui.dead) return
  state.suppressHistoryPush = true
  state.send(EV.key, 0, 27)
  setTimeout(() => { state.suppressHistoryPush = false }, 120)
}

function onKeyDown(e) {
  if (!state.attached || !state.ui || state.ui.dead) return
  if (!e.defaultPrevented && !e.isComposing && (e.metaKey || e.ctrlKey) && !e.altKey && !e.shiftKey
      && typeof e.key === 'string' && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    if (!e.repeat) state.send(EV.key, 1, 107)
  }
}

globalThis.__redspineHost = {
  attach({ ui, send }) {
    state.ui = ui
    state.send = send
    state.attached = true
    state.apiInFlight = false
    ensureCoverLayer()
    wireFileInputs()
    try { state.polish = initPagePolish() } catch { state.polish = null }
    window.addEventListener('popstate', onPopState)
    window.addEventListener('keydown', onKeyDown)
    setText('status', 'Connected')
    const statusEl = el('status')
    if (statusEl && statusEl.dataset) statusEl.dataset.state = 'connected'
    pumpApi()
  },
  frame(frame) {
    if (!state.attached || !state.ui) return
    mirrorScreenText(frame)
    refreshCoverMap()
    syncCovers(frame)
    applyShellState(frame)
    pumpApi()
  },
  detach() {
    state.attached = false
    state.ui = null
    state.send = null
    window.removeEventListener('popstate', onPopState)
    window.removeEventListener('keydown', onKeyDown)
    try { state.polish?.cleanup() } catch {}
    state.polish = null
    for (const img of state.coverImgs.values()) img.remove()
    state.coverImgs.clear()
    state.coverMap = new Map()
    state.coverMapRaw = null
    state.lastScreenText = ''
    state.shell = { screen: 'unknown', viewing: '', label: '', title: DEFAULT_DOCUMENT_TITLE }
    state.lastShellKey = ''
    state.historyReady = false
  },
}

