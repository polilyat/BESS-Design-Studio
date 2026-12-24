import assert from 'node:assert/strict';
import { test } from 'node:test';
import { waypointCoordinates } from '../src/features/design-workspace/waypointCoordinates.ts';

test('reads absolute target coordinates in project mm',()=>{
  assert.deepEqual(waypointCoordinates('Dời P1 đến X 2000 Y -1500'),{x:'2000',y:'-1500'});
  assert.deepEqual(waypointCoordinates('X 2 m Y 1,5 m'),{x:'2000',y:'1500'});
  assert.deepEqual(waypointCoordinates('X -20cm và Y: 500 mm'),{x:'-200',y:'500'});
  assert.deepEqual(waypointCoordinates('Dời P1 X 1.25 m'),{x:'1250',y:''});
});
test('asks for clear dimensions for relative moves, unsupported or ambiguous notation',()=>{
  for(const q of ['X 2 Y 1,5 m','X 2 ft Y 1 ft','Dịch thêm X 2 mm Y 1 mm','X 1.000,25 Y 16','X 2e3 Y 16']){
    assert.throws(()=>waypointCoordinates(q), Error, q);
  }
});
