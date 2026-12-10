(
-- Run in an empty Max Batch scene with -mxsString "fixture:<new .max path>".
local destination = maxOps.mxsCmdLineArgs[#fixture]
if objects.count != 0 or doesFileExist destination do throw "Use an empty scene and a new fixture path"
local meter = units.decodeValue "1m"
for i = 1 to 4 do (
    local name = #("Plain", "Coated", "Sheen_Glossiness", "Sheen_Roughness")[i]
    local sample = sphere name:name radius:(0.5 * meter) pos:[(i - 1) * 1.25 * meter, 0, 0]
    convertToPoly sample
    local material = VRayMtl name:name diffuse:(color 65 90 150)
    if i == 2 do (
        material.coat_amount = 0.65
        material.coat_glossiness = 0.82
        material.coat_ior = 1.6
        material.coat_color = color 220 245 255
    )
    if i >= 3 do (
        material.sheen_color = color 230 150 90
        material.brdf_useRoughness = i == 4
        material.sheen_glossiness = if i == 4 then 0.24 else 0.76
    )
    sample.material = material
)
if not (saveMaxFile destination quiet:true) do throw "Fixture save failed"
format "VRAY_LAYERS_FIXTURE_COMPLETE\n"
)
