-- Spy terminal greeting: types lines one char at a time with sound
local lines, cur, ch, wait, phase, t, hold = {}, 1, 0, 0, 'boot', 0, 0
local sound = true
local res

local function greetWord()
  local h = tonumber(os.date('%H'))
  if h < 6 then return 'GOEDENACHT' elseif h < 12 then return 'GOEDEMORGEN'
  elseif h < 18 then return 'GOEDEMIDDAG' else return 'GOEDENAVOND' end
end

local DAGEN = {'ZONDAG', 'MAANDAG', 'DINSDAG', 'WOENSDAG', 'DONDERDAG', 'VRIJDAG', 'ZATERDAG'}
local MAANDEN = {'JANUARI', 'FEBRUARI', 'MAART', 'APRIL', 'MEI', 'JUNI', 'JULI', 'AUGUSTUS',
  'SEPTEMBER', 'OKTOBER', 'NOVEMBER', 'DECEMBER'}

local function V(n) return SKIN:GetVariable(n) or '' end

local function play(name)
  if sound then SKIN:Bang('!Play', res .. 'Sounds\\' .. name .. '.wav') end
end

local function hex(n)
  local s = ''
  for _ = 1, n do s = s .. string.format('%X', math.random(0, 15)) end
  return s
end

function Initialize()
  math.randomseed(os.time())
  res = SKIN:GetVariable('@')
  local function rv(x) return tonumber(SKIN:ReplaceVariables(x)) or 0 end
  SKIN:Bang('!Move', math.floor(rv('#PSCREENAREAX#') + (rv('#PSCREENAREAWIDTH#') - 820) / 2),
    math.floor(rv('#PSCREENAREAY#') + (rv('#PSCREENAREAHEIGHT#') - 300) / 2 - 60))
  sound = V('Sound') == '1'
  local d = os.date('*t')
  local agent = string.upper(V('AgentName'))
  local temp = V('WTempExact')
  local desc = string.upper(V('WDesc'))
  local rain = string.upper(V('RainSummary'))
  lines = {
    '> ESTABLISHING SECURE LINK ........ OK',
    '> IDENTITY VERIFIED .............. ' .. agent,
    '> ' .. greetWord() .. ', AGENT.',
    '> ' .. DAGEN[d.wday] .. ' ' .. d.day .. ' ' .. MAANDEN[d.month] .. ' // ' .. os.date('%H:%M') ..
      ' // ' .. string.upper(V('WeatherStation')) .. ' ' .. temp .. 'C' .. (desc ~= '' and (', ' .. desc) or ''),
    '> FORECAST: ' .. (rain ~= '' and rain or 'NO DATA'),
  }
  SKIN:Bang('!SetVariable', 'Session', 'SESSION 0x' .. hex(8))
  for i = 1, 5 do SKIN:Bang('!SetVariable', 'L' .. i, '') end
  phase, t, wait = 'boot', 0, 12
  play('boot')
end

local function setLine(i, txt)
  SKIN:Bang('!SetOption', 'Line' .. i, 'Text', txt)
end

function Update()
  t = t + 1
  -- scanline sweep
  SKIN:Bang('!SetVariable', 'ScanY', (t * 6) % 300)
  local blink = (math.floor(t / 8) % 2 == 0)
  if phase == 'boot' then
    wait = wait - 1
    if wait <= 0 then phase = 'type'; ch = 0; cur = 1; play('type') end
  elseif phase == 'type' then
    if wait > 0 then
      wait = wait - 1
      if wait == 0 then play('type') end
    else
      ch = math.min(#lines[cur], ch + 2)
      local L = lines[cur]
      setLine(cur, L:sub(1, ch) .. (blink and '_' or ' '))
      if ch >= #L then
        setLine(cur, L)
        play('blip')
        cur = cur + 1
        ch = 0
        if cur > #lines then
          phase = 'granted'; hold = 0
          play('granted')
        else
          wait = 9
        end
      end
    end
  elseif phase == 'granted' then
    hold = hold + 1
    local on = hold > 30 or (hold % 6 < 3)
    SKIN:Bang('!SetVariable', 'GrantA', on and 255 or 60)
    if hold == 150 then
      SKIN:Bang('!HideFade')
    elseif hold == 175 then
      SKIN:Bang('!DeactivateConfig')
    end
  end
  return t
end
