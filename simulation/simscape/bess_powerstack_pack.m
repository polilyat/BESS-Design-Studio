function bess_powerstack_pack()
cfg = jsondecode(fileread("manifest.json"));
load_system("batt_lib");
load_system("ee_lib");
load_system("fl_lib");
load_system("nesl_utility");
cellLibrary = namedBlock("batt_lib","^Battery Equivalent.*Circuit$");
currentLibrary = namedBlock("fl_lib","^Controlled Current.*Source$");
convLibrary = namedBlock("fl_lib","^Convective Heat.*Transfer$");
mdl = "bess_lic_64s1p";
new_system(mdl);
cleanup = onCleanup(@() close_system(mdl,0));
set_param(mdl,"Solver","ode15s","StopTime",string(cfg.durationS),"MaxStep","0.5","RelTol","1e-7");
block = @(library,name,x,y) add_block(library,mdl+"/"+name,Position=[x,y,x+65,y+45]);
ports = @(item) get_param(item,"PortHandles");
electrical = "fl_lib/Electrical/";
thermal = "fl_lib/Thermal/";

loadSource = ports(block(currentLibrary,"Load",740,80));
voltage = ports(block(electrical+"Electrical Sensors/Voltage Sensor","PackVoltage",740,185));
ground = ports(block(electrical+"Electrical Elements/Electrical Reference","Ground",740,290));
solver = ports(block("nesl_utility/Solver Configuration","Solver",740,395));
ambient = block(thermal+"Thermal Sources/Temperature Source","Coolant",740,500);
set_param(ambient,"temperature",string(cfg.coolantK),"temperature_unit","K");
coolant = ports(ambient);
fuseblock = block(electrical+"Electrical Elements/Resistor","Fuse",555,80);
set_param(fuseblock,"R",string(cfg.fuseOhm),"R_unit","Ohm");
fuse = ports(fuseblock);
loadCommand = block("simulink/Sources/From Workspace","LoadCommand",970,80);
assignin(get_param(mdl,"ModelWorkspace"),"currentProfile",[cfg.profile(:,1),-cfg.profile(:,2)]);
set_param(loadCommand,"VariableName","currentProfile","Interpolate","on");
converter = block("nesl_utility/Simulink-PS Converter","CurrentCommand",865,80);
set_param(converter,"Unit","A");
loadControl = ports(converter);
command = ports(loadCommand);
wire(mdl,command.Outport,loadControl.Inport);
wire(mdl,loadControl.RConn,loadSource.RConn(1));

terminals = containers.Map('KeyType','char','ValueType','any');
terminals([cfg.packId '-BAT' char(8722)]) = [loadSource.RConn(2),voltage.RConn(2),ground.LConn,solver.RConn];
terminals([cfg.packId '-BAT+']) = [loadSource.LConn,voltage.LConn];
terminals([cfg.packId '-fuse-in']) = fuse.LConn;
terminals([cfg.packId '-fuse-out']) = fuse.RConn;
data = cfg.cellData;
for i = 1:numel(cfg.cells)
    part = cfg.cells(i);
    name = replace(string(part.id),"-","_");
    x = 85 + 270 * floor((i - 1) / 32);
    y = 80 + 85 * mod(i - 1,32);
    cellBlock = block(cellLibrary,name,x,y);
    set_param(cellBlock,"ThermalModel","simscape.battery.enum.cells.BatteryThermalModel.LumpedThermalMass", ...
        "BatteryCapacity",string(data.capacityAh),"SOCBreakpoints",mat2str(data.ocvSoc'), ...
        "TemperatureBreakpoints",mat2str(data.temperatureK'),"OpenCircuitVoltageThermal",mat2str(data.ocvV), ...
        "ResistanceSOCBreakpoints",mat2str(data.resistanceSoc'), ...
        "ResistanceTemperatureBreakpoints",mat2str(data.temperatureK'),"R0Thermal",mat2str(data.r0Ohm), ...
        "RCPairs","simscape.battery.enum.cells.RCPairs.rc1","R1Thermal",mat2str(data.r1Ohm), ...
        "Tau1Thermal",mat2str(data.tau1S),"BatteryThermalMass",string(cfg.thermalMassJK), ...
        "ReversibleHeatModel","simscape.battery.enum.cells.ReversibleHeatModel.EntropicCoefficient", ...
        "EntropicCoefficient",mat2str(data.entropyVK'*1000),"EntropicCoefficient_unit","mV/K", ...
        "stateOfCharge_specify","on","stateOfCharge",string(cfg.initialSoc), ...
        "batteryTemperature_specify","on","batteryTemperature",string(cfg.coolantK));
    cellPorts = ports(cellBlock);
    terminals([part.id '-P']) = cellPorts.LConn;
    terminals([part.id '-N']) = cellPorts.RConn(1);
    convection = block(convLibrary,name+"_plate",x+110,y);
    set_param(convection,"area","1","heat_tr_coeff",string(cfg.thermalConductanceWK(i)));
    bridge = ports(convection);
    wire(mdl,cellPorts.RConn(2),bridge.LConn);
    wire(mdl,coolant.LConn,bridge.RConn);
end
for i = 1:numel(cfg.nets)
    handles = values(terminals,cfg.nets(i).terminals);
    handles = [handles{:}];
    for next = 2:numel(handles)
        wire(mdl,handles(1),handles(next));
    end
end

set_param(mdl,"SimscapeLogType","all","SimscapeLogName","simlog","SimscapeLogLimitData","off");
save_system(mdl,mdl+".slx");
simulation = sim(mdl);
log = simulation.get("simlog");
time = (0:cfg.durationS)';
samples = zeros(numel(time),3+numel(cfg.cells)*5);
samples(:,1:3) = [time,sample(log.PackVoltage.V,"V",time),-sample(log.Load.i,"A",time)];
for i = 1:numel(cfg.cells)
    node = log.(replace(string(cfg.cells(i).id),"-","_"));
    idx = 4 + (i-1)*5;
    samples(:,idx:idx+4) = [sample(node.batteryVoltage,"V",time),-sample(node.batteryCurrent,"A",time), ...
        sample(node.stateOfCharge,"1",time),sample(node.batteryTemperature,"K",time), ...
        sample(node.heatGenerationRate,"W",time)];
end
assert(all(isfinite(samples),"all"));
writematrix(samples,"traces.csv");
controls = bess_powerstack_control(samples(1,:),cfg.controlLimits);
metadata = struct("version",string(version),"model",mdl,"models",numel(cfg.cells), ...
    "physicalNets",numel(cfg.nets),"revisionId",cfg.revisionId,"draftHash",cfg.draftHash, ...
    "inputSha256",cfg.inputSha256,"netlistSha256",cfg.netlistSha256,"packId",cfg.packId, ...
    "controlModel","bess_pack_bmu_ems","controls",controls);
fid = fopen("status.json","w","n","UTF-8");
statusCleanup = onCleanup(@() fclose(fid));
fprintf(fid,"%s",jsonencode(metadata));
end

function library = namedBlock(system,expression)
matches = find_system(system,SearchDepth=3,RegExp="on",Name=expression);
assert(isscalar(matches));
library = matches{1};
end

function wire(mdl,a,b)
add_line(mdl,a,b,"autorouting","on");
end

function result = sample(node,unit,time)
trace = node.series;
[uniqueTime,idx] = unique(trace.time,"last");
data = trace.values(unit);
result = interp1(uniqueTime,data(idx,:),time);
end
