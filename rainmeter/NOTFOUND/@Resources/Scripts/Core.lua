-- NOTFOUND Core: activates widgets, game mode, layout, weather, theme/wallpaper sync
local SKINS = {
  {cfg='NOTFOUND\\TopBar',     ini='TopBar.ini',     var='ShowTopBar'},
  {cfg='NOTFOUND\\Island',     ini='Island.ini',     var='ShowIsland'},
  {cfg='NOTFOUND\\Dock',       ini='Dock.ini',       var='ShowDock'},
  {cfg='NOTFOUND\\Clock',      ini='Clock.ini',      var='ShowClock'},
  {cfg='NOTFOUND\\Weather',    ini='Weather.ini',    var='ShowWeather'},
  {cfg='NOTFOUND\\System',     ini='System.ini',     var='ShowSystem'},
  {cfg='NOTFOUND\\Calendar',   ini='Calendar.ini',   var='ShowCalendar'},
  {cfg='NOTFOUND\\Focus',      ini='Focus.ini',      var='ShowFocus'},
  {cfg='NOTFOUND\\Countdown',  ini='Countdown.ini',  var='ShowCountdown'},
  {cfg='NOTFOUND\\WorldClock', ini='WorldClock.ini', var='ShowWorldClock'},
  {cfg='NOTFOUND\\Notes',      ini='Notes.ini',      var='ShowNotes'},
  {cfg='NOTFOUND\\Photos',     ini='Photos.ini',     var='ShowPhotos'},
  {cfg='NOTFOUND\\Battery',    ini='Battery.ini',    var='ShowBattery'},
  {cfg='NOTFOUND\\Jarvis',     ini='Jarvis.ini',     var='ShowJarvis'},
  {cfg='NOTFOUND\\Launch',     ini='Launch.ini',     var='ShowLaunch'},
}

local gameMode, manualGame, tick, layoutAt, greetAt = false, false, 0, nil, nil
local res, settingsFile, stateFile, weatherFile

local function V(n) return SKIN:GetVariable(n) or '' end
local function num(s) return tonumber(s) or 0 end

local function readState()
  local st = {}
  local f = io.open(stateFile, 'r')
  if f then
    for line in f:lines() do
      local k, v = line:match('^([%w_]+)=(.*)$')
      if k then st[k] = v end
    end
    f:close()
  end
  return st
end

local function writeState(st)
  local f = io.open(stateFile, 'w')
  if not f then return end
  f:write('[Variables]\n')
  for k, v in pairs(st) do f:write(k .. '=' .. tostring(v) .. '\n') end
  f:close()
end

function Initialize()
  res = SKIN:GetVariable('@')
  settingsFile = res .. 'Settings.inc'
  stateFile = res .. 'Cache\\State.inc'
  weatherFile = res .. 'Cache\\Weather.inc'
  local px, pw = num(SKIN:ReplaceVariables('#PSCREENAREAX#')), num(SKIN:ReplaceVariables('#PSCREENAREAWIDTH#'))
  SKIN:Bang('!Move', math.floor(px + pw / 2 - 150), math.floor(num(SKIN:ReplaceVariables('#PSCREENAREAY#')) + 60))
  SKIN:Bang('!ZPos', '2')
  ApplyAll()
end

-- runs on the 2nd update, once measures have real values
function Boot()
  local st = readState()
  if V('LayoutDone') ~= '1' then
    for _, c in ipairs({'Island', 'illustro\\Clock', 'illustro\\System', 'illustro\\Disk', 'illustro\\Welcome'}) do
      SKIN:Bang('!DeactivateConfig', c)
    end
    layoutAt = tick + 2
  end
  local up = num(SKIN:GetMeasure('mUptime'):GetValue())
  local last = num(st.LastUptime)
  if V('GreetOnStart') == '1' and (st.LastUptime == nil or up < last or up - last > 21600) then
    greetAt = tick + 2
  end
  st.LastUptime = math.floor(up)
  if V('LiveWallpaper') == '1' and st.Wall ~= V('Theme') then
    if SetWallpaper() then st.Wall = V('Theme') end
  end
  writeState(st)
end

local THEMES = {'Midnight', 'Ice', 'Sunset', 'Blueprint'}
function CycleTheme()
  local cur, nxt = V('Theme'), THEMES[1]
  for i, t in ipairs(THEMES) do if t == cur then nxt = THEMES[i % #THEMES + 1] end end
  SKIN:Bang('!WriteKeyValue', 'Variables', 'Theme', nxt, settingsFile)
  SKIN:Bang('!RefreshGroup', 'NOTFOUND')
  SKIN:Bang('!Refresh')
end

function ApplyAll()
  for _, s in ipairs(SKINS) do
    if V(s.var) == '1' then
      SKIN:Bang('!ActivateConfig', s.cfg, s.ini)
      SKIN:Bang('!Draggable', V('WidgetLock') == '1' and '0' or '1', s.cfg)
    else
      SKIN:Bang('!DeactivateConfig', s.cfg)
    end
  end
end

-- WidgetLock: 1 = widgets stay put, 0 = drag them around
function Lock(v)
  v = (v == '1' or v == 1 or v == true) and '1' or '0'
  SKIN:Bang('!WriteKeyValue', 'Variables', 'WidgetLock', v, settingsFile)
  SKIN:Bang('!SetVariable', 'WidgetLock', v)
  for _, s in ipairs(SKINS) do
    if V(s.var) == '1' then SKIN:Bang('!Draggable', v == '1' and '0' or '1', s.cfg) end
  end
end

function SetTheme(name)
  local f = io.open(res .. 'Themes\\' .. name .. '.inc', 'r')
  if not f then return end
  f:close()
  SKIN:Bang('!WriteKeyValue', 'Variables', 'Theme', name, settingsFile)
  SKIN:Bang('!RefreshGroup', 'NOTFOUND')
  SKIN:Bang('!Refresh')
end

function DeactivateAll()
  for _, s in ipairs(SKINS) do SKIN:Bang('!DeactivateConfig', s.cfg) end
  SKIN:Bang('!DeactivateConfig', 'NOTFOUND\\Greeting')
  SKIN:Bang('!DeactivateConfig', 'NOTFOUND\\Settings')
end

local function showBadge(on)
  if on then
    SKIN:Bang('!ShowMeterGroup', 'Badge')
  else
    SKIN:Bang('!HideMeterGroup', 'Badge')
  end
  SKIN:Bang('!Redraw')
end

function EnterGame(manual)
  if gameMode then return end
  gameMode = true
  manualGame = manual and true or false
  DeactivateAll()
  showBadge(true)
end

function ExitGame()
  if not gameMode then return end
  gameMode, manualGame = false, false
  showBadge(false)
  ApplyAll()
end

function ToggleGame()
  if gameMode then ExitGame() else EnterGame(true) end
end

local function anyGameRunning()
  for i = 1, 4 do
    local m = SKIN:GetMeasure('mGame' .. i)
    if m and m:GetValue() == 1 then return true end
  end
  return false
end

function Update()
  tick = tick + 1
  if tick == 2 then Boot() end
  if layoutAt and tick >= layoutAt then layoutAt = nil; Layout() end
  if greetAt and tick >= greetAt then greetAt = nil; Greet() end
  if V('AutoGameMode') == '1' and tick % 5 == 0 then
    local running = anyGameRunning()
    if running and not gameMode then EnterGame(false)
    elseif not running and gameMode and not manualGame then ExitGame() end
  end
  return gameMode and 1 or 0
end

function Greet()
  if gameMode then return end
  SKIN:Bang('!ActivateConfig', 'NOTFOUND\\Greeting', 'Greeting.ini')
end

-- ---------- layout over two monitors ----------
local function rv(s) return num(SKIN:ReplaceVariables(s)) end

function Layout()
  local px, py = rv('#PSCREENAREAX#'), rv('#PSCREENAREAY#')
  local pw, ph = rv('#PSCREENAREAWIDTH#'), rv('#PSCREENAREAHEIGHT#')
  local sx, sy, sw, sh
  for i = 1, 4 do
    local x, y = rv('#SCREENAREAX@' .. i .. '#'), rv('#SCREENAREAY@' .. i .. '#')
    local w = rv('#SCREENAREAWIDTH@' .. i .. '#')
    if w > 0 and (x ~= px or y ~= py) then
      sx, sy, sw, sh = x, y, w, rv('#SCREENAREAHEIGHT@' .. i .. '#')
      break
    end
  end
  local function mv(cfg, x, y) SKIN:Bang('!Move', math.floor(x), math.floor(y), 'NOTFOUND\\' .. cfg) end
  mv('Clock', px + 70, py + 130)
  mv('Focus', px + 70, py + 390)
  mv('Countdown', px + 390, py + 390)
  if sx then
    mv('Weather', sx + 60, sy + 70)
    mv('Calendar', sx + 60, sy + 430)
    mv('System', sx + 450, sy + 70)
    mv('WorldClock', sx + 450, sy + 400)
    mv('Notes', sx + 840, sy + 70)
    mv('Photos', sx + 840, sy + 360)
    mv('Battery', sx + 450, sy + 630)
  else
    local r = px + pw - 420
    mv('Weather', r, py + 80)
    mv('System', r, py + 430)
    mv('Calendar', r - 380, py + 80)
    mv('WorldClock', r - 380, py + 400)
    mv('Notes', px + 70, py + 600)
    mv('Photos', px + 390, py + 600)
    mv('Battery', r - 380, py + 620)
  end
  SKIN:Bang('!WriteKeyValue', 'Variables', 'LayoutDone', '1', settingsFile)
  SKIN:Bang('!SetVariable', 'LayoutDone', '1')
end

-- ---------- live wallpaper via Lively ----------
function SetWallpaper()
  local cu = V('LivelyCU')
  local f = io.open(cu, 'r')
  if not f then return false end
  f:close()
  local wp = res .. 'Wallpapers\\' .. V('Theme')
  SKIN:Bang('!SetOption', 'mRunWall1', 'Parameter', 'setwp --file "' .. wp .. '" --monitor 1')
  SKIN:Bang('!SetOption', 'mRunWall2', 'Parameter', 'setwp --file "' .. wp .. '" --monitor 2')
  SKIN:Bang('!UpdateMeasure', 'mRunWall1')
  SKIN:Bang('!UpdateMeasure', 'mRunWall2')
  local m = SKIN:GetMeasure('mLivelyRun')
  if m and m:GetValue() == 1 then
    SKIN:Bang('[!CommandMeasure mRunWall1 Run][!Delay 2500][!CommandMeasure mRunWall2 Run]')
  else
    SKIN:Bang('[!CommandMeasure mStartLively Run][!Delay 10000][!CommandMeasure mRunWall1 Run][!Delay 2500][!CommandMeasure mRunWall2 Run]')
  end
  return true
end

function ForceWallpaper()
  local st = readState()
  if SetWallpaper() then st.Wall = V('Theme'); writeState(st) end
end

-- ---------- Buienradar weather ----------
weatherCache, rainCache = '[Variables]\n', ''
function saveWeather()
  local f = io.open(weatherFile, 'w')
  if f then f:write(weatherCache .. rainCache); f:close() end
end
local function readAll(path)
  local f = io.open(path, 'rb')
  if not f then return nil end
  local s = f:read('*a')
  f:close()
  return s
end

local function field(obj, key)
  local v = obj:match('"' .. key .. '"%s*:%s*"(.-)"')
  if v then return v end
  return obj:match('"' .. key .. '"%s*:%s*([%-%d%.]+)')
end

local DAYS = {'zo', 'ma', 'di', 'wo', 'do', 'vr', 'za'}

local function push(k, v)
  v = tostring(v or '')
  for _, cfg in ipairs({'NOTFOUND\\Weather', 'NOTFOUND\\TopBar', 'NOTFOUND\\Greeting'}) do
    SKIN:Bang('!SetVariable', k, v, cfg)
  end
  return k .. '=' .. v .. '\n'
end

local function fmt1(s)
  local n = tonumber(s)
  if not n then return '--' end
  return string.format('%.0f', n)
end

function ParseWeather()
  local m = SKIN:GetMeasure('mBRAll')
  local js = m and m:GetStringValue()
  if not js or #js < 100 then return end
  local station = V('WeatherFeed') ~= '' and V('WeatherFeed') or V('WeatherStation')
  local p = js:find('"stationname"%s*:%s*"Meetstation ' .. station .. '"')
  if not p then p = js:find('"regio"%s*:%s*"' .. station .. '"') end
  if not p then return end
  local s = p
  while s > 1 and js:sub(s, s) ~= '{' do s = s - 1 end
  local e = js:find('}', p, true) or #js
  local o = js:sub(s, e)
  local out = '[Variables]\n'
  out = out .. push('WTemp', fmt1(field(o, 'temperature')))
  out = out .. push('WTempExact', field(o, 'temperature') or '--')
  out = out .. push('WFeel', fmt1(field(o, 'feeltemperature')))
  out = out .. push('WDesc', field(o, 'weatherdescription') or '')
  out = out .. push('WWindDir', field(o, 'winddirection') or '')
  out = out .. push('WWindBft', field(o, 'windspeedBft') or '')
  out = out .. push('WHum', fmt1(field(o, 'humidity')))
  local icon = field(o, 'fullIconUrl') or field(o, 'iconurl') or ''
  local sr = js:match('"sunrise"%s*:%s*"[%d%-]+T(%d%d:%d%d)')
  local ss = js:match('"sunset"%s*:%s*"[%d%-]+T(%d%d:%d%d)')
  out = out .. push('WSunrise', sr or '--:--')
  out = out .. push('WSunset', ss or '--:--')
  if icon ~= '' then
    SKIN:Bang('!SetOption', 'mIcon0', 'URL', icon)
    SKIN:Bang('!CommandMeasure', 'mIcon0', 'Update')
  end
  -- five day forecast
  local fp = js:find('"fivedayforecast"')
  local i = 0
  if fp then
    local pos = fp
    while i < 5 do
      local a = js:find('{', pos, true)
      if not a then break end
      local b = js:find('}', a, true)
      local d = js:sub(a, b)
      local day = field(d, 'day')
      if not day then break end
      i = i + 1
      local y, m, dd = day:match('(%d+)%-(%d+)%-(%d+)')
      local wd = '--'
      if y then wd = DAYS[os.date('*t', os.time({year=y, month=m, day=dd, hour=12})).wday] end
      out = out .. push('WD' .. i .. 'Day', wd)
      out = out .. push('WD' .. i .. 'Max', fmt1(field(d, 'maxtemperatureMax') or field(d, 'maxtemperature')))
      out = out .. push('WD' .. i .. 'Min', fmt1(field(d, 'mintemperatureMin') or field(d, 'mintemperature')))
      out = out .. push('WD' .. i .. 'Rain', fmt1(field(d, 'rainChance')))
      local ic = field(d, 'fullIconUrl') or field(d, 'iconurl')
      if ic then
        SKIN:Bang('!SetOption', 'mIcon' .. i, 'URL', ic)
        SKIN:Bang('!CommandMeasure', 'mIcon' .. i, 'Update')
      end
      pos = b + 1
    end
  end
  out = out .. push('WUpdated', os.date('%H:%M'))
  weatherCache = out
  saveWeather()
  for _, cfg in ipairs({'NOTFOUND\\Weather', 'NOTFOUND\\TopBar'}) do
    SKIN:Bang('!UpdateMeterGroup', 'W', cfg)
    SKIN:Bang('!Redraw', cfg)
  end
end


function ParseRain()
  local m = SKIN:GetMeasure('mRainAll')
  local txt = m and m:GetStringValue()
  if not txt then return end
  local vals, times = {}, {}
  for v, t in txt:gmatch('(%d+)|(%d%d:%d%d)') do
    vals[#vals + 1] = tonumber(v)
    times[#times + 1] = t
  end
  if #vals == 0 then return end
  local out = ''
  local firstWet, firstDry, maxmm = nil, nil, 0
  for i = 1, 24 do
    local v = vals[i] or 0
    local mm = 0
    if v > 0 then mm = 10 ^ ((v - 109) / 32) end
    if mm > maxmm then maxmm = mm end
    local h = math.min(1, mm / 3)
    out = out .. push('R' .. i, string.format('%.3f', h))
    if mm >= 0.1 and not firstWet then firstWet = i end
    if firstWet and mm < 0.1 and not firstDry and i > firstWet then firstDry = i end
  end
  local summary
  if not firstWet then
    summary = 'Droog de komende 2 uur'
  elseif firstWet == 1 then
    summary = firstDry and ('Regen nu, droog om ' .. times[firstDry]) or 'Regen houdt aan'
  else
    summary = 'Regen verwacht om ' .. times[firstWet]
  end
  out = out .. push('RainSummary', summary)
  out = out .. push('RainStart', times[1] or '')
  out = out .. push('RainEnd', times[math.min(24, #times)] or '')
  rainCache = out
  saveWeather()
  SKIN:Bang('!UpdateMeterGroup', 'W', 'NOTFOUND\\Weather')
  SKIN:Bang('!Redraw', 'NOTFOUND\\Weather')
end
