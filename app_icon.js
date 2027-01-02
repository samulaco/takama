// Puts Aki's logo on a launcher, so Finder and the Dock show it. It changes only the file's icon.
// From this folder, and again after the logo changes:
//   osascript -l JavaScript app_icon.js "$HOME/Desktop/TAKAMA Aki.command"
ObjC.import('AppKit')
const SMALL = 32 // pixels

function drawing(folder, name) {
  const image = $.NSImage.alloc.initWithContentsOfFile(folder + '/ui/assets/' + name)
  if (image.isNil()) throw new Error('Can’t read ui/assets/' + name)
  return image
}
function picture(image, pixels, points) {
  const rep = $.NSBitmapImageRep.alloc.initWithBitmapDataPlanesPixelsWidePixelsHighBitsPerSampleSamplesPerPixelHasAlphaIsPlanarColorSpaceNameBytesPerRowBitsPerPixel(
    null, pixels, pixels, 8, 4, true, false, $.NSDeviceRGBColorSpace, 0, 0)
  $.NSGraphicsContext.saveGraphicsState
  $.NSGraphicsContext.setCurrentContext($.NSGraphicsContext.graphicsContextWithBitmapImageRep(rep))
  image.drawInRect($.NSMakeRect(0, 0, pixels, pixels))
  $.NSGraphicsContext.restoreGraphicsState
  rep.setSize($.NSMakeSize(points, points))
  return rep
}
function run(files) {
  if (!files.length) throw new Error('Name the launcher that gets the icon')
  const folder = ObjC.unwrap($.NSFileManager.defaultManager.currentDirectoryPath)
  const small = drawing(folder, 'aki.svg'), large = drawing(folder, 'aki-app.svg')
  const icon = $.NSImage.alloc.initWithSize($.NSMakeSize(512, 512))
  for (const points of [16, 32, 128, 256, 512])
    for (const scale of [1, 2])
      icon.addRepresentation(picture(points * scale <= SMALL ? small : large, points * scale, points))
  for (const file of files)
    if (!$.NSWorkspace.sharedWorkspace.setIconForFileOptions(icon, file, 0)) throw new Error('Can’t set the icon of ' + file)
  return 'Icon set: ' + files.join(', ')
}
