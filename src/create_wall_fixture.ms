(
-- Run in an empty Max Batch scene with -mxsString "fixture:<new .max path>".
local destination = maxOps.mxsCmdLineArgs[#fixture]
if objects.count != 0 do throw "Start fixture generation from an empty scene"
if doesFileExist destination do throw "Choose a new fixture path"

local meter = units.decodeValue "1m"
local wall = splineShape name:"Wall_Rectangular_Bend"
addNewSpline wall
for point in #([0,0,0], [4,0,0], [4,3,0]) do
    addKnot wall 1 #corner #line (point * meter)
updateShape wall

wall.render_renderable = true
wall.render_displayRenderMesh = true
wall.render_useViewportSettings = false
wall.render_rectangular = true
wall.render_length = 2.4 * meter
wall.render_width = 0.25 * meter
wall.render_angle = 0
wall.render_viewport_rectangular = true
wall.render_viewport_length = wall.render_length
wall.render_viewport_width = wall.render_width
wall.render_viewport_angle = wall.render_angle

if not (saveMaxFile destination quiet:true) do throw "Fixture save failed"
if not (loadMaxFile destination quiet:true useFileUnits:true) do throw "Fixture reload failed"
wall = getNodeByName "Wall_Rectangular_Bend"
if wall == undefined or (numKnots wall 1) != 3 or not wall.render_rectangular do
    throw "Wall fixture verification failed"
format "FIXTURE_COMPLETE\n"
)
