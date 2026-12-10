(
-- Run in an empty Max Batch scene with -mxsString "fixture:<new .max path>".
local destination = maxOps.mxsCmdLineArgs[#fixture]
if objects.count != 0 or doesFileExist destination do throw "Use an empty scene and a new fixture path"
local meter = units.decodeValue "1m"
local painted = ai_standard_surface()
painted.name = "Arnold_Paint"
painted.base_color = color 100 145 210
painted.base = 0.8
painted.specular = 0.6
painted.specular_ior = 1.45
painted.specular_roughness = 0.34
painted.coat = 0.65
painted.coat_ior = 1.55
painted.coat_roughness = 0.18
painted.sheen = 0.25
painted.sheen_roughness = 0.42
painted.sheen_color = color 245 190 140
local metal = ai_standard_surface name:"Arnold_Metal" metalness:1.0 base_color:(color 225 140 80)
local glass = ai_standard_surface name:"Arnold_Transmission" transmission:0.9
local textured = ai_standard_surface name:"Arnold_Mapped"
textured.base_color_shader = Checker()
local samples = #(painted, metal, glass, textured)
for i = 1 to samples.count do (
    local sample = sphere name:samples[i].name radius:(0.5 * meter) pos:[(i - 1) * 1.25 * meter, 0, 0]
    convertToPoly sample
    sample.material = samples[i]
)
if not (saveMaxFile destination quiet:true) do throw "Fixture save failed"
format "ARNOLD_SURFACE_FIXTURE_COMPLETE\n"
)
