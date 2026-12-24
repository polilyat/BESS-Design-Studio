function bess_concept_pde()
% Registered SI-unit cuboid with identified opposing faces and two mesh sizes.
assert(~isempty(which("femodel")), "BESS:PdeMissing", ...
    "Partial Differential Equation Toolbox is required.");
cfg = jsondecode(fileread("manifest.json"));
request = cfg.request;
side = reshape(cfg.sizeM,1,[]);
axis = find('xyz' == request.axis,1);
model = femodel(AnalysisType=string(request.analysis),Geometry=multicuboid(side(1),side(2),side(3)));
vertex = model.Geometry.Vertices;
low = min(vertex,[],1);
high = max(vertex,[],1);
assert(all(abs(high - low - side) < 1e-9), "BESS:PdeGeometry", "Cuboid dimensions do not match manifest.");
mid = (low + high)/2;
probe = repmat(mid,2,1);
probe(1,axis) = low(axis);
probe(2,axis) = high(axis);
face = nearestFace(model.Geometry,probe);
assert(face(1) ~= face(2), "BESS:PdeGeometry", "Cannot identify opposing cuboid faces.");

if request.analysis == "structuralStatic"
    model.MaterialProperties = materialProperties(YoungsModulus=request.material.youngsModulusPa, ...
        PoissonsRatio=request.material.poissonRatio);
    model.FaceBC(face(1)) = faceBC(Constraint="fixed");
    traction = zeros(1,3);
    traction(axis) = -request.load.pressurePa;
    model.FaceLoad(face(2)) = faceLoad(SurfaceTraction=traction);
else
    model.MaterialProperties = materialProperties(ThermalConductivity=request.material.conductivityWmK);
    model.FaceBC(face(1)) = faceBC(Temperature=request.load.fixedTemperatureK);
    model.FaceBC(face(2)) = faceBC(Temperature=request.load.loadedTemperatureK);
end

for level = 1:2
    model = generateMesh(model,Hmax=min(side)/(level+1));
    result = solve(model);
    values = struct("nodes",size(result.Mesh.Nodes,2));
    if request.analysis == "structuralStatic"
        values.maxDisplacementM = max(result.Displacement.Magnitude);
        values.maxStressPa = max(result.VonMisesStress);
        reaction = evaluateReaction(result,Face=face(1));
        values.reactionForceN = [reaction.Fx reaction.Fy reaction.Fz];
    else
        values.minTemperatureK = min(result.Temperature);
        values.maxTemperatureK = max(result.Temperature);
        values.midTemperatureK = interpolateTemperature(result,mid(1),mid(2),mid(3));
        values.fixedFaceHeatW = evaluateHeatRate(result,Face=face(1));
        values.loadedFaceHeatW = evaluateHeatRate(result,Face=face(2));
    end
    meshes(level) = values; %#ok<AGROW>
end
receipt = struct("inputSha256",cfg.inputSha256,"version",version, ...
    "fixedFace",face(1),"loadedFace",face(2),"meshes",meshes);
file = fopen("status.json","w");
cleanup = onCleanup(@() fclose(file));
fprintf(file,"%s",jsonencode(receipt));
end
