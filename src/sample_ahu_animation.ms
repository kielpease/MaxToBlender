(
-- Sample the approved AHU fixture in Max Batch without saving it.
local source = maxOps.mxsCmdLineArgs[#source]
local destination = maxOps.mxsCmdLineArgs[#samples]
if doesFileExist destination do throw "Choose a new sample path"
if not (loadMaxFile source quiet:true allowPrompts:false useFileUnits:true missingExtFilesAction:#logmsg missingDLLsAction:#logmsg missingXRefsAction:#logmsg) do throw "Could not load AHU fixture"

local names = #("_CTRL_CylinderFanBlades_Right001", "_CTRL_DamperA_Blades_Horz001",
    "_CTRL_ActuatorAnim003", "_CTRL_Blade011", "_CTRL_Blade012", "_CTRL_Blade013",
    "_CTRL_Blade014", "_CTRL_Blade015")
local nodes = for name in names collect (getNodeByName name exact:true)
if findItem nodes undefined > 0 do throw "Missing an expected AHU controller"
local master = nodes[2]

-- One eightieth of a frame at 30 fps. Alternate fit and comparison samples.
local step = ticksPerFrame / 80
if step * 80 != ticksPerFrame do throw "Unexpected ticks per frame"
local finish = (12.5 * ticksPerFrame) as integer
local output = createFile destination encoding:#utf8
fn writeMatrix stream tm = (
    for row in #(tm.row1, tm.row2, tm.row3, tm.row4) do
        for component in #(row.x, row.y, row.z) do
            format "\t%" (formattedPrint component format:".9g") to:stream
)
format "AHU_ANIMATION\t1\t%\t%\t%\t%\t%\n" ticksPerFrame frameRate (animationRange.start as integer) (animationRange.end as integer) (formattedPrint (1.0 / units.decodeValue "1m") format:".9g") to:output
for driver in #(nodes[1], master) do (
    local rotation = driver.rotation.controller
    if classOf rotation != Euler_XYZ or rotation.axisOrder != 1 do
        throw ("Expected XYZ Euler on " + driver.name)
    for axis = 1 to 3 do (
        local track = (getSubAnim rotation axis).controller
        local keyCount = numKeys track
        case keyCount of (
            0: (
                local value = at time 0f track.value
                format "EULER_STATIC\t%\t%\t%\n" driver.handle (axis - 1) (formattedPrint value format:".9g") to:output
            )
            2: (
                local firstKey = getKey track 1
                local lastKey = getKey track 2
                if firstKey.value != lastKey.value and (firstKey.outTangentType != #linear or lastKey.inTangentType != #linear) do
                    throw ("Unsupported non-linear rotation track on " + driver.name)
                for keyIndex = 1 to keyCount do (
                    local key = getKey track keyIndex
                    format "EULER_KEY\t%\t%\t%\t%\t%\t%\n" driver.handle (axis - 1) (key.time as integer) (formattedPrint key.value format:".9g") key.inTangentType key.outTangentType to:output
                )
            )
            default: throw ("Unexpected Euler key count on " + driver.name)
        )
    )
)
for i = 4 to nodes.count do (
    local blade = nodes[i]
    local list = blade.rotation.controller
    if classOf list != Rotation_List or list.count != 2 do throw ("Unexpected rotation list on " + blade.name)
    local euler = list[1].controller
    local constraint = list[2].controller
    if classOf euler != Euler_XYZ or numKeys euler != 0 or classOf constraint != Orientation_Constraint do
        throw ("Unexpected rotation controllers on " + blade.name)
    if constraint.getNumTargets() != 1 or constraint.getNode 1 != master or blade.parent != master.parent do
        throw ("Unexpected orientation target on " + blade.name)
    if constraint.relative or constraint.local_world != 0 or list.weight[1] != 100 or list.weight[2] != 100 or constraint.getWeight 1 != 50 do
        throw ("Unexpected orientation settings on " + blade.name)
    format "ORIENTATION\t%\t%\n" blade.handle master.handle to:output
)
for tick = 0 to finish by step do at time (1f * (tick / (ticksPerFrame as float))) (
    if (currentTime as integer) != tick do throw "Max evaluated a different sample time"
    for node in nodes do (
        local world = node.transform
        local relative = if node.parent == undefined then world else world * (inverse node.parent.transform)
        format "SAMPLE\t%\t%\t%\t%" tick node.handle node.name (if node.parent == undefined then 0 else node.parent.handle) to:output
        writeMatrix output relative
        writeMatrix output world
        format "\n" to:output
    )
)
format "COMPLETE\t%\n" nodes.count to:output
close output
format "AHU_ANIMATION_COMPLETE\n"
)
