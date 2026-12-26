/** Resolve theme tokens to sRGB for renderers that cannot parse OKLCH or CSS variables. */
export function cssColor(variableName: string): string {
  const colorValue = getComputedStyle(document.body).getPropertyValue(variableName).trim()
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = 1
  const context = canvas.getContext('2d')
  if (!context) throw new Error('Color conversion requires a 2D canvas context')
  context.fillStyle = colorValue
  context.fillRect(0, 0, 1, 1)
  const [red, green, blue, alpha] = context.getImageData(0, 0, 1, 1).data
  return `rgba(${red}, ${green}, ${blue}, ${Number(((alpha ?? 255) / 255).toFixed(3))})`
}
