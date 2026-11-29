function bess_thermal_fixture(outputDir)
% Build the Battery Builder visual model and solve a separate reference heat network.
if ~isfolder(outputDir), mkdir(outputDir); end
oldFolder = cd(outputDir);
folderCleanup = onCleanup(@() cd(oldFolder));
cfg = jsondecode(fileread("simscape-thermal.json"));
if isempty(which('batteryModule'))
    error("BESS:BatteryMissing","Simscape Battery is required for this registered fixture.");
end
V = @(value, units) simscape.Value(value, units);
pouch = batteryPouchGeometry(V(cfg.heightM,"m"), V(cfg.lengthM,"m"), ...
    V(cfg.thicknessM,"m"), TabLocation="Opposed");
cellModel = batteryCell(pouch,Mass=V(cfg.massKg,"kg"));
cellModel.CellModelOptions.BlockParameters.ThermalModel = "LumpedThermalMass";
assembly = batteryParallelAssembly(cellModel,1,ModelResolution="Detailed");
mod = batteryModule(assembly,3,InterParallelAssemblyGap=V(cfg.gapM,"m"),ModelResolution="Detailed");
assert(mod.NumModels == 3);
buildBattery(mod,LibraryName="bess_demo_module",Verbose="off");
save("bess_battery_layout.mat","mod");
fig = figure(Visible="off",Color="white",Position=[0,0,1000,580]);
batteryChart(fig,mod);
drawnow;
exportgraphics(fig,"battery_layout.png",Resolution=140);
close(fig);

mdl = "bess_thermal_reference";
load_system("fl_lib");
load_system("nesl_utility");
new_system(mdl);
modelCleanup = onCleanup(@() close_system(mdl,0));
set_param(mdl, "Solver","ode15s","StopTime", num2str(cfg.durationS), ...
    "MaxStep","1","RelTol","1e-7");
thermal = "fl_lib/Thermal/";
block = @(library,name,x,y) add_block(library,mdl+"/"+name,Position=[x,y,x+55,y+40]);
solver = ports(block("nesl_utility/Solver Configuration","Solver",30,130));
source = block(thermal+"Thermal Sources/Temperature Source","FixedAmbient",140,260);
set_param(source,"temperature",num2str(cfg.ambientK),"temperature_unit","K");
ambient = ports(source);
wire(mdl,ambient.LConn,solver.RConn);
heater = block(thermal+"Thermal Sources/Heat Flow Rate Source","HeatInput",135,115);
set_param(heater,"heat_flow",num2str(cfg.heatW),"heat_flow_unit","W");
heat = ports(heater);
% Simulink exposes the source B port as LConn and its A port as RConn.
wire(mdl,ambient.LConn,heat.RConn);
cells = zeros(1,3);
for i = 1:3
    mass = block(thermal+"Thermal Elements/Thermal Mass","Mass"+i,230+180*i,95);
    set_param(mass,"mass",num2str(cfg.massKg),"mass_unit","kg","sp_heat",num2str(cfg.specificHeatJKgK), ...
        "sp_heat_unit","J/(kg*K)","T_specify","on","T_priority","High","T",num2str(cfg.ambientK),"T_unit","K");
    terminal = ports(mass);
    cells(i) = terminal.LConn;
    loss = block(thermal+"Thermal Elements/Thermal Resistance","Ambient"+i,230+180*i,230);
    set_param(loss,"resistance",num2str(cfg.toAmbientKW),"resistance_unit","K/W");
    branch = ports(loss);
    wire(mdl,cells(i),branch.LConn);
    wire(mdl,branch.RConn,ambient.LConn);
end
wire(mdl,heat.LConn,cells(1));
for i = 1:2
    contact = block(thermal+"Thermal Elements/Thermal Resistance","Contact"+i,300+180*i,165);
    set_param(contact,"resistance",num2str(cfg.betweenCellsKW),"resistance_unit","K/W");
    joint = ports(contact);
    wire(mdl,cells(i),joint.LConn);
    wire(mdl,joint.RConn,cells(i+1));
end
set_param(mdl,"SimscapeLogType","all","SimscapeLogName","simlog");
save_system(mdl,fullfile(outputDir,mdl+".slx"));
out = sim(mdl);
log = out.get("simlog");
time = (0:cfg.durationS)';
temperature = zeros(numel(time),3);
for i = 1:3
    trace = log.("Mass"+i).T.series;
    temperature(:,i) = interp1(trace.time,trace.values("K"),time);
end
assert(all(isfinite(temperature),"all"));
writematrix([time,temperature],"thermal.csv");
fid=fopen("status.json","w","n","UTF-8");
statusCleanup=onCleanup(@() fclose(fid));
fprintf(fid,"%s",jsonencode(struct("version",string(version),"models",mod.NumModels)));
end

function result = ports(block)
result = get_param(block,"PortHandles");
end

function wire(model,a,b)
add_line(model,a,b,"autorouting","on");
end
