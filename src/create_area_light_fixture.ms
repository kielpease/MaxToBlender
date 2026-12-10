(
-- Run in an empty Max Batch scene with -mxsString "fixture:<new .max path>".
local destination = maxOps.mxsCmdLineArgs[#fixture]
if objects.count != 0 or doesFileExist destination do throw "Use an empty scene and a new fixture path"
local meter = units.decodeValue "1m"
renderers.current = VRay()
renderers.current.gi_on = false

local defaultKey = VRayLight name:"Default_Rectangle" type:0 size0:(0.5 * meter) size1:meter
defaultKey.units = 0
defaultKey.multiplier = 1

local radiantKey = VRayLight name:"Radiant_Square" type:0 size0:(5 * meter) size1:(5 * meter)
radiantKey.units = 3
radiantKey.multiplier = 10
radiantKey.on = false

local luminousKey = VRayLight name:"Luminous_Square" type:0 size0:meter size1:meter
luminousKey.units = 1
luminousKey.multiplier = 2

if not (saveMaxFile destination quiet:true) do throw "Fixture save failed"
format "AREA_LIGHT_FIXTURE_COMPLETE\n"
)
