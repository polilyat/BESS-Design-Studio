function controls = bess_powerstack_control(initial, limits)
% Each scan receives every cell voltage and temperature plus one EMS request.
v = initial(4:5:end);
t = initial(7:5:end);
mdl = "bess_pack_bmu_ems";
new_system(mdl);
cleanup = onCleanup(@() close_system(mdl,0));
set_param(mdl,"Solver","FixedStepDiscrete","FixedStep","1","StopTime","15");
voltage = repmat(v,16,1);
temperature = repmat(t,16,1);
voltage(2,7) = limits.maxV + 0.01;
voltage(5,18) = limits.minV - 0.01;
temperature(7,29) = limits.maxK + 1;
voltage(15,42) = max(v) + limits.balanceDeltaV + 0.001;
sensor = ones(16,1);
sensor(9) = 0;
comms = ones(16,1);
comms(11) = 0;
age = zeros(16,1);
age(13) = limits.maxAgeS + 1;
reset = zeros(16,1);
reset([4 6 8 10 12 14]) = 1;
dispatchCurrent = [100;repmat(50,13,1);-100;0];
% Last row verifies power-to-current conversion at pack voltage.
requestPower = dispatchCurrent .* sum(voltage,2);
requestPower(end) = -2000;
inputs = [(0:15)', voltage,temperature,sensor,comms,age,reset,requestPower];
model = get_param(mdl,"ModelWorkspace");
assignin(model,"controlInputs",inputs);
add_block("simulink/Sources/From Workspace",mdl+"/Input",Position=[20,95,130,125], ...
    VariableName="controlInputs",SampleTime="1",Interpolate="off",OutputAfterFinalValue="Holding final value");
add_block("simulink/User-Defined Functions/MATLAB Function",mdl+"/BMU_EMS",Position=[230,75,425,145]);
chart = find(sfroot,"-isa","Stateflow.EMChart","Path",mdl+"/BMU_EMS");
chart.Script = sprintf(strjoin([
    "function [latch, result] = step(input, previous)"
    "v = input(1:64);"
    "t = input(65:128);"
    "bad = min(v) < %.10g || max(v) > %.10g || max(t) > %.10g || input(129) < 1 || input(130) < 1 || input(131) > %.10g;"
    "latch = double(bad || (previous ~= 0 && input(132) < 1));"
    "discharge = (1-latch) * %.10g;"
    "charge = (1-latch) * %.10g;"
    "dispatch = min(discharge, max(-charge, input(133) / max(1,sum(v))));"
    "balanced = (1-latch) * double(sum(v - min(v) > %.10g));"
    "result = [discharge; charge; dispatch; latch; balanced];"
    "end"
    ],newline),limits.minV,limits.maxV,limits.maxK,limits.maxAgeS,limits.dischargeA,limits.chargeA,limits.balanceDeltaV);
add_block("simulink/Discrete/Unit Delay",mdl+"/PreviousFault",Position=[175,30,210,60], ...
    SampleTime="1",InitialCondition="0");
add_block("simulink/Sinks/To Workspace",mdl+"/Output",Position=[485,100,585,130], ...
    VariableName="controlOutput",SaveFormat="Array",SampleTime="1");
add_line(mdl,"Input/1","BMU_EMS/1",autorouting="on");
add_line(mdl,"PreviousFault/1","BMU_EMS/2",autorouting="on");
add_line(mdl,"BMU_EMS/1","PreviousFault/1",autorouting="on");
add_line(mdl,"BMU_EMS/2","Output/1",autorouting="on");
save_system(mdl,mdl+".slx");
data = sim(mdl).get("controlOutput");
controls = reshape(data,5,[])';
end
