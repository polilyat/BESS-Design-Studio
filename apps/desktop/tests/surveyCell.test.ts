import assert from 'node:assert/strict';
import { test } from 'node:test';
import { replaceSurveyCell, surveyCell } from '../src/features/design-workspace/surveyCell.ts';

test('one correction preserves quoted multiline UTF-8, BOM, mixed line endings and unrelated data', () => {
  const source = '\ufeffsite,notes,unit\r\n"đông, tây","A\r\n""B""",cm\r\nNam,hai,kg\n';
  const issue = surveyCell(source, 4, 2);
  assert.equal(issue?.value, 'kg');
  assert.equal(replaceSurveyCell(source, issue!, 'm'), source.replace(',kg', ',m'));
  const quoted = surveyCell(source, 2, 1);
  assert.equal(quoted?.value, 'A\r\n"B"');
  assert.equal(replaceSurveyCell(source, quoted!, 'đất, "đá"\nđỏ'),
    source.replace('"A\r\n""B"""', '"đất, ""đá""\nđỏ"'));
});

test('empty and missing trailing fields use different source delimiters', () => {
  for (const row of ['a,b,', 'a,b']) {
    const source = 'x,y,u\r' + row + '\r';
    assert.equal(replaceSurveyCell(source, surveyCell(source, 2, 2)!, 'mm'), 'x,y,u\ra,b,mm\r');
  }
});
