-- JARVIS widget: status ring, transcript, mic and power buttons. Fed by the Jarvis program via Rainmeter bangs.
local state, t, rot, rot2 = 'off', 0, 0, 0
local pulse = 0
local placed = false

local COLORS = {
  off = '120,130,150', loading = '140,162,255', idle = '110,225,255',
  listening = '90,255,220', thinking = '255,190,90', speaking = '110,225,255',
}
local LABELS = {
  off = 'OFFLINE', loading = 'STARTING', idle = 'ONLINE', listening = 'LISTENING',
  thinking = 'THINKING', speaking = 'SPEAKING',
}

local function V(n) return SKIN:GetVariable(n) or '' end
local function setv(k, v) SKIN:Bang('!SetVariable', k, v) end

function Initialize()
  setv('JState', LABELS.off)
  setv('JCol', COLORS.off)
  if V('JarvisPlaced') ~= '2' then
    local function rv(x) return tonumber(SKIN:ReplaceVariables(x)) or 0 end
    SKIN:Bang('!Move', math.floor(rv('#PSCREENAREAX#') + rv('#PSCREENAREAWIDTH#') - 430),
      math.floor(rv('#PSCREENAREAY#') + 735))
    SKIN:Bang('!WriteKeyValue', 'Variables', 'JarvisPlaced', '2', SKIN:GetVariable('@') .. 'Settings.inc')
  end
end

function State(s)
  local prev = state
  state = s or 'idle'
  setv('JState', LABELS[state] or string.upper(state))
  setv('JCol', COLORS[state] or COLORS.idle)
  setv('JOnline', state == 'off' and 0 or 1)
  if state == 'listening' then setv('JUser', '...') end
  if state == 'off' and prev ~= 'off' then setv('JNotice', 'Jarvis is off. Click on / off to start him.') end
  SKIN:Bang('!UpdateMeterGroup', 'J'); SKIN:Bang('!Redraw')
end

function User(text) setv('JUser', text ~= '' and text or '...'); SKIN:Bang('!UpdateMeterGroup', 'J') end
function Reply(text) setv('JReply', text); SKIN:Bang('!UpdateMeterGroup', 'J') end
function Notice(text) setv('JNotice', text); SKIN:Bang('!UpdateMeterGroup', 'J') end
-- free/paid switches, pushed by Jarvis: cmd = HAIKU|GRATIS, proj = CLAUDE|GRATIS
function Modes(cmd, proj)
  setv('JCmd', cmd); setv('JProj', proj)
  setv('JCmdC', cmd == 'HAIKU' and '255,170,90' or '110,225,140')
  setv('JProjC', proj == 'CLAUDE' and '255,140,80' or '110,225,140')
  setv('JNotice', '')
  SKIN:Bang('!UpdateMeterGroup', 'J'); SKIN:Bang('!Redraw')
end

-- ping result from the WebParser measure
local pinged = 0
loadFails = 0
function AutoStart()
  if V('JarvisAutoStart') == '1' and state == 'off' then Power() end
end

function Online()
  pinged = 99
  if state == 'off' or state == 'loading' then State('idle') end
end

function Offline()
  pinged = pinged + 1
  if pinged == 1 then AutoStart() return end
  if state ~= 'off' and state ~= 'loading' then State('off') end
  loadFails = loadFails + 1
  if state == 'loading' and loadFails > 12 then
    State('off'); setv('JNotice', 'Jarvis did not start. Run Debug-Jarvis.bat to see why.')
  end
end

function Power()
  if state == 'off' then
    loadFails = 0
    State('loading')
    setv('JNotice', 'Starting Jarvis...')
    SKIN:Bang('!CommandMeasure', 'mStart', 'Run')
  else
    SKIN:Bang('!CommandMeasure', 'mQuit', 'Run')
    State('off')
  end
end

function Mic()
  if state == 'off' then Power() return end
  SKIN:Bang('!CommandMeasure', 'mToggle', 'Run')
end

function Update()
  t = t + 1
  local speed = ({thinking = 9, listening = 4, speaking = 3, loading = 6})[state] or 1.2
  rot = (rot + speed) % 360
  rot2 = (rot2 - speed * 0.6) % 360
  local target = 0
  if state == 'listening' then target = 0.5 + 0.5 * math.sin(t * 0.25)
  elseif state == 'speaking' then
    local m = SKIN:GetMeasure('mOut')
    target = m and math.min(1, m:GetValue() * 3) or 0
  elseif state == 'thinking' then target = 0.3
  end
  pulse = pulse + (target - pulse) * 0.3
  setv('JRot', string.format('%.3f', math.rad(rot)))
  setv('JRot2', string.format('%.3f', math.rad(rot2)))
  setv('JPulse', string.format('%.3f', pulse))
  setv('JGlowA', math.floor((state == 'off' and 0 or 40) + 140 * pulse))
  return pulse
end
