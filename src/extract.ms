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

fn extractNode node stream =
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
    if category == camera or category == light do (
        for key in getPropNames base do (
            local value = try (getProperty base key) catch (undefined)
            if value != undefined do format "SHOT_PROP\t%\t%\n" (field key) (field value) to:stream
        )
        local target = try (node.target) catch (undefined)
        if target != undefined do format "SHOT_TARGET\t%\n" target.handle to:stream
        if category == light do (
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
        if classOf mat == Multimaterial do (
            for i = 1 to mat.materialList.count where mat.materialList[i] != undefined do
                format "SUBMAT\t%\t%\n" mat.materialIDList[i] (field mat.materialList[i].name) to:stream
        )
    )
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
local shotCamera = try (viewport.getCamera()) catch (undefined)
if shotCamera != undefined do format "SHOT_CAMERA\t%\n" shotCamera.handle to:stream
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
for node in nodes do (
    try (extractNode node stream) catch (note stream "failure" ("Node " + (node.handle as string) + ": " + (getCurrentException())))
    format "ENDNODE\n" to:stream
)
format "END\t%\n" nodes.count to:stream
close stream
format "EXTRACTION_COMPLETE %\n" nodes.count
)
