function count = bess_control_scan(inputs, expected)
% Run the reference controller at fixed scan intervals with a Unit Delay for state.
mdl = "bess_reference_control";
new_system(mdl);
cleanup = onCleanup(@() close_system(mdl,0));
set_param(mdl,"Solver","FixedStepDiscrete","FixedStep","1","StopTime",string(size(inputs,1)-1));
model = get_param(mdl,"ModelWorkspace");
assignin(model,"controlInputs",inputs);
add_block("simulink/Sources/From Workspace",mdl+"/Input",Position=[25,100,125,130], ...
    VariableName="controlInputs",SampleTime="1",Interpolate="off",OutputAfterFinalValue="Holding final value");
inputCount = size(inputs,2)-1;
outputCount = size(expected,2);
add_block("simulink/Signal Routing/Demux",mdl+"/InputSignals",Position=[165,80,170,280],Outputs=string(inputCount));
add_block("simulink/User-Defined Functions/MATLAB Function",mdl+"/Control",Position=[245,55,435,300]);
chart = find(sfroot,"-isa","Stateflow.EMChart","Path",mdl+"/Control");
chart.Script = fileread("studio_reference_control.m");
add_block("simulink/Discrete/Unit Delay",mdl+"/PreviousState",Position=[190,15,225,45], ...
    SampleTime="1",InitialCondition="0");
add_block("simulink/Signal Routing/Mux",mdl+"/OutputSignals",Position=[510,75,515,290],Inputs=string(outputCount));
add_block("simulink/Sinks/To Workspace",mdl+"/Output",Position=[555,100,665,130], ...
    VariableName="controlOutput",SaveFormat="Array",SampleTime="1");
add_line(mdl,"Input/1","InputSignals/1",autorouting="on");
add_line(mdl,"PreviousState/1","Control/1",autorouting="on");
add_line(mdl,"Control/1","PreviousState/1",autorouting="on");
for port = 1:inputCount
    add_line(mdl,"InputSignals/"+port,"Control/"+(port+1),autorouting="on");
end
for port = 1:outputCount
    if ismember(port,2:4)
        converter = "OutputDouble"+port;
        add_block("simulink/Signal Attributes/Data Type Conversion",mdl+"/"+converter, ...
            Position=[458,48*port+8,491,48*port+31],OutDataTypeStr="double");
        add_line(mdl,"Control/"+port,converter+"/1",autorouting="on");
        add_line(mdl,converter+"/1","OutputSignals/"+port,autorouting="on");
    else
        add_line(mdl,"Control/"+port,"OutputSignals/"+port,autorouting="on");
    end
end
add_line(mdl,"OutputSignals/1","Output/1",autorouting="on");
save_system(mdl,mdl+".slx");
actual = sim(mdl).get("controlOutput");
assert(isequal(actual,expected),"BESS:ControlMismatch","Simulink output disagrees with the reference scan.");
count = size(actual,1);
end
