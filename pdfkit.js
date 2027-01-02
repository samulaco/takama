// Reads and marks PDFs for pages.py through macOS's PDFKit, and prints one line of JSON.
// Usage: osascript -l JavaScript pdfkit.js <op> <pdf> ...
// Places on a page are fractions of it as the owner sees it, from the top left.
ObjC.import('Quartz')
ObjC.import('AppKit')

const CROP = $.kPDFDisplayBoxCropBox
const hex = (s, alpha) => $.NSColor.colorWithSRGBRedGreenBlueAlpha(...[1, 3, 5].map(i => parseInt(s.slice(i, i + 2), 16) / 255), alpha)

// A place on the page as a PDF point, whatever the page's rotation.
function spot(page, u, v) {
  const b = page.boundsForBox(CROP), w = b.size.width, h = b.size.height, turn = ((Number(page.rotation) % 360) + 360) % 360
  const [x, y] = turn === 90 ? [v * w, u * h] : turn === 180 ? [(1 - u) * w, v * h] : turn === 270 ? [(1 - v) * w, (1 - u) * h] : [u * w, (1 - v) * h]
  return [b.origin.x + x, b.origin.y + y]
}
function area(page, [u, v, w, h]) {
  const [x1, y1] = spot(page, u, v), [x2, y2] = spot(page, u + w, v + h)
  return $.NSMakeRect(Math.min(x1, x2), Math.min(y1, y2), Math.abs(x2 - x1), Math.abs(y2 - y1))
}
function open(path) {
  const doc = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(path))
  if (doc.isNil() || doc.isLocked) throw new Error('unreadable')
  return doc
}
function shape(page) {
  const b = page.boundsForBox(CROP), side = Number(page.rotation) % 180 !== 0
  return {w: side ? b.size.height : b.size.width, h: side ? b.size.width : b.size.height, rotated: Number(page.rotation) % 360 !== 0}
}
function font(name, size) {
  const found = name ? $.NSFont.fontWithNameSize(name, size) : $()
  return found.isNil() ? $.NSFont.fontWithNameSize('Helvetica', size) : found
}
function add(page, type, rect) {
  const note = $.PDFAnnotation.alloc.initWithBoundsForTypeWithProperties(rect, type, $())
  note.userName = $('Robin')
  page.addAnnotation(note)
  return note
}
function border(note, width) {
  const line = $.PDFBorder.alloc.init
  line.lineWidth = width
  note.border = line
}

const draw = {
  pen(page, m) {
    const at = m.points.map(([u, v]) => spot(page, u, v)), xs = at.map(p => p[0]), ys = at.map(p => p[1])
    const x = Math.min(...xs) - m.width, y = Math.min(...ys) - m.width
    const note = add(page, $.PDFAnnotationSubtypeInk, $.NSMakeRect(x, y, Math.max(...xs) - x + m.width, Math.max(...ys) - y + m.width))
    const path = $.NSBezierPath.bezierPath
    at.forEach(([px, py], i) => i ? path.lineToPoint($.NSMakePoint(px - x, py - y)) : path.moveToPoint($.NSMakePoint(px - x, py - y)))
    note.color = hex(m.color, 1)
    border(note, m.width)
    note.addBezierPath(path)
  },
  highlight(page, m) {
    const note = add(page, $.PDFAnnotationSubtypeSquare, area(page, m.rect))
    note.color = hex(m.color, 0)
    note.interiorColor = hex(m.color, .34)
    border(note, 0)
    if (m.text) note.contents = $(m.text)
  },
  words(page, m, paper) {
    const face = font(m.font, m.size), at = area(page, m.rect), ruler = $.NSTextFieldCell.alloc.initTextCell($(m.text))
    ruler.font = face
    ruler.wraps = true
    const need = ruler.cellSizeForBounds($.NSMakeRect(0, 0, at.size.width, 1e5)).height + 9
    const more = Math.max(0, need - at.size.height)
    const note = add(page, $.PDFAnnotationSubtypeFreeText, $.NSMakeRect(at.origin.x, at.origin.y - more, at.size.width, at.size.height + more))
    note.contents = $(m.text)
    note.font = face
    note.fontColor = hex(m.color, 1)
    note.color = hex(m.paper, paper)
    border(note, 0)
  },
  note(page, m) { draw.words(page, m, .94) },
  retype(page, m) {
    const cover = add(page, $.PDFAnnotationSubtypeSquare, area(page, m.rect))
    cover.color = cover.interiorColor = hex(m.paper, 1)
    border(cover, 0)
    draw.words(page, m, 0)
  }
}

const ops = {
  info(path) {
    const doc = open(path), n = Number(doc.pageCount), pages = []
    for (let i = 0; i < n; i++) pages.push(shape(doc.pageAtIndex(i)))
    return {pages}
  },
  page(path, index, width, out) {
    const page = open(path).pageAtIndex(Number(index)), s = shape(page), w = Number(width)
    const image = page.thumbnailOfSizeForBox($.NSMakeSize(w, w * s.h / s.w), CROP)
    const bits = $.NSBitmapImageRep.imageRepWithData(image.TIFFRepresentation)
    bits.representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $()).writeToFileAtomically(out, true)
    return {}
  },
  words(path, index, rect) {
    const page = open(path).pageAtIndex(Number(index)), found = page.selectionForRect(area(page, JSON.parse(rect)))
    if (found.isNil()) return {text: ''}
    const b = found.boundsForPage(page), c = page.boundsForBox(CROP), pad = 2.5
    const out = {text: ObjC.unwrap(found.string) || ''}
    if (!shape(page).rotated) out.rect = [(b.origin.x - c.origin.x - pad) / c.size.width, 1 - (b.origin.y - c.origin.y + b.size.height + pad) / c.size.height,
      (b.size.width + 2 * pad) / c.size.width, (b.size.height + 2 * pad) / c.size.height]
    const styled = found.attributedString
    if (out.text && !styled.isNil() && Number(styled.length) > 0) {
      const face = styled.attributesAtIndexEffectiveRange(0, null).objectForKey('NSFont')
      if (!face.isNil()) Object.assign(out, {font: ObjC.unwrap(face.fontName), size: Number(face.pointSize)})
    }
    return out
  },
  mark(path, marksFile, out) {
    const doc = open(path)
    const marks = JSON.parse(ObjC.unwrap($.NSString.stringWithContentsOfFileEncodingError(marksFile, $.NSUTF8StringEncoding, null)))
    for (const m of marks) draw[m.kind](doc.pageAtIndex(m.page), m)
    if (!doc.writeToFile(out)) throw new Error('unwritten')
    return {}
  }
}

function run([op, ...args]) {
  try { return JSON.stringify(ops[op](...args)) } catch (err) { return JSON.stringify({error: String(err.message || err)}) }
}
