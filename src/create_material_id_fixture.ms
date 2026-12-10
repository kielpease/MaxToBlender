(
-- Run in an empty Max Batch scene with -mxsString "fixture:<new .max path>".
local destination = maxOps.mxsCmdLineArgs[#fixture]
if objects.count != 0 or doesFileExist destination do throw "Use an empty scene and a new fixture path"
local meter = units.decodeValue "1m"
local boxMesh = box name:"Sparse_Material_IDs" length:meter width:meter height:meter
convertToPoly boxMesh
local red = Standardmaterial name:"Shared Name" diffuse:(color 230 25 35)
local blue = VRayMtl name:"Shared Name" diffuse:(color 35 65 230)
local multi = Multimaterial numsubs:4
multi.name = "Sparse IDs"
multi.materialIDList = #(19, 42, 7, 31)
multi.materialList = #(blue, undefined, red, red)
boxMesh.material = multi
local ids = #(7, 19, 31, 7, 19, 42)
for i = 1 to ids.count do polyop.setFaceMatID boxMesh #{i} ids[i]
if not (saveMaxFile destination quiet:true) do throw "Fixture save failed"
if not (loadMaxFile destination quiet:true) do throw "Fixture reopen failed"
boxMesh = getNodeByName "Sparse_Material_IDs"
for i = 1 to ids.count where (polyop.getFaceMatID boxMesh i) != ids[i] do throw "Face material ID changed"
format "MATERIAL_ID_FIXTURE_COMPLETE\n"
)
