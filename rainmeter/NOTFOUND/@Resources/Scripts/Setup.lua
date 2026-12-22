-- waits until the plugins are installed, then starts NOTFOUND
local t = 0
function Initialize() end
local function exists(p) local f = io.open(p, 'rb'); if f then f:close(); return true end; return false end
function Update()
  t = t + 1
  local plug = SKIN:GetVariable('SETTINGSPATH') .. 'Plugins\\'
  local ok = exists(plug .. 'MediaPlayer.dll')
  if ok and t > 3 then
    SKIN:Bang('!ActivateConfig', 'NOTFOUND\\Core', 'Core.ini')
    SKIN:Bang('!DeactivateConfig')
  end
  return ok and 1 or 0
end
