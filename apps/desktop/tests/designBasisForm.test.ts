import assert from 'node:assert/strict';
import test from 'node:test';
import { readBasisForm } from '../src/features/design-workspace/basisForm.ts';

function formFor(site: string, standards: [number, string][]) {
  const form = new FormData();
  form.set('site', site);
  form.set('sourceKind', 'declared');
  for (const [key, standard] of standards) {
    form.set(key + '-standardId', standard);
    form.set(key + '-edition', '2025');
    form.set(key + '-clause', '5.1');
    form.set(key + '-applicability', 'applies');
  }
  return form;
}

function basis(form: FormData, keys: number[]) {
  const result = readBasisForm(form, keys);
  assert.ok('value' in result);
  return result.value;
}

test('separate submissions preserve each project’s standards and the previous value', () => {
  const north = formFor('North', [[0, 'REF-N1'], [1, 'REF-N2']]);
  const south = formFor('South', [[0, 'REF-S']]);
  const first = basis(north, [0, 1]);
  const repeated = basis(north, [0, 1]);
  const other = basis(south, [0]);
  assert.deepEqual(first.standards.map(row => row.standardId), ['REF-N1', 'REF-N2']);
  assert.deepEqual(repeated, first);
  assert.notStrictEqual(repeated.standards, first.standards);
  assert.equal(other.site, 'South');
  assert.deepEqual(other.standards.map(row => row.standardId), ['REF-S']);
});

test('removed rows are omitted and submitting an empty register clears the standards', () => {
  const form = formFor('North', [[0, 'REMOVED'], [1, 'SAVED'], [2, 'NEW']]);
  const saved = basis(form, [1, 2]);
  assert.deepEqual(saved.standards.map(row => row.standardId), ['SAVED', 'NEW']);
  const reopened = formFor(saved.site, [[0, 'SAVED'], [1, 'NEW']]);
  assert.deepEqual(basis(reopened, [0, 1]), saved);
  assert.deepEqual(basis(reopened, []).standards, []);
  assert.equal(saved.standards.length, 2);
});

test('rejected duplicate rows do not enter a later valid submission', () => {
  const invalid = formFor('North', [[0, 'REF-N'], [1, ' ref-n ']]);
  assert.ok('error' in readBasisForm(invalid, [0, 1]));
  const next = basis(formFor('South', [[0, 'REF-S']]), [0]);
  assert.deepEqual(next.standards.map(row => row.standardId), ['REF-S']);
});
