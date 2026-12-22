-- Island v2: smooth expand on hover, popups on track/volume change, album colors
local p, target = 0, 0
local hover, popUntil, volUntil = false, 0, 0
local av = 0
local aj, jUntil, jState, jText = 0, 0, 'idle', ''
local lastTitle, lastVol = nil, nil
local clock = 0
local CW, CH, CR = 380, 40, 20
local EW, EH, ER = 580, 186, 34
local CX, TOP = 320, 8

local function ease(t) return t < 0.5 and 4 * t * t * t or 1 - (-2 * t + 2) ^ 3 / 2 end
local function lerp(a, b, t) return a + (b - a) * t end

function Initialize()
  CX = tonumber(SKIN:GetVariable('CX')) or 320
  local px = tonumber(SKIN:ReplaceVariables('#PSCREENAREAX#')) or 0
  local py = tonumber(SKIN:ReplaceVariables('#PSCREENAREAY#')) or 0
  local pw = tonumber(SKIN:ReplaceVariables('#PSCREENAREAWIDTH#')) or 1920
  SKIN:Bang('!Move', math.floor(px + pw / 2 - CX), math.floor(py + 34))  -- just under the top bar
  SKIN:Bang('!ZPos', SKIN:GetVariable('OnTop') == '1' and '2' or '-2')
end

-- called by Jarvis (Nova) through Rainmeter.exe: Jarvis('listening'|'thinking'|'speaking'|'idle', text)
function Jarvis(state, text)
  jState = state or 'idle'
  jText = text or ''
  if jState == 'idle' then
    jUntil = clock + 60 -- linger 2 s after it finishes
  else
    jUntil = clock + 100000
  end
  local label = ({listening = 'Listening...', thinking = 'Thinking...', speaking = 'Jarvis'})[jState] or 'Jarvis'
  if jText ~= '' and jState ~= 'listening' then
    if jState == 'thinking' then label = '"' .. jText .. '"' else label = jText end
  end
  SKIN:Bang('!SetOption', 'JText', 'Text', label)
end

function Hover(on)
  hover = on
end

local function setv(k, v) SKIN:Bang('!SetVariable', k, v) end

-- pick the most colorful of the album colors
local function rgb(s)
  local r, g, b = (s or ''):match('(%d+),(%d+),(%d+)')
  return tonumber(r), tonumber(g), tonumber(b)
end

function PickSongColor()
  local best, bestScore = nil, -1
  for _, n in ipairs({'mColBG1', 'mColFG1', 'mColBG2', 'mColFG2'}) do
    local m = SKIN:GetMeasure(n)
    if m then
      local r, g, b = rgb(m:GetStringValue())
      if r then
        local mx, mn = math.max(r, g, b), math.min(r, g, b)
        local sat = mx == 0 and 0 or (mx - mn) / mx
        local score = sat * 0.7 + (mx / 255) * 0.3
        if mx > 40 and score > bestScore then best, bestScore = {r, g, b}, score end
      end
    end
  end
  if best then
    -- lift dark colors so they glow
    local mx = math.max(best[1], best[2], best[3])
    local k = mx < 170 and 170 / mx or 1
    for i = 1, 3 do best[i] = math.min(255, math.floor(best[i] * k)) end
    setv('SongColor', best[1] .. ',' .. best[2] .. ',' .. best[3])
  end
end

function Update()
  clock = clock + 1
  local tm = os.clock()
  -- track change popup
  local titleM = SKIN:GetMeasure('mTitle')
  local title = titleM and titleM:GetStringValue() or ''
  if lastTitle ~= nil and title ~= lastTitle and title ~= '' then
    popUntil = clock + 110 -- ~3.6s at 33ms
  end
  lastTitle = title
  -- volume popup
  local volM = SKIN:GetMeasure('mVol')
  local vol = volM and volM:GetValue() or 0
  if lastVol ~= nil and math.abs(vol - lastVol) >= 1 then volUntil = clock + 50 end
  lastVol = vol

  target = ((hover or clock < popUntil) and aj < 0.1) and 1 or 0
  local speed = 0.14
  if target > p then p = math.min(1, p + speed) else p = math.max(0, p - speed) end
  local e = ease(p)

  local volOn = (clock < volUntil and e < 0.5) and 1 or 0
  av = av + ((volOn == 1 and 1 or 0) - av) * 0.3
  local jOn = (clock < jUntil) and 1 or 0
  aj = aj + (jOn - aj) * 0.25
  local cw = CW + 60 * av + 120 * aj
  -- pulsing ring while listening
  local pulse = 0.5 + 0.5 * math.sin(clock * 0.25)
  setv('AJ', math.floor(255 * aj * math.max(0, 1 - e * 2)))
  setv('AJG', math.floor((jState == 'listening' and (90 + 120 * pulse) or 110) * aj))

  local w = lerp(cw, EW, e)
  local h = lerp(CH, EH, e)
  local r = lerp(CR, ER, e)
  setv('W', string.format('%.1f', w))
  setv('H', string.format('%.1f', h))
  setv('R', string.format('%.1f', r))
  setv('X0', string.format('%.1f', CX - w / 2))
  setv('Y0', TOP)
  setv('AC', math.floor(255 * math.max(0, 1 - e * 2.2) * (1 - av) * (1 - aj)))
  setv('AV', math.floor(255 * av * (1 - aj) * math.max(0, 1 - e * 2)))
  setv('AE', math.floor(255 * math.max(0, (e - 0.45) / 0.55)))
  setv('VolPct', math.floor(vol))
  setv('AC4', math.floor(255 * math.max(0, 1 - e * 2.2) * (1 - av) / 4))
  setv('AV4', math.floor(255 * av * math.max(0, 1 - e * 2) / 4))
  setv('AE4', math.floor(255 * math.max(0, (e - 0.45) / 0.55) / 4))
  return e
end
