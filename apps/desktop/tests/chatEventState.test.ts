import assert from 'node:assert/strict';
import test from 'node:test';
import type { ChatEvent } from '../src/features/chat/contracts.ts';
import { emptyEvents, mergeEvents } from '../src/features/chat/eventState.ts';

const question: ChatEvent = {
  seq: 1, runId: 'run', kind: 'clarification',
  data: { id: 'architecture', field: 'architecture', question: 'BESS sẽ đặt ở đâu?',
    options: [{ id: 'station', label: 'BESS trong nhà trạm' }] },
};

test('a replayed clarification survives unrelated stages and clears only after its answer', () => {
  const waiting = mergeEvents(emptyEvents, [question, {
    seq: 2, runId: 'run', kind: 'stage', data: { stage: 'research', status: 'running' },
  }]);
  assert.deepEqual(waiting.runs.run.clarification, question.data);
  assert.equal(waiting.runs.run.stages[0]?.status, 'running');
  const mismatched = mergeEvents(waiting, [{
    seq: 3, runId: 'run', kind: 'clarification_answered', data: { id: 'another-question' },
  }]);
  assert.deepEqual(mismatched.runs.run.clarification, question.data);
  const answered = mergeEvents(mismatched, [{
    seq: 4, runId: 'run', kind: 'clarification_answered', data: { id: 'architecture' },
  }]);
  assert.equal(mergeEvents(answered, [question]).runs.run.clarification, undefined);
});

test('a completed stage retains its part selection and cancellation clears pending input', () => {
  const activity = mergeEvents(emptyEvents, [question,
    { seq: 2, runId: 'run', kind: 'stage', data: { stage: 'cad', taskId: 'review', status: 'queued' } },
    { seq: 3, runId: 'run', kind: 'stage', data: {
      stage: 'cad', taskId: 'review', status: 'completed', partId: 'rack', workflowId: 'draft', revisionId: 'revision',
    } },
    { seq: 4, runId: 'run', kind: 'cancelled', data: {} },
  ]).runs.run;
  assert.equal(activity.clarification, undefined);
  assert.equal(activity.stages.length, 1);
  assert.deepEqual(activity.stages[0].artifact, { type: 'module', id: 'draft', revisionId: 'revision', partId: 'rack' });
});
