(
-- Run in an empty Max Batch scene with -mxsString "fixture:<new .max path>" and "texture:<sRGB PNG path>".
local destination = maxOps.mxsCmdLineArgs[#fixture]
local texturePath = maxOps.mxsCmdLineArgs[#texture]
local nestedCorrection = maxOps.mxsCmdLineArgs[#nestedCorrection] == "true"
if objects.count != 0 or doesFileExist destination do throw "Use an empty scene and a new fixture path"
if not (doesFileExist texturePath) do throw "Bitmap fixture image missing"

local meter = units.decodeValue "1m"
local panel = plane name:"Bitmap_Receiver" length:(2 * meter) width:(2 * meter) lengthsegs:1 widthsegs:1 mapcoords:true
panel.rotation = eulerAngles 90 0 0
convertToPoly panel
local bitmapMap = Bitmaptexture name:"UV Reference" filename:texturePath
bitmapMap.coords.mapChannel = 1
if maxOps.mxsCmdLineArgs[#transformUV] == "true" do (
    bitmapMap.coords.U_Tiling = 2.0
    bitmapMap.coords.V_Tiling = 1.5
    bitmapMap.coords.U_Offset = 0.13
    bitmapMap.coords.V_Offset = -0.21
    bitmapMap.coords.W_Angle = 27
)
local mater = VRayMtl name:"BitmapPilot"
mater.diffuse = color 255 255 255
mater.reflection = color 0 0 0
mater.reflection_metalness = 0
mater.texmap_diffuse = bitmapMap
mater.texmap_diffuse_on = true
mater.texmap_diffuse_multiplier = 100
if maxOps.mxsCmdLineArgs[#bumpTexture] != undefined do (
    mater.texmap_bump = Bitmaptexture name:"Height Reference" filename:maxOps.mxsCmdLineArgs[#bumpTexture]
    mater.texmap_bump.coords.mapChannel = 1
    mater.texmap_bump_on = true
    mater.texmap_bump_multiplier = 60
)
if maxOps.mxsCmdLineArgs[#normalTexture] != undefined do (
    local normals = Normal_Bump()
    normals.normal_map = Bitmaptexture name:"Tangent Reference" filename:maxOps.mxsCmdLineArgs[#normalTexture]
    normals.flipgreen = true
    normals.mult_spin = 0.8
    mater.texmap_bump = normals
    mater.texmap_bump_on = true
    mater.texmap_bump_multiplier = 75
)
panel.material = mater
if nestedCorrection do (
    mater.texmap_diffuse = Color_Correction name:"Brightness Layer" map:bitmapMap brightness:10.0
    local secondPanel = copy panel
    secondPanel.name = "Nested_Receiver"
    secondPanel.pos.x += 3 * meter
    secondPanel.material = copy mater
    secondPanel.material.name = "NestedBitmapPilot"
    secondPanel.material.texmap_diffuse = Color_Correction name:"Contrast Layer" \
        map:(Color_Correction map:bitmapMap brightness:10.0) contrast:20.0
    renderers.current = VRay()
    renderers.current.gi_on = true
)
if maxOps.mxsCmdLineArgs[#glossTexture] != undefined do (
    mater.texmap_reflectionGlossiness = Bitmaptexture name:"Reflection Reference" filename:maxOps.mxsCmdLineArgs[#glossTexture]
    mater.texmap_reflectionGlossiness_on = true
    mater.texmap_reflectionGlossiness_multiplier = 100
    mater.reflection = color 220 220 220
    mater.brdf_useRoughness = false
    local roughPanel = copy panel
    roughPanel.name = "Roughness_Receiver"
    roughPanel.pos.x += 3 * meter
    roughPanel.material = copy mater
    roughPanel.material.name = "RoughnessPilot"
    roughPanel.material.brdf_useRoughness = true
)

local aim = TargetObject name:"Bitmap_Camera.Target" pos:[0,0,0]
local cam = Physical name:"Bitmap_Camera" pos:([0,-4,0] * meter)
cam.target = aim
cam.lens_breathing_amount = 0
viewport.setCamera cam
renderWidth = 512
renderHeight = 512
if not (saveMaxFile destination quiet:true) do throw "Could not save bitmap fixture"
if not (loadMaxFile destination quiet:true) do throw "Could not reopen bitmap fixture"
panel = getNodeByName "Bitmap_Receiver"
local expectedMap = if nestedCorrection then Color_Correction else Bitmaptexture
if classOf panel.material.texmap_diffuse != expectedMap or not (polyop.getMapSupport panel 1) do
    throw "Bitmap or UV channel did not survive save"
format "BITMAP_FIXTURE_COMPLETE\n"
)
