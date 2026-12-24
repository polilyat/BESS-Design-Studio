function bess_module_4s2p()
% Build each cell and each ideal busbar net from the frozen Studio draft.
cfg = jsondecode(fileread("manifest.json"));
load_system("batt_lib");
load_system("ee_lib");
load_system("fl_lib");
load_system("nesl_utility");
cellLibrary = find_system("batt_lib",SearchDepth=2,RegExp="on",Name="^Battery Equivalent.*Circuit$");
currentLibrary = find_system("fl_lib",SearchDepth=3,RegExp="on",Name="^Controlled Current.*Source$");
convectionLibrary = find_system("fl_lib",SearchDepth=3,RegExp="on",Name="^Convective Heat.*Transfer$");
assert(isscalar(cellLibrary) && isscalar(currentLibrary) && isscalar(convectionLibrary));
mdl = "bess_topwell_4s2p";
new_system(mdl);
cleanup = onCleanup(@() close_system(mdl,0));
set_param(mdl,"Solver","ode15s","StopTime",string(cfg.durationS),"MaxStep","1","RelTol","1e-7");
block = @(library,name,x,y) add_block(library,mdl+"/"+name,Position=[x,y,x+65,y+50]);
ports = @(item) get_param(item,"PortHandles");
electrical = "fl_lib/Electrical/";
thermal = "fl_lib/Thermal/";
loadSource = ports(block(currentLibrary{1},"Load",710,80));
voltage = ports(block(electrical+"Electrical Sensors/Voltage Sensor","ModuleVoltage",710,195));
ground = ports(block(electrical+"Electrical Elements/Electrical Reference","Ground",710,310));
solver = ports(block("nesl_utility/Solver Configuration","Solver",710,400));
ambientBlock = block(thermal+"Thermal Sources/Temperature Source","Ambient",710,480);
set_param(ambientBlock,"temperature",string(cfg.ambientK),"temperature_unit","K");
ambient = ports(ambientBlock);
loadCommand = block("simulink/Sources/Constant","LoadCommand",915,80);
set_param(loadCommand,"Value",string(-cfg.currentA));
converter = block("nesl_utility/Simulink-PS Converter","CurrentCommand",825,80);
set_param(converter,"Unit","A");
loadControl = ports(converter);
command = ports(loadCommand);
wire(mdl,command.Outport,loadControl.Inport);
wire(mdl,loadControl.RConn,loadSource.RConn(1));

terminals = containers.Map('KeyType','char','ValueType','any');
terminals('module-pack-negative') = [loadSource.RConn(2),voltage.RConn(2),ground.LConn,solver.RConn];
terminals('module-pack-positive') = [loadSource.LConn,voltage.LConn];
for i = 1:numel(cfg.cells)
    part = cfg.cells(i);
    name = replace(string(part.id),"-","_");
    x = 125 + 265 * (part.position(1) - cfg.cells(1).position(1)) / 0.1;
    y = 80 + 95 * (i - 1);
    cellBlock = block(cellLibrary{1},name,x,y);
    set_param(cellBlock,"ThermalModel","simscape.battery.enum.cells.BatteryThermalModel.LumpedThermalMass", ...
        "BatteryCapacity",string(cfg.capacityAh),"SOCBreakpoints","[0 1]","ResistanceSOCBreakpoints","[0 1]", ...
        "TemperatureBreakpoints","[273.15 298.15 323.15]","ResistanceTemperatureBreakpoints","[273.15 298.15 323.15]", ...
        "OpenCircuitVoltageThermal",mat2str(ones(2,3)*cfg.openCircuitV), ...
        "R0Thermal",mat2str(ones(2,3)*cfg.resistanceOhm), ...
        "BatteryThermalMass",string(cfg.cellMassKg*cfg.specificHeatJKgK), ...
        "stateOfCharge_specify","on","stateOfCharge",string(cfg.initialSoc), ...
        "batteryTemperature_specify","on","batteryTemperature",string(cfg.ambientK));
    cellPorts = ports(cellBlock);
    terminals([part.id '-positive']) = cellPorts.LConn;
    terminals([part.id '-negative']) = cellPorts.RConn(1);
    convection = block(convectionLibrary{1},name+"_ambient",x+140,y);
    partGeometry = cfg.thermalGeometry.(matlab.lang.makeValidName(part.id));
    set_param(convection,"area",string(partGeometry.sideAreaM2), ...
        "heat_tr_coeff",string(cfg.ambientCoefficientWM2K));
    convectionPorts = ports(convection);
    wire(mdl,cellPorts.RConn(2),convectionPorts.LConn);
    wire(mdl,ambient.LConn,convectionPorts.RConn);
end
for i = 1:numel(cfg.nets)
    net = cfg.nets(i);
    physical = values(terminals,net.terminals);
    handles = [physical{:}];
    for next = 2:numel(handles)
        wire(mdl,handles(1),handles(next));
    end
end
set_param(mdl,"SimscapeLogType","all","SimscapeLogName","simlog","SimscapeLogLimitData","off");
save_system(mdl,mdl+".slx");
simulation = sim(mdl);
log = simulation.get("simlog");
time = (0:cfg.durationS)';
samples = zeros(numel(time),3+numel(cfg.cells)*4);
samples(:,1:3) = [time,sample(log.ModuleVoltage.V,"V",time),-sample(log.Load.i,"A",time)];
for i = 1:numel(cfg.cells)
    node = log.(replace(string(cfg.cells(i).id),"-","_"));
    idx = 4 + (i-1)*4;
    samples(:,idx:idx+3) = [sample(node.batteryVoltage,"V",time),-sample(node.batteryCurrent,"A",time), ...
        sample(node.stateOfCharge,"1",time),sample(node.batteryTemperature,"K",time)];
end
assert(all(isfinite(samples),"all"));
writematrix(samples,"traces.csv");
metadata = struct("version",string(version),"model",mdl,"models",numel(cfg.cells), ...
    "physicalNets",numel(cfg.nets),"revisionId",cfg.revisionId,"draftHash",cfg.draftHash, ...
    "inputSha256",cfg.inputSha256,"netlistSha256",cfg.netlistSha256);
fid = fopen("status.json","w","n","UTF-8");
statusCleanup = onCleanup(@() fclose(fid));
fprintf(fid,"%s",jsonencode(metadata));
end

function wire(mdl,a,b)
add_line(mdl,a,b,"autorouting","on");
end

function result = sample(node,unit,time)
trace = node.series;
[uniqueTime, idx] = unique(trace.time,"last");
data = trace.values(unit);
result = interp1(uniqueTime,data(idx,:),time);
end
