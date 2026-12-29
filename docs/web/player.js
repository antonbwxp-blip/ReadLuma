const audio = document.querySelector('audio')
const play = document.querySelector('#play')
const seek = document.querySelector('input')
const time = document.querySelector('#time')
const words = document.querySelector('#words')
const statusLine = document.querySelector('#status')
const voices = document.querySelectorAll('[data-name]')
const themes = document.querySelectorAll('[data-theme]')
let voice = 'Bella'
let frame
const tokens = words.textContent.trim().split(/\s+/)
words.replaceChildren()
const spans = tokens.map((text,i) => {
  const span = document.createElement('span')
  span.textContent = text
  if (i) words.append(' ')
  words.append(span)
  return span
})

function render() {
  const {starts, stops} = clips[voice]
  const ms = audio.currentTime * 1000
  const progress = audio.duration ? audio.currentTime / audio.duration : 0
  seek.value = Math.round(progress * 1000)
  seek.style.setProperty('--at', progress * 100 + '%')
  time.textContent = '0:' + String(Math.floor(audio.currentTime)).padStart(2,'0')
  seek.setAttribute('aria-valuetext', time.textContent)
  spans.forEach((word, i) => {
    const state = ms < starts[i] ? '' : ms < stops[i] ? 'current' : 'read'
    if (word.className !== state) word.className = state
  })
}

function update() {
  cancelAnimationFrame(frame)
  render()
  if (!audio.paused) frame = requestAnimationFrame(update)
}

function stateChanged() {
  play.classList.toggle('playing', !audio.paused)
  play.setAttribute('aria-label', (audio.paused ? 'Play ' : 'Pause ') + voice + ' sample')
  update()
}

async function listen() {
  statusLine.textContent = 'Listen to a sample'
  try {
    await audio.play()
  } catch (error) {
    if (error.name !== 'AbortError') statusLine.textContent = 'Audio unavailable. Try again.'
  }
}

play.onclick = () => audio.paused ? listen() : audio.pause()
audio.onplay = audio.onpause = audio.onended = stateChanged
audio.onloadedmetadata = audio.onseeked = render
seek.oninput = () => {
  if (audio.duration) audio.currentTime = audio.duration * Number(seek.value) / 1000
  render()
}
voices.forEach(button => {
  button.onclick = () => {
    voices.forEach(item => item.setAttribute('aria-pressed', String(item === button)))
    voice = button.dataset.name
    audio.src = 'web/' + voice + '.wav'
    stateChanged()
    listen()
  }
})
themes.forEach(button => {
  button.onclick = () => {
    themes.forEach(item => item.setAttribute('aria-pressed', String(item === button)))
    const preview = document.querySelector('#preview')
    preview.src = button.dataset.theme + '.png'
    preview.alt = 'ReadLuma showing word highlighting in the ' + button.textContent + ' theme'
  }
})
stateChanged()
audio.controls = false
document.querySelector('.player').hidden = false
document.querySelector('.voices').hidden = false
