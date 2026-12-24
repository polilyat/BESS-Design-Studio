import assert from 'node:assert/strict';
import { test } from 'node:test';
import { replayElapsedSeconds, replayFrameIndex } from '../src/features/design-workspace/evidence/helpers.ts';

const frames=[
  {timestamp:'2026-11-29T08:00:00Z'},
  {timestamp:'2026-11-29T08:00:00.000001Z'},
  {timestamp:'2026-11-29T08:02:00Z'},
];

test('replay selection resolves the same instant across zones and preserves microseconds',()=>{
  assert.equal(replayFrameIndex(frames,'2026-11-29T15:00:00.000001+07:00'),1);
  assert.equal(replayFrameIndex(frames,'2026-11-29T08:00:00.000Z'),0);
});

test('missing or unqualified selections have no frame, including during gaps',()=>{
  for(const stamp of ['2026-11-29T08:01:00Z','2026-11-29T08:00:00.000002Z','08:00','']){
    assert.equal(replayFrameIndex(frames,stamp),-1);
  }
  assert.equal(replayFrameIndex([]),-1);
  assert.equal(replayFrameIndex(frames),0);
});

test('calendar overflow cannot select a reading on another day',()=>{
  const dates=[
    {timestamp:'2026-03-01T08:00:00Z'},
    {timestamp:'2026-03-01T00:00:00Z'},
    {timestamp:'2024-02-29T08:00:00Z'},
  ];
  assert.equal(replayFrameIndex(dates,'2026-02-29T08:00:00Z'),-1);
  assert.equal(replayFrameIndex(dates,'2026-02-28T24:00:00Z'),-1);
  assert.equal(replayFrameIndex(dates,'2024-02-29T15:00:00+07:00'),2);
});

test('replay rejects invalid offsets and UTC instants outside the supported years',()=>{
  for(const timestamp of ['2026-03-01T01:00:00+00:60','2026-03-01T00:00:00-24:00',
    '0001-01-01T00:00:00+01:00','9999-12-31T23:59:59-01:00']){
    assert.equal(replayFrameIndex([{timestamp}],timestamp),-1);
  }
  for(const timestamp of ['0001-01-01T01:00:00+01:00','9999-12-31T22:59:59-01:00']){
    assert.equal(replayFrameIndex([{timestamp}],timestamp),0);
  }
});

test('slider labels retain sub-millisecond separation across an offset',()=>{
  assert.equal(replayElapsedSeconds(frames[0].timestamp,'2026-11-29T15:00:00.000001+07:00'),0.000001);
});
