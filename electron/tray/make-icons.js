'use strict'
// Draws the tray / menu-bar icons and the Windows taskbar overlays from the
// app's own logo (electron/build/icon.png) — no image library, Node's zlib
// only. The PNGs it writes beside it are committed; run it again after the
// logo changes:
//
//   node electron/tray/make-icons.js
//
// electron/test/presence.test.js decodes every committed PNG and compares its
// pixels with what this script draws now, so a logo change that forgets to
// re-run it fails the tests.
//
//   tray.png  tray@1.5x.png  tray@2x.png        Windows / Linux: the app tile
//   tray-dot.png …                               … with the gold needs-you dot
//   trayTemplate.png  trayTemplate@2x.png        macOS: the flock as a template
//   trayDotTemplate.png  trayDotTemplate@2x.png  (black + alpha; the menu bar
//                                                recolours it) with the dot
//   overlay-1.png … overlay-9.png, overlay-9plus.png (+ @2x)
//                                                Windows taskbar overlay: the
//                                                needs-you count on a gold disc
//
// Gold and ink are the web UI's attention tone (frontend/src/styles/
// tokens.css --tone-attention / --tone-attention-ink).

const fs = require('fs')
const path = require('path')
const zlib = require('zlib')

const SOURCE = path.join(__dirname, '..', 'build', 'icon.png')
const GOLD = [0xff, 0xd7, 0x00]
const INK = [0x1a, 0x1a, 0x1a]

// --- PNG in and out (8-bit RGBA, non-interlaced) -------------------------------

const CRC_TABLE = (() => {
  const t = new Uint32Array(256)
  for (let n = 0; n < 256; n++) {
    let c = n
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1
    t[n] = c >>> 0
  }
  return t
})()

function crc32 (buf) {
  let c = 0xffffffff
  for (let i = 0; i < buf.length; i++) c = CRC_TABLE[(c ^ buf[i]) & 0xff] ^ (c >>> 8)
  return (c ^ 0xffffffff) >>> 0
}

function chunk (type, data) {
  const len = Buffer.alloc(4)
  len.writeUInt32BE(data.length)
  const td = Buffer.concat([Buffer.from(type, 'ascii'), data])
  const crc = Buffer.alloc(4)
  crc.writeUInt32BE(crc32(td))
  return Buffer.concat([len, td, crc])
}

// { width, height, data: Uint8Array RGBA } -> PNG bytes.
function encodePng (img) {
  const { width, height, data } = img
  const ihdr = Buffer.alloc(13)
  ihdr.writeUInt32BE(width, 0)
  ihdr.writeUInt32BE(height, 4)
  ihdr[8] = 8; ihdr[9] = 6; ihdr[10] = 0; ihdr[11] = 0; ihdr[12] = 0
  const raw = Buffer.alloc(height * (width * 4 + 1))
  for (let y = 0; y < height; y++) {
    raw[y * (width * 4 + 1)] = 0
    Buffer.from(data.buffer, data.byteOffset + y * width * 4, width * 4).copy(raw, y * (width * 4 + 1) + 1)
  }
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk('IHDR', ihdr),
    chunk('IDAT', zlib.deflateSync(raw, { level: 9 })),
    chunk('IEND', Buffer.alloc(0)),
  ])
}

function paeth (a, b, c) {
  const p = a + b - c
  const pa = Math.abs(p - a); const pb = Math.abs(p - b); const pc = Math.abs(p - c)
  return pa <= pb && pa <= pc ? a : pb <= pc ? b : c
}

// PNG bytes (8-bit RGBA, non-interlaced: what this script writes and what
// build/icon.png is) -> { width, height, data }.
function decodePng (buf) {
  let o = 8
  let ihdr = null
  const idat = []
  while (o < buf.length) {
    const n = buf.readUInt32BE(o)
    const type = buf.toString('ascii', o + 4, o + 8)
    const d = buf.subarray(o + 8, o + 8 + n)
    if (type === 'IHDR') ihdr = d
    else if (type === 'IDAT') idat.push(d)
    o += 12 + n
  }
  if (!ihdr) throw new Error('not a PNG')
  const width = ihdr.readUInt32BE(0); const height = ihdr.readUInt32BE(4)
  if (ihdr[8] !== 8 || ihdr[9] !== 6 || ihdr[12] !== 0) throw new Error('only 8-bit RGBA, non-interlaced PNGs')
  const raw = zlib.inflateSync(Buffer.concat(idat))
  const stride = width * 4
  const data = new Uint8Array(width * height * 4)
  for (let y = 0; y < height; y++) {
    const f = raw[y * (stride + 1)]
    const src = y * (stride + 1) + 1
    for (let x = 0; x < stride; x++) {
      const a = x >= 4 ? data[y * stride + x - 4] : 0
      const b = y > 0 ? data[(y - 1) * stride + x] : 0
      const c = x >= 4 && y > 0 ? data[(y - 1) * stride + x - 4] : 0
      const v = raw[src + x]
      data[y * stride + x] = (f === 0 ? v : f === 1 ? v + a : f === 2 ? v + b
        : f === 3 ? v + ((a + b) >> 1) : v + paeth(a, b, c)) & 0xff
    }
  }
  return { width, height, data }
}

// --- Drawing -------------------------------------------------------------------

// Float RGBA, premultiplied: [r, g, b, a] per pixel, 0..1.
function blank (size) { return { size, px: new Float64Array(size * size * 4) } }

// Area-average `src` (decoded, straight alpha) over the box [sx, sy, sw, sh]
// into a size×size premultiplied canvas, inset by `pad` pixels.
function resample (src, box, size, pad) {
  const out = blank(size)
  const inner = size - 2 * pad
  const scale = box.w / inner
  for (let y = 0; y < inner; y++) {
    for (let x = 0; x < inner; x++) {
      const x0 = box.x + x * scale; const x1 = x0 + scale
      const y0 = box.y + y * scale; const y1 = y0 + scale
      const acc = [0, 0, 0, 0]
      let wsum = 0
      for (let sy = Math.floor(y0); sy < Math.ceil(y1); sy++) {
        const wy = Math.min(y1, sy + 1) - Math.max(y0, sy)
        for (let sx = Math.floor(x0); sx < Math.ceil(x1); sx++) {
          const wx = Math.min(x1, sx + 1) - Math.max(x0, sx)
          const w = wx * wy
          let r = 0; let g = 0; let b = 0; let a = 0
          if (sx >= 0 && sy >= 0 && sx < src.width && sy < src.height) {
            const i = (sy * src.width + sx) * 4
            a = src.data[i + 3] / 255
            r = src.data[i] / 255 * a; g = src.data[i + 1] / 255 * a; b = src.data[i + 2] / 255 * a
          }
          acc[0] += r * w; acc[1] += g * w; acc[2] += b * w; acc[3] += a * w
          wsum += w
        }
      }
      const j = ((y + pad) * size + x + pad) * 4
      for (let k = 0; k < 4; k++) out.px[j + k] = acc[k] / wsum
    }
  }
  return out
}

// The share of pixel (x, y) inside the disc (cx, cy, r), 8×8 supersampled.
function discCover (x, y, cx, cy, r) {
  let hit = 0
  for (let sy = 0; sy < 8; sy++) {
    for (let sx = 0; sx < 8; sx++) {
      const dx = x + (sx + 0.5) / 8 - cx; const dy = y + (sy + 0.5) / 8 - cy
      if (dx * dx + dy * dy <= r * r) hit++
    }
  }
  return hit / 64
}

// Paint `rgb` over the canvas where `cover(x, y)` (0..1) says.
function paint (cv, rgb, cover) {
  for (let y = 0; y < cv.size; y++) {
    for (let x = 0; x < cv.size; x++) {
      const c = cover(x, y)
      if (c <= 0) continue
      const j = (y * cv.size + x) * 4
      for (let k = 0; k < 3; k++) cv.px[j + k] = rgb[k] / 255 * c + cv.px[j + k] * (1 - c)
      cv.px[j + 3] = c + cv.px[j + 3] * (1 - c)
    }
  }
}

// Clear the canvas where `cover` says (a gap that sets the dot apart).
function knock (cv, cover) {
  for (let y = 0; y < cv.size; y++) {
    for (let x = 0; x < cv.size; x++) {
      const c = cover(x, y)
      if (c <= 0) continue
      const j = (y * cv.size + x) * 4
      for (let k = 0; k < 4; k++) cv.px[j + k] *= 1 - c
    }
  }
}

function toImage (cv) {
  const data = new Uint8Array(cv.size * cv.size * 4)
  for (let i = 0; i < cv.size * cv.size; i++) {
    const a = cv.px[i * 4 + 3]
    for (let k = 0; k < 3; k++) data[i * 4 + k] = a > 0 ? Math.round(Math.min(1, cv.px[i * 4 + k] / a) * 255) : 0
    data[i * 4 + 3] = Math.round(a * 255)
  }
  return { width: cv.size, height: cv.size, data }
}

// The logo as a template: black, alpha from how dark each pixel is (the white
// tile drops out, the flock stays).
function silhouette (src) {
  const data = new Uint8Array(src.data.length)
  for (let i = 0; i < src.width * src.height; i++) {
    const r = src.data[i * 4]; const g = src.data[i * 4 + 1]; const b = src.data[i * 4 + 2]
    const lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255
    data[i * 4 + 3] = Math.round(src.data[i * 4 + 3] * (1 - lum))
  }
  return { width: src.width, height: src.height, data }
}

// The square box around everything at least `min` opaque.
function contentBox (img, min) {
  let x0 = img.width; let y0 = img.height; let x1 = -1; let y1 = -1
  for (let y = 0; y < img.height; y++) {
    for (let x = 0; x < img.width; x++) {
      if (img.data[(y * img.width + x) * 4 + 3] < min) continue
      if (x < x0) x0 = x
      if (x > x1) x1 = x
      if (y < y0) y0 = y
      if (y > y1) y1 = y
    }
  }
  const w = Math.max(x1 - x0 + 1, y1 - y0 + 1)
  return { x: Math.round((x0 + x1 + 1 - w) / 2), y: Math.round((y0 + y1 + 1 - w) / 2), w }
}

// The needs-you dot, top-right: gold with an ink ring (the colour icons), or
// black with a clear gap round it (the template).
function addDot (cv, template) {
  const s = cv.size
  const r = s * 0.19
  const cx = s - r - s * 0.04; const cy = r + s * 0.04
  const ring = Math.max(1, s / 16)
  if (template) {
    knock(cv, (x, y) => discCover(x, y, cx, cy, r + ring))
    paint(cv, [0, 0, 0], (x, y) => discCover(x, y, cx, cy, r))
  } else {
    paint(cv, INK, (x, y) => discCover(x, y, cx, cy, r + ring))
    paint(cv, GOLD, (x, y) => discCover(x, y, cx, cy, r))
  }
}

// 5×7 glyphs for the overlay count.
const GLYPHS = {
  1: ['..#..', '.##..', '..#..', '..#..', '..#..', '..#..', '.###.'],
  2: ['.###.', '#...#', '....#', '...#.', '..#..', '.#...', '#####'],
  3: ['#####', '...#.', '..#..', '...#.', '....#', '#...#', '.###.'],
  4: ['...#.', '..##.', '.#.#.', '#..#.', '#####', '...#.', '...#.'],
  5: ['#####', '#....', '####.', '....#', '....#', '#...#', '.###.'],
  6: ['..##.', '.#...', '#....', '####.', '#...#', '#...#', '.###.'],
  7: ['#####', '....#', '...#.', '..#..', '.#...', '.#...', '.#...'],
  8: ['.###.', '#...#', '#...#', '.###.', '#...#', '#...#', '.###.'],
  9: ['.###.', '#...#', '#...#', '.####', '....#', '...#.', '.##..'],
  '+': ['.....', '..#..', '..#..', '#####', '..#..', '..#..', '.....'],
}

function overlay (text, size) {
  const cv = blank(size)
  const c = size / 2
  paint(cv, INK, (x, y) => discCover(x, y, c, c, c))
  paint(cv, GOLD, (x, y) => discCover(x, y, c, c, c - Math.max(1, size / 16)))
  const k = size / 16                       // glyph pixel size: 1 at 16 px, 2 at 32
  const chars = String(text).split('')
  const w = (chars.length * 5 + (chars.length - 1)) * k
  const left = Math.round((size - w) / 2); const top = Math.round((size - 7 * k) / 2)
  chars.forEach((ch, n) => {
    const g = GLYPHS[ch]
    const gx = left + n * 6 * k
    paint(cv, INK, (x, y) => {
      const col = Math.floor((x - gx) / k); const row = Math.floor((y - top) / k)
      return row >= 0 && row < 7 && col >= 0 && col < 5 && g[row][col] === '#' ? 1 : 0
    })
  })
  return toImage(cv)
}

// Every icon: file name -> { width, height, data }.
function render (src) {
  const out = {}
  const tile = { x: 0, y: 0, w: src.width }
  const sizes = [['', 16], ['@1.5x', 24], ['@2x', 32]]
  for (const [suffix, s] of sizes) {
    out['tray' + suffix + '.png'] = toImage(resample(src, tile, s, 0))
    const dot = resample(src, tile, s, 0)
    addDot(dot, false)
    out['tray-dot' + suffix + '.png'] = toImage(dot)
  }
  const sil = silhouette(src)
  const box = contentBox(sil, 32)
  for (const [suffix, s] of [['', 16], ['@2x', 32]]) {
    out['trayTemplate' + suffix + '.png'] = toImage(resample(sil, box, s, s / 16))
    const dot = resample(sil, box, s, s / 16)
    addDot(dot, true)
    out['trayDotTemplate' + suffix + '.png'] = toImage(dot)
  }
  for (const n of ['1', '2', '3', '4', '5', '6', '7', '8', '9', '9plus']) {
    const text = n === '9plus' ? '9+' : n
    out['overlay-' + n + '.png'] = overlay(text, 16)
    out['overlay-' + n + '@2x.png'] = overlay(text, 32)
  }
  return out
}

function renderFromSource () {
  return render(decodePng(fs.readFileSync(SOURCE)))
}

module.exports = { encodePng, decodePng, render, renderFromSource }

if (require.main === module) {
  const icons = renderFromSource()
  for (const [name, img] of Object.entries(icons)) {
    fs.writeFileSync(path.join(__dirname, name), encodePng(img))
  }
  console.log('wrote', Object.keys(icons).length, 'icons to', __dirname)
}
