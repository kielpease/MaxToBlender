(
-- Run in Max Batch with -mxsString "source:<AHU copy>" and -mxsString "fixture:<new .max path>".
local source = maxOps.mxsCmdLineArgs[#source]
local fixture = maxOps.mxsCmdLineArgs[#fixture]
if doesFileExist fixture do throw "Choose a new fixture path"
if not (loadMaxFile source quiet:true allowPrompts:false useFileUnits:true missingExtFilesAction:#logmsg missingDLLsAction:#logmsg missingXRefsAction:#logmsg) do throw "Could not load AHU"
local fan = getNodeByName "_CTRL_CylinderFanBlades_Right001" exact:true
local yTrack = (getSubAnim fan.rotation.controller 2).controller
if numKeys yTrack != 2 do throw "Unexpected fan track"
local key = getKey yTrack 2
if key.time != 12.5f or key.value != -45.0 do throw "Unexpected original fan endpoint"
key.value = -1080.0
if abs ((getKey yTrack 2).value + 1080.0) > 0.001 do throw "Multi-turn key did not retain its value"
if not (saveMaxFile fixture quiet:true) do throw "Could not save synthetic derivative"
format "MULTITURN_FIXTURE_COMPLETE\n"
)
