import assert from 'node:assert/strict';
import test from 'node:test';
import { copyInstanceBranch, instanceBranch } from '../src/features/design-workspace/cadInstanceTree.ts';
import type { CadModel } from '../src/features/design-workspace/contracts.ts';

const model:CadModel={definitions:[],instances:[
  {id:'B',definitionId:'part',parentId:'A',positionMm:[100,25,0],yawDeg:90},
  {id:'remote',definitionId:'part',positionMm:[0,0,100],yawDeg:0},
  {id:'A',definitionId:'group',anchorPortId:'S',positionMm:[0,0,0],yawDeg:45},
]};

test('copies a nested branch by ID with its local orientations, constraints and shared definitions',()=>{
  const copy=copyInstanceBranch(model,'A','C',[0,0,50]);
  const placed=instanceBranch(copy,'C');
  assert.deepEqual(placed.map(i=>[i.id,i.parentId??null,i.positionMm,i.yawDeg]),[
    ['C',null,[0,0,50],45],['C/B','C',[100,25,0],90],
  ]);
  assert.equal(placed[0].anchorPortId,'S');
  assert.deepEqual(instanceBranch(model,'A').map(i=>i.id),['A','B']);
  assert.equal(model.instances.length,3);
});

test('rejects duplicate IDs and moving the XY of a port-locked branch',()=>{
  assert.throws(()=>copyInstanceBranch(model,'A','B',[0,0,0]),/trùng/);
  assert.throws(()=>copyInstanceBranch(model,'A','C',[1,0,0]),/khóa/);
});
