function bess_module_2s1p()
% Build and solve a registered Battery Builder module in an electrical test circuit.
cfg = jsondecode(fileread("manifest.json"));
run("check_reference_control.m");
assert(~isempty(which("ee_lib")), "BESS:ElectricalMissing", ...
    "Simscape Electrical is required to run this case.");
load_system("ee_lib");
load_system("fl_lib");
load_system("nesl_utility");
V = @(value, unit) simscape.Value(value, unit);
geometry = batteryCylindricalGeometry(V(cfg.heightM,"m"),V(cfg.radiusM,"m"));
cellModel = batteryCell(geometry,Mass=V(cfg.massKg,"kg"));
cellModel.CellModelOptions.BlockParameters.ThermalModel = "LumpedThermalMass";
assembly = batteryParallelAssembly(cellModel,1,ModelResolution="Detailed");
batteryModuleModel = batteryModule(assembly,2,Name="Module2S1P",ModelResolution="Detailed", ...
    InterParallelAssemblyGap=V(cfg.gapM,"m"));
batteryModuleModel.AmbientThermalPath = "CellBasedThermalResistance";
batteryModuleModel.InterCellThermalPath = "on";
assert(batteryModuleModel.NumModels == 2 && batteryModuleModel.NumInterParallelAssemblyThermalConnections == 1);
buildBattery(batteryModuleModel,LibraryName="bess_lgm50",Verbose="off");
load_system("bess_lgm50_lib");

mdl = "bess_lgm50_testbench";
new_system(mdl);
cleanup = onCleanup(@() close_system(mdl,0));
set_param(mdl,"Solver","ode15s","StopTime",string(cfg.durationS),"MaxStep","1","RelTol","1e-7");
block = @(library,name,x,y) add_block(library,mdl+"/"+name,Position=[x,y,x+65,y+50]);
modulePath = "bess_lgm50_lib/Module2S1P";
breakerPath = "ee_lib/Switches & Breakers/Circuit Breaker";
thermal = "fl_lib/Thermal/";
electrical = "fl_lib/Electrical/";

module = block(modulePath,"Module",235,150);
set_param(module,"BatteryCapacityCell",string(cfg.capacityAh), ...
    "SOCBreakpointsCell",mat2str(cfg.soc'),"ResistanceSOCBreakpointsCell",mat2str(cfg.soc'), ...
    "TemperatureBreakpointsCell","[273.15 298.15 323.15]", ...
    "ResistanceTemperatureBreakpointsCell","[273.15 298.15 323.15]", ...
    "OpenCircuitVoltageThermalCell",mat2str(repmat(cfg.ocvV,1,3)), ...
    "R0ThermalCell",mat2str(repmat(cfg.resistanceOhm,1,3)), ...
    "BatteryThermalMassCell",string(cfg.thermalCapacityJK), ...
    "AmbientResistance",string(cfg.thermalResistanceKW), ...
    "InterParallelAssemblyThermalResistance",string(cfg.intercellResistanceKW), ...
    "socCell_specify","on","socCell",mat2str([cfg.initialSoc;cfg.initialSoc]), ...
    "batteryTemperature_specify","on","batteryTemperature",mat2str([cfg.ambientK;cfg.ambientK]));

breaker = ports(block(breakerPath,"CircuitBreaker",365,80));
current = ports(block(electrical+"Electrical Sources/Controlled Current Source","Discharge",515,170));
ground = ports(block(electrical+"Electrical Elements/Electrical Reference","ElectricalReference",345,250));
voltage = ports(block(electrical+"Electrical Sensors/Voltage Sensor","ModuleVoltage",365,170));
solver = ports(block("nesl_utility/Solver Configuration","Solver",510,255));
ambient = block(thermal+"Thermal Sources/Temperature Source","Ambient",100,175);
set_param(ambient,"temperature",string(cfg.ambientK),"temperature_unit","K");
battery = ports(module);
ambientPorts = ports(ambient);

input(mdl,block,"LoadCommand",-cfg.currentA,"A",current.RConn(1),620,185);
input(mdl,block,"BreakerCommand",0,"V",breaker.LConn(1),100,85);
% The generated library's detailed module owns the internal series net.
terminals = struct("modulePositive",battery.LConn(2),"moduleNegative",battery.RConn, ...
    "breakerInput",breaker.LConn(2),"breakerOutput",breaker.RConn,"loadPositive",current.LConn, ...
    "loadNegative",current.RConn(2),"voltagePositive",voltage.LConn,"voltageNegative",voltage.RConn(2), ...
    "electricalGround",ground.LConn,"solverReference",solver.RConn);
for network = cfg.nets'
    aliases = string(network.simscape);
    for next = 2:numel(aliases)
        wire(mdl,terminals.(aliases(1)),terminals.(aliases(next)));
    end
end
wire(mdl,battery.LConn(1),ambientPorts.LConn);

set_param(mdl,"SimscapeLogType","all","SimscapeLogName","simlog","SimscapeLogLimitData","off");
save_system(mdl,mdl+".slx");
simulation = sim(mdl);
log = simulation.get("simlog");
time = (0:cfg.durationS)';
soc = sample(log.Module.socCell,"1",time);
cellVoltage = sample(log.Module.batteryVoltage,"V",time);
cellCurrent = -sample(log.Module.batteryCurrent,"A",time);
temperature = sample(log.Module.batteryTemperature,"K",time);
moduleVoltage = sample(log.ModuleVoltage.V,"V",time);
heat = cellCurrent.^2 .* interp1(cfg.soc,cfg.resistanceOhm,soc,"linear","extrap");
values = [time,moduleVoltage,cellCurrent(:,1),cellVoltage,soc,temperature,heat];
assert(all(isfinite(values),"all"));
writematrix(values,"traces.csv");
metadata = struct("version",string(version),"models",batteryModuleModel.NumModels, ...
    "moduleBlock",modulePath,"breakerBlock",breakerPath,"inputSha256",cfg.inputSha256,"controlScansChecked",controlScansChecked);
fid = fopen("status.json","w","n","UTF-8");
statusCleanup = onCleanup(@() fclose(fid));
fprintf(fid,"%s",jsonencode(metadata));
end

function p = ports(block)
p = get_param(block,"PortHandles");
end

function wire(mdl,a,b)
add_line(mdl,a,b,"autorouting","on");
end

function input(mdl,block,name,value,unit,physicalPort,x,y)
constant = block("simulink/Sources/Constant",name,x,y);
set_param(constant,"Value",string(value));
converter = block("nesl_utility/Simulink-PS Converter",name+"PS",x+90,y);
set_param(converter,"Unit",unit);
converterPorts = ports(converter);
constantPorts = ports(constant);
wire(mdl,constantPorts.Outport,converterPorts.Inport);
wire(mdl,converterPorts.RConn,physicalPort);
end

function values = sample(node,unit,time)
trace = node.series;
[uniqueTime, idx] = unique(trace.time,"last");
allValues = trace.values(unit);
values = interp1(uniqueTime,allValues(idx,:),time);
end
