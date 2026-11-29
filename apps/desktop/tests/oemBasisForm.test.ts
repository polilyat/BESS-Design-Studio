import assert from 'node:assert/strict';
import test from 'node:test';
import { readOemBasisForm } from '../src/features/design-workspace/oemBasisForm.ts';

test('OEM intake preserves the project declaration and can distinguish zero from missing tolerance', () => {
  const form = new FormData();
  form.set('required', 'on');
  form.set('documentId', ' QA-OEM-1 ');
  form.set('measurementUnits', '°C; ΔT in K');
  form.set('maxTmaxErrorK', '0');
  form.set('maxSpreadErrorK', '');
  form.set('status', 'verified');

  const basis = readOemBasisForm(form);
  assert.equal(basis.required, true);
  assert.equal(basis.documentId, 'QA-OEM-1');
  assert.equal(basis.measurementUnits, '°C; ΔT in K');
  assert.equal(basis.maxTmaxErrorK, 0);
  assert.equal(basis.maxSpreadErrorK, null);
  assert.ok(!('status' in basis));
  assert.equal(readOemBasisForm(new FormData()).required, false);
  assert.equal(readOemBasisForm(new FormData()).documentId, '');
});

test('invalid OEM tolerance values cannot enter the design draft', () => {
  const form = new FormData();
  for (const value of ['-1', 'Infinity', 'text']) {
    form.set('maxTmaxErrorK', value);
    assert.throws(() => readOemBasisForm(form), /dung sai không âm/);
  }
});
