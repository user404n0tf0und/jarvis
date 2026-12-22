-- Shared helpers for NOTFOUND widgets. Each skin sets Mode in its Script measure.
local mode
local res, settingsFile

local function V(n) return SKIN:GetVariable(n) or '' end
local function setv(k, v) SKIN:Bang('!SetVariable', k, v) end
local function write(k, v)
  SKIN:Bang('!WriteKeyValue', 'Variables', k, v, settingsFile)
  setv(k, v)
end

function Initialize()
  mode = SELF:GetOption('Mode')
  res = SKIN:GetVariable('@')
  settingsFile = res .. 'Settings.inc'
  if mode == 'calendar' then CalInit() end
  if mode == 'focus' then FocusInit() end
  if mode == 'dock' then DockInit() end
end

local anchored = false
function DoAnchor()
  local anchor = SELF:GetOption('Anchor')
  if anchor ~= '' then
    local function rv(x) return tonumber(SKIN:ReplaceVariables(x)) or 0 end
    local px, py, pw, ph = rv('#PSCREENAREAX#'), rv('#PSCREENAREAY#'), rv('#PSCREENAREAWIDTH#'), rv('#PSCREENAREAHEIGHT#')
    local wy, wh = rv('#PWORKAREAY#'), rv('#PWORKAREAHEIGHT#')
    local w, h = tonumber(SELF:GetOption('AnchorW')) or 0, tonumber(SELF:GetOption('AnchorH')) or 0
    local x, y
    if anchor == 'top' then x, y = px + (pw - w) / 2, py
    elseif anchor == 'bottom' then x, y = px + (pw - w) / 2, wy + wh - h - 4
    else x, y = px + (pw - w) / 2, py + (ph - h) / 2 end
    SKIN:Bang('!Move', math.floor(x), math.floor(y))
  end
  local z = SELF:GetOption('ZPos')
  if z == 'ontop' then z = (V('OnTop') == '1') and '2' or '-2' end
  if z ~= '' then SKIN:Bang('!ZPos', z) end
end

function Update()
  if not anchored then anchored = true; DoAnchor() end
  if mode == 'calendar' then return CalUpdate()
  elseif mode == 'focus' then return FocusUpdate()
  elseif mode == 'countdown' then return CountUpdate()
  elseif mode == 'clock' then return ClockUpdate()
  elseif mode == 'dock' then return DockUpdate() end
  return 0
end

-- ================= CLOCK (Dutch word clock + face switch) =================
local UREN = {'een', 'twee', 'drie', 'vier', 'vijf', 'zes', 'zeven', 'acht', 'negen', 'tien', 'elf', 'twaalf'}
local function hourName(h) h = h % 12; if h == 0 then h = 12 end; return UREN[h] end

function ClockUpdate()
  local d = os.date('*t')
  local m = math.floor((d.min + 2.5) / 5) * 5
  local h = d.hour
  local phrase
  if m == 60 then m = 0; h = h + 1 end
  if m == 0 then phrase = 'het is ' .. hourName(h) .. ' uur'
  elseif m == 5 then phrase = 'het is vijf over ' .. hourName(h)
  elseif m == 10 then phrase = 'het is tien over ' .. hourName(h)
  elseif m == 15 then phrase = 'het is kwart over ' .. hourName(h)
  elseif m == 20 then phrase = 'het is tien voor half ' .. hourName(h + 1)
  elseif m == 25 then phrase = 'het is vijf voor half ' .. hourName(h + 1)
  elseif m == 30 then phrase = 'het is half ' .. hourName(h + 1)
  elseif m == 35 then phrase = 'het is vijf over half ' .. hourName(h + 1)
  elseif m == 40 then phrase = 'het is tien over half ' .. hourName(h + 1)
  elseif m == 45 then phrase = 'het is kwart voor ' .. hourName(h + 1)
  elseif m == 50 then phrase = 'het is tien voor ' .. hourName(h + 1)
  else phrase = 'het is vijf voor ' .. hourName(h + 1) end
  setv('WordTime', phrase)
  local hr = d.hour
  local g = hr < 6 and 'goedenacht' or hr < 12 and 'goedemorgen' or hr < 18 and 'goedemiddag' or 'goedenavond'
  setv('GreetWord', g)
  return 0
end

function NextFace()
  local f = (tonumber(V('ClockFace')) or 1) % 3 + 1
  write('ClockFace', f)
  SKIN:Bang('!Refresh')
end

-- ================= CALENDAR =================
local calY, calM
local MAANDEN = {'januari', 'februari', 'maart', 'april', 'mei', 'juni', 'juli', 'augustus',
  'september', 'oktober', 'november', 'december'}

function CalInit()
  local d = os.date('*t'); calY, calM = d.year, d.month
end

function CalShift(n)
  calM = calM + n
  if calM > 12 then calM = 1; calY = calY + 1 end
  if calM < 1 then calM = 12; calY = calY - 1 end
  CalUpdate()
  SKIN:Bang('!UpdateMeterGroup', 'Cal')
  SKIN:Bang('!Redraw')
end

function CalUpdate()
  local today = os.date('*t')
  local first = os.time({year = calY, month = calM, day = 1, hour = 12})
  local wd = os.date('*t', first).wday -- 1 = sunday
  local offset = (wd + 5) % 7 -- monday first
  local days = os.date('*t', os.time({year = calY, month = calM + 1, day = 0, hour = 12})).day
  local prevDays = os.date('*t', os.time({year = calY, month = calM, day = 0, hour = 12})).day
  setv('CalTitle', MAANDEN[calM] .. ' ' .. calY)
  local todayCell = 0
  for i = 1, 42 do
    local n = i - offset
    local txt, a = '', 255
    if n < 1 then txt = tostring(prevDays + n); a = 70
    elseif n > days then txt = tostring(n - days); a = 70
    else
      txt = tostring(n)
      if calY == today.year and calM == today.month and n == today.day then todayCell = i end
    end
    setv('C' .. i, txt)
    setv('CA' .. i, a)
  end
  setv('TodayCell', todayCell)
  if todayCell > 0 then
    local col, row = (todayCell - 1) % 7, math.floor((todayCell - 1) / 7)
    setv('TodayX', 30 + col * 40)
    setv('TodayY', 98 + row * 32)
    setv('TodayA', 255)
  else
    setv('TodayA', 0)
  end
  return 0
end

-- ================= FOCUS TIMER =================
local fState, fLeft, fTotal, fBreak, fSessions = 'idle', 0, 0, false, 0
function FocusInit()
  fTotal = (tonumber(V('FocusMin')) or 25) * 60
  fLeft = fTotal
  FocusDraw()
end

function FocusDraw()
  setv('FTime', string.format('%02d:%02d', math.floor(fLeft / 60), fLeft % 60))
  setv('FProg', string.format('%.4f', fTotal > 0 and (1 - fLeft / fTotal) or 0))
  setv('FLabel', fBreak and 'PAUZE' or (fState == 'run' and 'FOCUS' or (fState == 'pause' and 'GEPAUZEERD' or 'KLAAR VOOR FOCUS')))
  setv('FSessions', fSessions)
  setv('FRunning', fState == 'run' and 1 or 0)
end

function FocusToggle()
  if fState == 'run' then fState = 'pause' else fState = 'run' end
  FocusDraw()
  SKIN:Bang('!UpdateMeterGroup', 'F'); SKIN:Bang('!Redraw')
end

function FocusReset()
  fState, fBreak = 'idle', false
  fTotal = (tonumber(V('FocusMin')) or 25) * 60
  fLeft = fTotal
  FocusDraw()
  SKIN:Bang('!UpdateMeterGroup', 'F'); SKIN:Bang('!Redraw')
end

function FocusPreset(work, brk)
  write('FocusMin', work); write('BreakMin', brk)
  FocusReset()
end

function FocusUpdate()
  if fState == 'run' then
    fLeft = fLeft - 1
    if fLeft <= 0 then
      if V('Sound') == '1' then SKIN:Bang('!Play', res .. 'Sounds\\chime.wav') end
      if fBreak then
        fBreak = false
        fTotal = (tonumber(V('FocusMin')) or 25) * 60
      else
        fBreak = true
        fSessions = fSessions + 1
        fTotal = (tonumber(V('BreakMin')) or 5) * 60
      end
      fLeft = fTotal
    end
  end
  FocusDraw()
  return 0
end

-- ================= COUNTDOWN =================
function CountUpdate()
  local y, mo, d, h, mi = V('CountDate'):match('(%d+)%-(%d+)%-(%d+)%s*(%d*):?(%d*)')
  if not y then setv('CDays', '--'); setv('CRest', 'ongeldige datum'); return 0 end
  local tgt = os.time({year = y, month = mo, day = d, hour = tonumber(h) or 0, min = tonumber(mi) or 0, sec = 0})
  local diff = tgt - os.time()
  if diff <= 0 then
    setv('CDays', '0'); setv('CUnit', 'dagen'); setv('CRest', 'het is zover!')
    setv('CProg', 1)
    return 0
  end
  local days = math.floor(diff / 86400)
  local rest = diff % 86400
  setv('CDays', days)
  setv('CUnit', days == 1 and 'dag' or 'dagen')
  setv('CRest', string.format('%02d:%02d:%02d', math.floor(rest / 3600), math.floor(rest % 3600 / 60), rest % 60))
  return 0
end

function SetCountTitle(t) if t and t ~= '' then write('CountTitle', t) end; SKIN:Bang('!UpdateMeter', '*'); SKIN:Bang('!Redraw') end
function SetCountDate(t) if t and t ~= '' then write('CountDate', t) end; CountUpdate(); SKIN:Bang('!UpdateMeter', '*'); SKIN:Bang('!Redraw') end

-- ================= DOCK (magnify) =================
local dockN, scale, hoverI = 0, {}, 0
function DockInit()
  dockN = tonumber(V('DockCount')) or 0
  for i = 1, dockN do scale[i] = 1 end
end

function DockHover(i)
  hoverI = i
end

local dockTick = 0
function DockUpdate()
  dockTick = dockTick + 1
  -- extract one icon every ~0.5 s (all at once gives empty .ico files), then re-fetch any that came out empty
  if dockTick % 15 == 0 then
    local i = dockTick / 15
    if i >= 1 and i <= dockN then
      SKIN:Bang('[!EnableMeasure mIcon' .. i .. '][!UpdateMeasure mIcon' .. i .. '][!UpdateMeter Icon' .. i .. '][!Redraw]')
    elseif i > dockN and i <= dockN * 6 then
      local k = (i - dockN - 1) % dockN + 1
      local f = io.open(SKIN:GetVariable('CURRENTPATH') .. 'icons2\\' .. k .. '.ico', 'rb')
      local size = 0
      if f then size = f:seek('end') or 0; f:close() end
      if size < 100 then
        SKIN:Bang('[!EnableMeasure mIcon' .. k .. '][!UpdateMeasure mIcon' .. k .. '][!UpdateMeter Icon' .. k .. '][!Redraw]')
      end
    end
  end
  local base = tonumber(V('IconSize')) or 46
  local slot = tonumber(V('Slot')) or 62
  for i = 1, dockN do
    local tgt = 1
    if hoverI > 0 then
      local dist = math.abs(i - hoverI)
      tgt = dist == 0 and 1.38 or (dist == 1 and 1.16 or 1)
    end
    scale[i] = scale[i] + (tgt - scale[i]) * 0.3
    local s = base * scale[i]
    setv('S' .. i, string.format('%.1f', s))
  end
  if hoverI > 0 then
    setv('TipX', 20 + (hoverI - 1) * slot + slot / 2)
    setv('TipA', 255); setv('TipBgA', 215); setv('TipEdgeA', 45)
    setv('TipText', V('App' .. hoverI .. 'Name'))
  else
    setv('TipA', 0); setv('TipBgA', 0); setv('TipEdgeA', 0)
  end
  return 0
end

-- ================= SETTINGS PANEL =================
function Toggle(key)
  local v = V(key) == '1' and '0' or '1'
  write(key, v)
  SKIN:Bang('!UpdateMeter', '*'); SKIN:Bang('!Redraw')
  SKIN:Bang('!RefreshGroup', 'NOTFOUND')
  SKIN:Bang('!Refresh', 'NOTFOUND\\Core')
end

function SetTheme(name)
  write('Theme', name)
  SKIN:Bang('!RefreshGroup', 'NOTFOUND')
  SKIN:Bang('!Refresh', 'NOTFOUND\\Core')
end
