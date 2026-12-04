(
-- Run in an empty Max Batch scene with -mxsString "fixture:<new .max path>".
local destination = maxOps.mxsCmdLineArgs[#fixture]
if objects.count != 0 or doesFileExist destination do throw "Use an empty scene and a new fixture path"

local receiver = box name:"Link_Receiver" pos:[-10,0,0]
local blocker = box name:"Link_Blocker" pos:[10,0,0]
local includeLight = VRayLight name:"Include_Illumination"
local excludeLight = VRayLight name:"Exclude_Shadow"
local bothLight = VRayLight name:"Exclude_Both"
for lamp in #(includeLight, excludeLight, bothLight) do lamp.type = 0

includeLight.includeList = #(receiver)
includeLight.inclExclType = 1
excludeLight.excludeList = #(blocker)
excludeLight.inclExclType = 2
bothLight.excludeList = #(receiver, blocker)
bothLight.inclExclType = 3
if not (saveMaxFile destination quiet:true) do throw "Could not save light link fixture"
if not (loadMaxFile destination quiet:true) do throw "Could not reopen light link fixture"
includeLight = getNodeByName "Include_Illumination"
excludeLight = getNodeByName "Exclude_Shadow"
bothLight = getNodeByName "Exclude_Both"
if includeLight.inclExclType != 1 or includeLight.includeList.count != 1 or includeLight.includeList[1].name != "Link_Receiver" do
    throw "Illumination include list did not survive save"
if excludeLight.inclExclType != 2 or excludeLight.excludeList.count != 1 or excludeLight.excludeList[1].name != "Link_Blocker" do
    throw "Shadow exclude list did not survive save"
if bothLight.inclExclType != 3 or bothLight.excludeList.count != 2 do
    throw "Combined exclude list did not survive save"
format "LIGHT_LINK_FIXTURE_COMPLETE\n"
)
