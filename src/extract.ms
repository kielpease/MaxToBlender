(
fn field value =
(
    local result = value as string
    for pair in #(#("%", "%25"), #("\t", "%09"), #("\r", "%0D"), #("\n", "%0A")) do
        result = substituteString result pair[1] pair[2]
    result
)

fn xyz value stream =
    format "\t%\t%\t%" (formattedPrint value.x format:".9g") (formattedPrint value.y format:".9g") (formattedPrint value.z format:".9g") to:stream

fn note stream severity message =
    format "NOTE\t%\t%\n" severity (field message) to:stream

fn writeTriangles node pivotInverse stream =
(
    local clone = copy node
    try (
        convertToMesh clone
        local mesh = clone.mesh
        local channels = for ch = -2 to (meshop.getNumMaps mesh) - 1 where
            (meshop.getMapSupport mesh ch and meshop.getNumMapVerts mesh ch > 0) collect ch
        for i = 1 to getNumVerts clone do (
            format "TRIVERT" to:stream
            xyz ((in coordsys world (getVert clone i)) * pivotInverse) stream
            format "\n" to:stream
        )
        for i = 1 to getNumFaces mesh do (
            local face = getFace mesh i
            format "TRIFACE\t%\t%\t%\t%\t%\n" (getFaceMatID mesh i) (getFaceSmoothGroup mesh i) \
                (face.x as integer) (face.y as integer) (face.z as integer) to:stream
            for ch in channels do (
                local ids = meshop.getMapFace mesh ch i
                format "TRIMAP\t%\t%" ch i to:stream
                for id in #(ids.x, ids.y, ids.z) do xyz (meshop.getMapVert mesh ch (id as integer)) stream
                format "\n" to:stream
            )
        )
    ) catch (
        delete clone
        throw()
    )
    delete clone
)

fn writeEulerAnimation node stream =
(
    local rotation = try (node.rotation.controller) catch (undefined)
    if classOf rotation != Euler_XYZ or rotation.axisOrder != 1 then (
        if (try (rotation.isAnimated) catch (false)) do
            note stream "unsupported" "Animated rotation controller is not a native XYZ Euler track."
        return false
    )
    local tracks = for axis = 1 to 3 collect (getSubAnim rotation axis).controller
    local keyed = for track in tracks where numKeys track > 0 collect track
    if keyed.count == 0 do return false
    if getBeforeORT rotation != #constant or getAfterORT rotation != #constant do (
        note stream "unsupported" "Selected Euler controller uses an unmapped out-of-range mode."
        return false
    )
    for track in keyed do (
        if getBeforeORT track != #constant or getAfterORT track != #constant do (
            note stream "unsupported" "Selected Euler track uses an unmapped out-of-range mode."
            return false
        )
        for i = 1 to (numKeys track - 1) do (
            local a = getKey track i
            local b = getKey track (i + 1)
            if a.value != b.value and (a.outTangentType != #linear or b.inTangentType != #linear) do (
                note stream "unsupported" "Selected Euler track uses an unmapped tangent type."
                return false
            )
        )
    )
    local probes = #()
    local first = animationRange.start as integer
    local last = animationRange.end as integer
    for i = 0 to 20 do appendIfUnique probes ((first + (last - first) * i / 20.0) as integer)
    for axis = 1 to 3 do (
        local track = tracks[axis]
        if numKeys track == 0 then
            format "ANIM_EULER_STATIC\t%\t%\n" (axis - 1) (formattedPrint track.value format:".9g") to:stream
        else (
            for i = 1 to numKeys track do (
                local k = getKey track i
                local tick = k.time as integer
                appendIfUnique probes tick
                format "ANIM_EULER_KEY\t%\t%\t%\n" (axis - 1) (formattedPrint (tick / (ticksPerFrame as float)) format:".9g") (formattedPrint k.value format:".9g") to:stream
                if i > 1 do appendIfUnique probes (((tick + ((getKey track (i - 1)).time as integer)) / 2) as integer)
            )
        )
    )
    sort probes
    for tick in probes do at time (1f * (tick / (ticksPerFrame as float))) (
        format "ANIM_EULER_SAMPLE\t%" (formattedPrint (tick / (ticksPerFrame as float)) format:".9g") to:stream
        local tm = node.transform
        for row in #(tm.row1, tm.row2, tm.row3, tm.row4) do xyz row stream
        format "\n" to:stream
    )
    true
)

fn writePoly node pivotInverse stream =
(
    local faceCount = polyop.getNumFaces node
    local vertexCount = polyop.getNumVerts node
    if vertexCount == 0 or faceCount == 0 do throw "Evaluated polygon data has no faces"
    local channels = for ch = -2 to (polyop.getNumMaps node) - 1 where
        (polyop.getMapSupport node ch and polyop.getNumMapVerts node ch > 0) collect ch
    local needsTriangles = false
    for i = 1 to vertexCount do (
        format "VERT" to:stream
        xyz ((in coordsys world (polyop.getVert node i)) * pivotInverse) stream
        format "\n" to:stream
    )
    for i = 1 to polyop.getNumEdges node do (
        local endpoints = polyop.getEdgeVerts node i
        format "EDGE\t%\t%\n" endpoints[1] endpoints[2] to:stream
    )
    for i = 1 to faceCount do (
        local corners = polyop.getFaceVerts node i
        local distinct = #{}
        for id in corners do distinct[id] = true
        if distinct.numberSet != corners.count do needsTriangles = true
        format "FACE\t%\t%" (polyop.getFaceMatID node i) (polyop.getFaceSmoothGroup node i) to:stream
        for id in corners do format "\t%" id to:stream
        format "\n" to:stream
        for ch in channels do (
            local mapCorners = polyop.getMapFace node ch i
            if mapCorners != undefined and mapCorners.count > 0 do (
                format "MAP\t%\t%" ch i to:stream
                for id in mapCorners do xyz (polyop.getMapVert node ch id) stream
                format "\n" to:stream
            )
        )
    )
    if needsTriangles do writeTriangles node pivotInverse stream
)

fn writeEvaluated node pivotInverse stream =
(
    local clone = copy node
    try (
        convertToPoly clone
        writePoly clone pivotInverse stream
    ) catch (
        delete clone
        throw()
    )
    delete clone
)

fn writeCurve node pivotInverse stream =
(
    for key in getPropNames node where
        (matchPattern (key as string) pattern:"render_*" or findItem #(#steps, #optimize, #adaptive, #realWorldMapSize) key > 0) do (
        local value = try (getProperty node key) catch (undefined)
        if value != undefined do format "PROFILE\t%\t%\n" (field key) (field value) to:stream
    )
    local shape = node
    local clone = undefined
    if (classOf node.baseObject != Line and classOf node.baseObject != SplineShape) or node.modifiers.count > 0 do (
        clone = copy node
        shape = clone
    )
    try (
        if clone != undefined do convertToSplineShape clone
        for s = 1 to numSplines shape do (
            local closed = isClosed shape s
            local count = numKnots shape s
            format "SPLINE\t%\n" closed to:stream
            for k = 1 to count do (
                local segment = if (closed or k < count) then getSegmentType shape s k else #end
                format "KNOT\t%\t%" (getKnotType shape s k) segment to:stream
                xyz ((in coordsys world (getKnotPoint shape s k)) * pivotInverse) stream
                xyz ((in coordsys world (getInVec shape s k)) * pivotInverse) stream
                xyz ((in coordsys world (getOutVec shape s k)) * pivotInverse) stream
                format "\n" to:stream
            )
        )
    ) catch (
        if clone != undefined do delete clone
        throw()
    )
    if clone != undefined do delete clone
)

fn sharesObjectStack first second =
(
    if first.baseObject != second.baseObject or first.modifiers.count != second.modifiers.count do return false
    for i = 1 to first.modifiers.count where first.modifiers[i] != second.modifiers[i] do return false
    true
)

fn writeMaterialPilot mat stream pilotNames written autoMaterials subID =
(
    local isVray = classOf mat == VRayMtl
    local isStandard = classOf mat == Standardmaterial
    local isLight = classOf mat == VRayLightMtl
    local isArnoldSurface = (classOf mat as string) == "ai_standard_surface"
    if (not autoMaterials and (findItem pilotNames mat.name) == 0) or
        (not isVray and not isStandard and not isLight and not isArnoldSurface) do return false
    local id = getHandleByAnim mat
    if subID == undefined then
        format "MATERIAL_REF\t%\n" id to:stream
    else
        format "SUBMAT_REF\t%\t%\n" subID id to:stream
    if appendIfUnique written id do (
        local diffuseMap = if isVray then mat.texmap_diffuse else if isStandard then mat.diffuseMap else if isLight then mat.texmap else undefined
        local diffuseEnabled = if isVray then mat.texmap_diffuse_on else if isStandard then mat.diffuseMapEnable else if isLight then mat.texmap_on else false
        local diffuseAmount = if isVray then mat.texmap_diffuse_multiplier else if isStandard then mat.diffuseMapAmount else if isLight then 100 else 0
        local bumpMap = if isVray then mat.texmap_bump else if isStandard then mat.bumpMap else undefined
        local glossMap = if isVray then mat.texmap_reflectionGlossiness else undefined
        for key in getPropNames mat do (
            local value = try (getProperty mat key) catch (undefined)
            if value != undefined do format "MATERIAL_PARAM\t%\t%\t%\n" id (field key) (field value) to:stream
        )
        for slot = 1 to getNumSubTexmaps mat do (
            local map = getSubTexmap mat slot
            if map != undefined do (
                format "MATERIAL_MAP\t%\t%\t%\t%\n" id slot (field (getSubTexmapSlotName mat slot)) (field (classOf map)) to:stream
                if isLight and classOf map == VRayDirt do (
                    for key in getPropNames map do (
                        local value = try (getProperty map key) catch (undefined)
                        if value != undefined do format "MATERIAL_DIRT\t%\t%\t%\t%\n" id slot (field key) (field value) to:stream
                    )
                )
                if map == diffuseMap and classOf map == Bricks do (
                    local uv = map.coords
                    local transform = uv.UVTransform
                    local planarUV = uv.mappingType == 0 and uv.mapping == 0 and uv.UVW_Type == 0 and not uv.realWorldScale and
                        uv.U_Tile and uv.V_Tile and not uv.U_Mirror and not uv.V_Mirror and not uv.Noise_On and
                        uv.U_Angle == 0 and uv.V_Angle == 0
                    local hasMaps = false
                    for index = 1 to getNumSubTexmaps map where getSubTexmap map index != undefined do hasMaps = true
                    format "MATERIAL_TILES\t%\t%\t%\t%\t%\t%\t%" id slot uv.mapChannel planarUV diffuseEnabled diffuseAmount hasMaps to:stream
                    for vector in #(transform.row1, transform.row2, transform.row3, transform.row4) do xyz vector stream
                    format "\n" to:stream
                    for key in getPropNames map do (
                        local value = try (getProperty map key) catch (undefined)
                        if value != undefined do format "MATERIAL_TILE_PARAM\t%\t%\t%\n" id (field key) (field value) to:stream
                    )
                )
                local isNormal = (map == bumpMap and classOf map == Normal_Bump and map.method == 0 and
                    not map.flipred and not map.swap_rg and (not map.map2on or map.bump_map == undefined))
                local corrections = #()
                local bitmapMap = if isNormal then map.normal_map else map
                if map == diffuseMap or map == bumpMap do (
                    while classOf bitmapMap == Color_Correction and corrections.count < 8 do (
                        append corrections bitmapMap
                        bitmapMap = bitmapMap.map
                    )
                )
                if classOf bitmapMap == Bitmaptexture and (map == diffuseMap or map == bumpMap or map == glossMap) do (
                    local isBump = map == bumpMap and ((map != diffuseMap and map != glossMap) or
                        matchPattern (getSubTexmapSlotName mat slot) pattern:"*bump*")
                    local isGloss = map == glossMap and ((map != diffuseMap and map != bumpMap) or
                        matchPattern (getSubTexmapSlotName mat slot) pattern:"*glossiness*")
                    local bitmapTag = if isNormal then "MATERIAL_NORMAL_BITMAP" else if isGloss then "MATERIAL_GLOSS_BITMAP" else if isBump then "MATERIAL_BUMP_BITMAP" else "MATERIAL_BITMAP"
                    local enabled = if isGloss then mat.texmap_reflectionGlossiness_on else if not isBump then diffuseEnabled else if isVray then mat.texmap_bump_on else mat.bumpMapEnable
                    local amount = if isGloss then mat.texmap_reflectionGlossiness_multiplier else if not isBump then diffuseAmount else if isVray then mat.texmap_bump_multiplier else mat.bumpMapAmount
                    if isNormal do (
                        enabled = enabled and map.map1on
                        amount *= map.mult_spin
                    )
                    local uv = bitmapMap.coords
                    local affineUV = uv.mappingType == 0 and uv.mapping == 0 and uv.UVW_Type == 0 and not uv.realWorldScale and
                        uv.U_Tile and uv.V_Tile and not uv.U_Mirror and not uv.V_Mirror and not uv.Noise_On and
                        uv.U_Angle == 0 and uv.V_Angle == 0
                    local plainUV = affineUV and
                        uv.U_Offset == 0 and uv.V_Offset == 0 and uv.U_Tiling == 1 and uv.V_Tiling == 1 and
                        uv.W_Angle == 0
                    local bitmap = try (bitmapMap.bitmap) catch (undefined)
                    local resolved = if bitmap != undefined then bitmap.filename else ""
                    local replacement = maxOps.mxsCmdLineArgs[#materialBitmap]
                    if replacement != undefined do (
                        local expected = getFilenameFile bitmapMap.filename + getFilenameType bitmapMap.filename
                        local supplied = getFilenameFile replacement + getFilenameType replacement
                        if toLower expected == toLower supplied do resolved = replacement
                    )
                    local searchFolder = maxOps.mxsCmdLineArgs[#materialSearchFolder]
                    if (resolved == "" or not doesFileExist resolved) and searchFolder != undefined and bitmapMap.filename != "" do (
                        local filename = filenameFromPath bitmapMap.filename
                        local candidates = for folder in #("", "ref/", "textures/") where
                            doesFileExist (searchFolder + "/" + folder + filename) collect (searchFolder + "/" + folder + filename)
                        if candidates.count == 1 do resolved = candidates[1]
                    )
                    format "%\t%\t%\t%\t%\t%\t%\t%\t%\n" bitmapTag id slot (field bitmapMap.filename) (field resolved) uv.mapChannel plainUV enabled amount to:stream
                    if corrections.count > 0 do for index = corrections.count to 1 by -1 do (
                        local correction = corrections[index]
                        for key in getPropNames correction do (
                            local value = try (getProperty correction key) catch (undefined)
                            if value != undefined do format "MATERIAL_BITMAP_CORRECTION\t%\t%\t%\t%\t%\n" id bitmapTag (corrections.count - index) (field key) (field value) to:stream
                        )
                    )
                    if isNormal do format "MATERIAL_NORMAL_FLIP_GREEN\t%\t%\n" id map.flipgreen to:stream
                    if affineUV and not plainUV and not isNormal do (
                        local transform = uv.UVTransform
                        format "%_UV\t%" bitmapTag id to:stream
                        for vector in #(transform.row1, transform.row2, transform.row3, transform.row4) do xyz vector stream
                        format "\n" to:stream
                    )
                )
            )
        )
    )
    true
)

fn extractNode node stream pilotNames writtenMaterials analyzeOnly autoMaterials =
(
    local base = node.baseObject
    local category = superClassOf base
    local parentID = if node.parent == undefined then 0 else node.parent.handle
    local peers = #()
    InstanceMgr.GetInstances node &peers
    local peerIDs = for peer in peers where sharesObjectStack node peer collect peer.handle
    if (findItem peerIDs node.handle) == 0 do append peerIDs node.handle
    sort peerIDs
    local kind = case category of (
        GeometryClass: (if (classOf base == Targetobject) then "empty" else "mesh")
        Shape: "curve"
        default: "empty"
    )
    local visibleProfile = kind == "curve" and not node.isHidden and (
        (try (node.render_renderable) catch (false)) or (try (node.render_displayRenderMesh) catch (false))
    )
    if visibleProfile do kind = "profile"
    format "NODE\t%\t%\t%\t%\t%\t%\t%\t%\t%\t%\t%\t%\n" node.handle (field node.name) parentID (field node.layer.name) node.isHidden node.isFrozen (isGroupHead node) (isGroupMember node) peerIDs[1] kind (field (classOf base)) (field category) to:stream
    for peer in peers where (findItem peerIDs peer.handle) == 0 do
        format "INSTANCE_CANDIDATE\t%\n" peer.handle to:stream
    local tm = node.transform
    format "MATRIX" to:stream
    for row in #(tm.row1, tm.row2, tm.row3, tm.row4) do xyz row stream
    format "\n" to:stream
    if category == GeometryClass or category == Shape do (
        local renderable = try (if node.renderByLayer then node.layer.renderable else node.renderable) catch (undefined)
        if renderable != undefined do format "RENDERABLE\t%\n" renderable to:stream
        if node.material != undefined and classOf node.material == VRayLightMtl do
            format "EMITTER_VISIBILITY\t%\t%\t%\n" node.primaryVisibility node.secondaryVisibility node.backfaceCull to:stream
    )
    if category == camera or category == light do (
        for key in getPropNames base do (
            local value = try (getProperty base key) catch (undefined)
            if value != undefined do format "SHOT_PROP\t%\t%\n" (field key) (field value) to:stream
        )
        local target = try (node.target) catch (undefined)
        if target != undefined do format "SHOT_TARGET\t%\n" target.handle to:stream
        if category == light do (
            if classOf base == VRayLight and (findItem (getPropNames base) #units) == 0 do (
                local lightUnits = try (base.units) catch (undefined)
                if lightUnits != undefined do format "SHOT_PROP\tunits\t%\n" (field lightUnits) to:stream
            )
            local rgb = try (base.color) catch (undefined)
            if rgb != undefined do format "SHOT_COLOR\t%\t%\t%\n" rgb.r rgb.g rgb.b to:stream
            local included = try (node.includeList) catch (undefined)
            local excluded = try (node.excludeList) catch (undefined)
            local scope = try (node.inclExclType) catch (undefined)
            if included != undefined or (excluded != undefined and excluded.count > 0) do (
                local state = if included != undefined then "INCLUDE" else "EXCLUDE"
                local links = if included != undefined then included else excluded
                format "LIGHT_LINK\t%\t%" scope state to:stream
                for targetNode in links do
                    format "\t%" (if isValidNode targetNode then targetNode.handle else 0) to:stream
                format "\n" to:stream
            )
        )
    )
    for modifier in node.modifiers do format "MODIFIER\t%\n" (field (classOf modifier)) to:stream
    if node.material != undefined do (
        local mat = node.material
        format "MATERIAL\t%\t%\n" (field mat.name) (field (classOf mat)) to:stream
        format "AUDIT_MATERIAL\t%\n" (getHandleByAnim mat) to:stream
        if autoMaterials or pilotNames.count > 0 do writeMaterialPilot mat stream pilotNames writtenMaterials autoMaterials undefined
        if classOf mat == Multimaterial do (
            local seenIDs = #()
            for i = 1 to mat.materialList.count do (
                local subID = mat.materialIDList[i]
                local sub = mat.materialList[i]
                if not appendIfUnique seenIDs subID then
                    note stream "unsupported" ("Duplicate Multi/Sub-Object material ID " + (subID as string) + ". First slot retained.")
                else if sub != undefined do (
                    format "SUBMAT\t%\t%\t%\t%\n" subID (field sub.name) (field (classOf sub)) (getHandleByAnim sub) to:stream
                    if autoMaterials or pilotNames.count > 0 do writeMaterialPilot sub stream pilotNames writtenMaterials autoMaterials subID
                )
            )
        )
    )
    if analyzeOnly do return true
    local inversePivot = inverse tm
    case kind of (
        "mesh": (
            if classOf base == Editable_Poly and node.modifiers.count == 0 then
                writePoly node inversePivot stream
            else (
                note stream "fallback" "Evaluated polygon geometry. Parametric construction and modifier editability are deferred."
                writeEvaluated node inversePivot stream
            )
        )
        "curve": (
            if node.modifiers.count > 0 do note stream "approximation" "Curve reconstructed from evaluated spline. Modifier editability is deferred."
            writeCurve node inversePivot stream
        )
        "profile": (
            note stream "fallback" "Visible spline profile uses evaluated polygons. The editable spline is preserved separately."
            writeCurve node inversePivot stream
            writeEvaluated node inversePivot stream
        )
        "empty": (
            if category != light and category != camera and category != helper and classOf base != Targetobject then
                note stream "unsupported" "Converted to a hierarchy placeholder."
        )
    )
)

local sourcePath = maxOps.mxsCmdLineArgs[#source]
local packagePath = maxOps.mxsCmdLineArgs[#package]
local missingFiles = #(), missingPlugins = #(), missingRefs = #()
local loaded = loadMaxFile sourcePath quiet:true allowPrompts:false useFileUnits:true \
    missingExtFilesAction:#logmsg missingDLLsAction:#logmsg missingXRefsAction:#logmsg \
    missingExtFilesList:&missingFiles missingDLLsList:&missingPlugins missingXRefsList:&missingRefs
if not loaded do throw "Could not open the test copy"
local stream = createFile packagePath encoding:#utf8
format "MAXTOBLENDER\t1\n" to:stream
format "SOURCE\t%\t%\n" (field maxFileName) (field (maxVersion())) to:stream
format "SCENE\t%\t%\t%\t%\t%\t%\t%\t%\t%\t%\t%\n" \
    (formattedPrint (1.0 / units.decodeValue "1m") format:".9g") units.SystemType units.SystemScale units.DisplayType \
    ((animationRange.start as float) / ticksPerFrame) ((animationRange.end as float) / ticksPerFrame) ((sliderTime as float) / ticksPerFrame) \
    frameRate renderWidth renderHeight renderPixelAspect to:stream
format "RENDERER\t%\n" (field (classOf renderers.current)) to:stream
if matchPattern ((classOf renderers.current) as string) pattern:"V_Ray*" and isProperty renderers.current #gi_on do
    format "VRAY_GI\t%\n" renderers.current.gi_on to:stream
local shotCamera = try (viewport.getCamera()) catch (undefined)
if shotCamera != undefined do format "SHOT_CAMERA\t%\n" shotCamera.handle to:stream
local exposureControl = try (SceneExposureControl.exposureControl) catch (undefined)
if exposureControl != undefined and (classOf exposureControl as string) == "Physical_Camera_Exposure_Control" do (
    for key in #(#active, #use_physical_camera_controls, #use_global_ev, #ev_compensation, #physical_scale_mode, #physical_scale) do (
        local value = try (getProperty exposureControl key) catch (undefined)
        if value != undefined do format "EXPOSURE_PROP\t%\t%\n" (field key) (field value) to:stream
    )
)
try (
    if viewport.getType() == #view_persp do (
        local viewTM = viewport.getTM()
        format "VIEWPORT\t%" (field (viewport.getType())) to:stream
        for row in #(viewTM.row1, viewTM.row2, viewTM.row3, viewTM.row4) do xyz row stream
        format "\n" to:stream
    )
) catch (note stream "unsupported" ("Perspective viewport state: " + (getCurrentException())))
for item in missingFiles do note stream "missing" ("File: " + item)
for item in missingPlugins do note stream "missing_critical" ("Plugin: " + item)
for item in missingRefs do note stream "missing_critical" ("XRef: " + item)
try (
    for i = 1 to AssetManager.GetNumAssets() do (
        local asset = AssetManager.GetAssetByIndex i
        format "ASSET\t%\t%\t%\n" (field (asset.GetType())) (field (asset.GetFileName())) (field (asset.GetFullFilePath())) to:stream
    )
) catch (note stream "failure" ("Asset inventory: " + (getCurrentException())))
for i = 0 to LayerManager.count - 1 do (
    local layer = LayerManager.getLayer i
    local parent = layer.getParent()
    format "LAYER\t%\t%\t%\t%\n" (field layer.name) (if parent == undefined then "" else field parent.name) layer.isHidden layer.isFrozen to:stream
)
local nodes = objects as array
local materialPilot = maxOps.mxsCmdLineArgs[#materialPilot]
local pilotNames = if materialPilot == undefined then #() else filterString materialPilot ","
local writtenMaterials = #()
local analyzeOnly = maxOps.mxsCmdLineArgs[#analyzeOnly] == "true"
local autoMaterials = not analyzeOnly and maxOps.mxsCmdLineArgs[#autoMaterials] == "true"
local animationPattern = maxOps.mxsCmdLineArgs[#animationPattern]
for node in nodes do (
    try (
        extractNode node stream pilotNames writtenMaterials analyzeOnly autoMaterials
        if not analyzeOnly and (animationPattern == undefined or matchPattern node.name pattern:animationPattern) do
            writeEulerAnimation node stream
    ) catch (note stream "failure" ("Node " + (node.handle as string) + ": " + (getCurrentException())))
    format "ENDNODE\n" to:stream
)
if pilotNames.count > 0 and writtenMaterials.count == 0 do
    note stream "failure" ("No assigned supported material matched the pilot: " + materialPilot)
format "END\t%\n" nodes.count to:stream
close stream
format "EXTRACTION_COMPLETE %\n" nodes.count
)
