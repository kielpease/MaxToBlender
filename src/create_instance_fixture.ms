(
-- Run in a new Max Batch session with -mxsString "fixture:<new .max path>".
local destination = maxOps.mxsCmdLineArgs[#fixture]
if objects.count != 0 do throw "Start fixture generation from an empty scene"
if doesFileExist destination do throw "Choose a new fixture path"

local foot = (units.decodeValue "1m") * 0.3048
local shape = splineShape()
addNewSpline shape
for point in #([0,0,0], [6,0,0], [6,2,0], [2,2,0], [2,4,0], [0,4,0]) do
    addKnot shape 1 #corner #line (point * foot)
close shape 1
updateShape shape
addModifier shape (Extrude amount:foot)

local original = convertToPoly shape
original.name = "Bracket_Original"
local linked = instance original
linked.name = "Bracket_Instance"
linked.rotation = eulerAngles 0 0 35
linked.position = [12,0,0] * foot
local independent = copy original
independent.name = "Bracket_Copy"
independent.position = [0,10,0] * foot
independent.pivot += [0.4,0.7,0.3] * foot
polyop.setFaceMatID independent #{1..8} 1
polyop.setFaceMatID independent #{1,2} 7
polyop.setFaceMatID independent #{3,4} 19

if not (saveMaxFile destination quiet:true) do throw "Fixture save failed"
if not (loadMaxFile destination quiet:true useFileUnits:true) do throw "Fixture reload failed"
original = getNodeByName "Bracket_Original"
linked = getNodeByName "Bracket_Instance"
independent = getNodeByName "Bracket_Copy"
local shared = #(), separate = #()
local sharedCount = InstanceMgr.GetInstances original &shared
local separateCount = InstanceMgr.GetInstances independent &separate
if objects.count != 3 or sharedCount != 2 or separateCount != 1 or (findItem shared linked) == 0 do
    throw "Instance membership verification failed"
if (polyop.getNumVerts original) != 12 or (polyop.getNumFaces original) != 8 do
    throw "Bracket topology verification failed"
format "FIXTURE_COMPLETE\n"
)
