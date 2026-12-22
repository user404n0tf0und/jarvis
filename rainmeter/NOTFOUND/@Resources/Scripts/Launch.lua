-- NOTFOUND Launch card: Jarvis calls Start('Title') when it opens something.
-- Frame based: Update=25 ms. Idle costs nothing (meters only redraw while active).
local F = 0.025
local st = {active = false, phase = 'idle', f0 = 0, f = 0, title = ''}
local accent

local function sv(k, v) SKIN:Bang('!SetVariable', k, tostring(v)) end
local function c01(x) if x < 0 then return 0 elseif x > 1 then return 1 end return x end
local function outCubic(x) return 1 - (1 - x) ^ 3 end
local function outBack(x) local c1 = 1.70158; return 1 + (c1 + 1) * (x - 1) ^ 3 + c1 * (x - 1) ^ 2 end
local function phase(p) st.phase = p; st.f0 = st.f end
local function el() return (st.f - st.f0) * F end
local function draw() SKIN:Bang('!UpdateMeter', '*'); SKIN:Bang('!Redraw') end

function Initialize()
  accent = SKIN:GetVariable('Accent')
  SKIN:Bang('!Move', SKIN:ReplaceVariables('#PSCREENAREAX#'), SKIN:ReplaceVariables('#PSCREENAREAY#'))
  SKIN:Bang('!Hide')
end

function Update()
  if not st.active then return 0 end
  st.f = st.f + 1
  local t = el()
  sv('Spin', (st.f * 36) % 360)
  if st.phase == 'open' then
    sv('DimA', math.floor(c01(t / 0.15) * 115))
    sv('CardA', math.floor(c01(t / 0.22) * 255))
    sv('CS', string.format('%.3f', 0.92 + 0.08 * outCubic(c01(t / 0.22))))
    sv('IS', string.format('%.3f', 0.6 + 0.4 * outBack(c01(t / 0.35))))
    sv('IA', math.floor(c01(t / 0.2) * 255))
    sv('Title', st.title:sub(1, math.floor(t * 30) + 1))
    sv('Prog', string.format('%.3f', c01(t / 0.9)))
    local s = (t % 0.6) / 0.6
    if math.floor(t / 0.6) % 2 == 1 then s = 1 - s end
    sv('ScanY', math.floor(20 + s * 160)); sv('ScanA', math.floor(math.sin(s * math.pi) * 150))
    if t >= 0.9 and t * 30 >= #st.title then sv('Status', 'GEOPEND'); sv('ScanA', 0); phase('hold') end
  elseif st.phase == 'hold' then
    if t >= 0.7 then phase('close') end
  elseif st.phase == 'error' then
    local k = c01(t / 0.4)
    sv('Shake', string.format('%.1f', math.sin(t * 60) * 10 * (1 - k)))
    if k >= 1 then sv('Shake', 0); phase('close') end
  elseif st.phase == 'close' then
    local k = c01(t / 0.22)
    sv('DimA', math.floor((1 - k) * 115)); sv('CardA', math.floor((1 - k) * 255))
    sv('IA', math.floor((1 - k) * 255)); sv('CS', string.format('%.3f', 1 - 0.08 * k))
    if k >= 1 then st.active = false; st.phase = 'idle'; SKIN:Bang('!Hide') end
  end
  draw()
  return 0
end

function Start(title, status)
  title = tostring(title or ''):upper()
  st.active, st.title, st.f = true, title, 0
  phase('open')
  sv('LC', accent); sv('Shake', 0); sv('Title', ''); sv('Prog', 0)
  sv('Status', status or 'OPENEN'); sv('Letter', title:sub(1, 1))
  sv('DimA', 0); sv('CardA', 0); sv('IA', 0)
  SKIN:Bang('!Show'); SKIN:Bang('!ZPos', '2')
  draw()
end

function Done() if st.active and st.phase ~= 'close' then phase('close') end end

function Fail(title)
  if not st.active then Start(title or 'Mislukt') end
  if title then st.title = tostring(title):upper(); sv('Title', st.title) end
  sv('LC', '255,90,90'); sv('Status', 'MISLUKT'); sv('Prog', 1); sv('ScanA', 0)
  phase('error')
end

function Cancel() st.active = false; st.phase = 'idle'; SKIN:Bang('!Hide') end
